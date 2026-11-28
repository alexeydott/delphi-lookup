"""Wire-level regression tests and real hybrid/native Delphi integration."""
from contextlib import closing
import json
import os
from pathlib import Path
import queue
import signal
import shutil
import ctypes
from ctypes import wintypes
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import unittest

REPO = Path(os.environ.get('DELPHI_LOOKUP_TEST_HOME', str(Path(__file__).resolve().parents[1])))
sys.path.insert(0, str(REPO / 'LSP'))
from transport import encode, read_frame
from toolchain import native_configuration, child_environment

RAD = Path(r'D:\Embarcadero RAD Studio\23.0')


class Client:
    def __init__(self, command, env=None):
        self.process = subprocess.Popen(list(map(str, command)), stdin=subprocess.PIPE,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env)
        self.messages, self.logs = queue.Queue(), []
        self.next_id = 0
        def read():
            try:
                while True:
                    message = read_frame(self.process.stdout)
                    if message is None:
                        break
                    self.messages.put(message)
            except Exception as error:
                self.messages.put(error)
        def stderr():
            for line in self.process.stderr:
                self.logs.append(line.decode('utf-8', errors='replace'))
        self.reader = threading.Thread(target=read, daemon=True)
        self.logger = threading.Thread(target=stderr, daemon=True)
        self.reader.start()
        self.logger.start()

    def notify(self, method, params=None):
        self.process.stdin.write(encode(dict(jsonrpc='2.0', method=method, params=params)))
        self.process.stdin.flush()

    def request(self, method, params=None, ident=None, timeout=30):
        self.next_id += 1
        ident = self.next_id if ident is None else ident
        self.process.stdin.write(encode(dict(jsonrpc='2.0', id=ident, method=method, params=params)))
        self.process.stdin.flush()
        while True:
            response = self.messages.get(timeout=timeout)
            if isinstance(response, Exception):
                raise response
            if response.get('id') == ident:
                return response

    def result(self, method, params=None, **kwargs):
        response = self.request(method, params, **kwargs)
        if 'error' in response:
            raise AssertionError(response)
        return response.get('result')

    def close(self):
        if self.process.poll() is None:
            try:
                self.result('shutdown', timeout=3)
                self.notify('exit')
                self.process.wait(timeout=8)
            except Exception:
                self.process.kill()
                self.process.wait()
        self.reader.join(timeout=3)
        self.logger.join(timeout=3)
        for stream in (self.process.stdin, self.process.stdout, self.process.stderr):
            stream.close()


class ContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory(prefix='delphi-lsp-contract-')
        cls.root = Path(cls.temp.name)
        cls.project = cls.root / 'Проект + source'
        cls.project.mkdir()
        cls.shared = cls.root / 'shared'
        cls.shared.mkdir()
        cls.db = cls.root / 'shared.db'
        cls.remote = cls.shared / 'Remote.pas'
        cls.remote.write_text("unit Remote; interface const SharedUnicode = 'τ → ≥ ✅';\n"
                              'type TRemoteClass = class end; implementation end.', encoding='utf-8-sig')
        subprocess.run([str(REPO / 'delphi-indexer.exe'), str(cls.shared), '--database', str(cls.db),
                        '--category', 'stdlib', '--no-config'], capture_output=True, check=True, timeout=30)
        cls.unit = cls.project / 'MathUnit.pas'
        cls.unit.write_text('unit MathUnit; interface\nfunction Twice(Value: Integer): Integer;\n'
                            'implementation\nfunction Twice(Value: Integer): Integer;\nbegin Result := Value * 2; end;\nend.', encoding='utf-8')
        cls.main = cls.project / 'Main.dpr'
        cls.main.write_text('program Main;\nuses MathUnit;\nvar A: Integer;\nbegin\n A := Twice(2);\nend.', encoding='utf-8')
        config = {'settings': {'project': cls.main.as_uri(), 'dllname': 'dcc32290.dll',
            'dccOptions': f'-NSSystem;Winapi -U"{RAD / "lib/win32/release"}";"{cls.project}" -I"{cls.project}" -$D+ -$Y+ -$L+ -$O- -DDEBUG',
            'projectFiles': [cls.main.as_uri(), cls.unit.as_uri()],
            'browsingPaths': [cls.project.as_uri(), (RAD / 'source/rtl/common').as_uri(), (RAD / 'source/rtl/sys').as_uri()]}}
        cls.config = cls.project / 'Main.delphilsp.json'
        cls.config.write_text(json.dumps(config), encoding='utf-8')

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def start(self, hybrid=False, native=False, index=False, restarts=3, timeout=15, health=30):
        command = [REPO / 'delphi-lsp-server.exe']
        if hybrid:
            command += ['--hybrid', '--lookup-home', REPO, '--state-home', self.root / self.id().split('.')[-1]]
            if not native:
                command += ['--index-only']
                if index:
                    command += ['--settings', self.config]
            else:
                command += ['--settings', self.config, '--native-timeout', str(timeout),
                            '--native-restart-attempts', str(restarts), '--native-health-interval', str(health)]
            if not index:
                command += ['--no-index-project']
        command += ['--database', self.db]
        client = Client(command)
        self.addCleanup(client.close)
        return client

    def initialize(self, client):
        result = client.result('initialize', {'rootUri': self.project.as_uri(), 'processId': None,
            'capabilities': {'workspace': {'configuration': True}},
            'workspaceFolders': [{'uri': self.project.as_uri(), 'name': self.project.name}]})
        client.notify('initialized', {})
        return result

    def test_utf8_and_64bit_ids_on_compiled_backend(self):
        client = self.start()
        self.initialize(client)
        result = client.result('workspace/symbol', {'query': 'SharedUnicode'}, ident=2**40)
        self.assertEqual(result[0]['name'], 'SharedUnicode')
        params = {'textDocument': {'uri': self.remote.as_uri()}, 'position': {'line': 0, 'character': 30}}
        result = client.result('textDocument/hover', params, ident='кириллица ✅')
        self.assertIn('τ → ≥ ✅', result['contents']['value'])

    def test_shutdown_waits_for_exit(self):
        client = self.start()
        self.initialize(client)
        client.result('shutdown')
        time.sleep(.15)
        self.assertIsNone(client.process.poll())
        self.assertEqual(client.request('workspace/symbol', {'query': 'Shared'})['error']['code'], -32600)
        client.notify('exit')
        self.assertEqual(client.process.wait(timeout=5), 0)

    def test_open_document_overlay(self):
        client = self.start()
        self.initialize(client)
        uri = (self.root / 'Unsaved.pas').as_uri()
        client.notify('textDocument/didOpen', {'textDocument': {'uri': uri, 'version': 1,
            'languageId': 'pascal', 'text': 'SharedUnicode'}})
        result = client.result('textDocument/hover', {'textDocument': {'uri': uri}, 'position': {'line': 0, 'character': 2}})
        self.assertIn('τ → ≥ ✅', result['contents']['value'])
        client.notify('textDocument/didChange', {'textDocument': {'uri': uri, 'version': 2}, 'contentChanges': [{'text': 'UnknownSymbol'}]})
        self.assertIsNone(client.result('textDocument/hover', {'textDocument': {'uri': uri}, 'position': {'line': 0, 'character': 2}}))

    def test_hybrid_search_scopes_and_empty_query(self):
        client = self.start(hybrid=True, index=True)
        self.initialize(client)
        deadline = time.monotonic() + 40
        while time.monotonic() < deadline:
            status = client.result('delphi/indexStatus')
            if status['projects'][0]['state'] in ('ready', 'failed'):
                break
            time.sleep(.2)
        self.assertEqual(status['projects'][0]['state'], 'ready', status)
        self.assertTrue(client.result('workspace/symbol', {'query': ''}))
        local = client.result('delphi/searchIdentifiers', {'query': 'Twice', 'scope': 'project'})
        self.assertTrue(local)
        self.assertTrue(all('MathUnit.pas' in row['location']['uri'] for row in local))
        self.assertEqual(client.result('delphi/searchIdentifiers', {'query': 'TRemoteClass', 'scope': 'project'}), [])
        self.assertTrue(client.result('delphi/searchIdentifiers', {'query': 'TRemoteClass', 'scope': 'index'}))
        command = client.result('workspace/executeCommand', {'command': 'delphi.lookup.search',
                              'arguments': [{'query': 'Twice', 'scope': 'project'}]})
        self.assertEqual(command, local)

    def test_hybrid_reference_token_ranges(self):
        client = self.start(hybrid=True)
        self.initialize(client)
        uri = (self.root / 'References.pas').as_uri()
        text = "// SharedUnicode\n'😀' SharedUnicode; SharedUnicode; 'SharedUnicode'"
        client.notify('textDocument/didOpen', {'textDocument': {'uri': uri, 'version': 1, 'languageId': 'pascal', 'text': text}})
        refs = client.result('textDocument/references', {'textDocument': {'uri': uri},
            'position': {'line': 1, 'character': 7}, 'context': {'includeDeclaration': False}})
        refs = [ref for ref in refs if ref['uri'] == uri]
        self.assertEqual([ref['range']['start']['character'] for ref in refs], [5, 20])

    def test_hybrid_invalid_json_recovers(self):
        client = self.start(hybrid=True)
        self.initialize(client)
        client.process.stdin.write(b'Content-Length: 1\r\n\r\n{')
        client.process.stdin.flush()
        self.assertTrue(client.result('workspace/symbol', {'query': 'TRemoteClass'}))
        self.assertEqual(client.request('textDocument/hover', {})['error']['code'], -32602)

    def test_project_snapshot_refresh_and_deleted_files(self):
        client = self.start(hybrid=True, index=True)
        self.initialize(client)
        added = self.project / 'Added.pas'
        added.write_text('unit Added; interface type TAddedSnapshot = class end; implementation end.', encoding='utf-8')
        history = self.project / '__history'
        history.mkdir(exist_ok=True)
        (history / 'Backup.pas').write_text('unit Backup; interface type TExcludedSnapshot = class end; implementation end.', encoding='utf-8')
        client.notify('workspace/didChangeWatchedFiles', {'changes': [{'uri': added.as_uri(), 'type': 1}]})
        deadline = time.monotonic() + 40
        while time.monotonic() < deadline:
            found = client.result('delphi/searchIdentifiers', {'query': 'TAddedSnapshot', 'scope': 'project'})
            if found:
                break
            time.sleep(.1)
        self.assertTrue(found)
        self.assertEqual(client.result('delphi/searchIdentifiers', {'query': 'TExcludedSnapshot', 'scope': 'project'}), [])
        added.unlink()
        client.notify('workspace/didChangeWatchedFiles', {'changes': [{'uri': added.as_uri(), 'type': 3}]})
        deadline = time.monotonic() + 40
        while time.monotonic() < deadline:
            found = client.result('delphi/searchIdentifiers', {'query': 'TAddedSnapshot', 'scope': 'project'})
            if not found:
                break
            time.sleep(.1)
        self.assertEqual(found, [])

    def test_references_keep_uses_on_declaration_line(self):
        source = self.project / 'SameLine.pas'
        text = ('unit SameLine; interface const SameLineValue = 1; implementation '
                'procedure UseValue; begin Writeln(SameLineValue); end; end.')
        source.write_text(text, encoding='utf-8')
        client = self.start(hybrid=True, index=True)
        self.initialize(client)
        deadline = time.monotonic() + 40
        while time.monotonic() < deadline:
            found = client.result('delphi/searchIdentifiers', {'query': 'SameLineValue', 'scope': 'project'})
            if found:
                break
            time.sleep(.1)
        self.assertTrue(found)
        column = text.rindex('SameLineValue')
        result = client.result('textDocument/references', {'textDocument': {'uri': source.as_uri()},
            'position': {'line': 0, 'character': column + 2}, 'context': {'includeDeclaration': False}})
        actual = [r for r in result if r['uri'] == source.as_uri()]
        self.assertEqual(len(actual), 1, actual)
        self.assertEqual(actual[0]['range']['start']['character'], column)

    def test_native_crash_preserves_index_fallback(self):
        client = self.start(hybrid=True, native=True, restarts=0)
        self.initialize(client)
        status = client.result('delphi/indexStatus')
        self.assertEqual(status['native']['state'], 'connected', status)
        os.kill(status['native']['pid'], signal.SIGTERM)
        uri = (self.root / 'AfterCrash.pas').as_uri()
        client.notify('textDocument/didOpen', {'textDocument': {'uri': uri,
            'version': 1, 'languageId': 'pascal', 'text': 'SharedUnicode'}})
        result = client.result('delphi/navigation', {'method': 'textDocument/hover', 'params': {
            'textDocument': {'uri': uri}, 'position': {'line': 0, 'character': 2}}})
        self.assertEqual(result['backend'], 'index')
        self.assertTrue(result['approximate'])
        self.assertIn('τ → ≥ ✅', result['result']['contents']['value'])
        self.assertEqual(client.result('delphi/indexStatus')['native']['state'], 'unavailable')

    def test_native_auto_restart_replays_unsaved_documents(self):
        client = self.start(hybrid=True, native=True, restarts=2, health=0)
        self.initialize(client)
        original = client.result('delphi/indexStatus')
        unit_text = self.unit.read_text().replace('interface\n', 'interface\nconst UnsavedRecoveryValue = 42;\n')
        main_text = self.main.read_text().replace('Twice(2)', 'UnsavedRecoveryValue')
        for file, text in [(self.unit, unit_text), (self.main, main_text)]:
            client.notify('textDocument/didOpen', {'textDocument': {'uri': file.as_uri(),
                'version': 5, 'languageId': 'pascal', 'text': text}})
        os.kill(original['native']['pid'], signal.SIGTERM)
        params = {'textDocument': {'uri': self.main.as_uri()}, 'position': {'line': 4, 'character': 8}}
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            nav = client.result('delphi/navigation', {'method': 'textDocument/definition', 'params': params})
            if nav['backend'] == 'native' and nav['result']:
                break
            time.sleep(.2)
        self.assertEqual(nav['backend'], 'native', nav)
        locations = nav['result'] if isinstance(nav['result'], list) else [nav['result']]
        self.assertIn('MathUnit.pas', locations[0].get('uri', locations[0].get('targetUri', '')))
        status = client.result('delphi/indexStatus')
        self.assertNotEqual(status['native']['pid'], original['native']['pid'])
        self.assertEqual(status['native']['restart']['attemptsUsed'], 1)
        self.assertEqual(status['native']['compilerDll'], original['native']['compilerDll'])
        self.assertNotIn('UnsavedRecoveryValue', self.unit.read_text())

    def test_real_hung_native_process_is_restarted(self):
        client = self.start(hybrid=True, native=True, restarts=1, timeout=2, health=.2)
        self.initialize(client)
        original = client.result('delphi/indexStatus')
        # Suspend only the backend PID created by this isolated test session.
        kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        kernel.OpenProcess.restype = wintypes.HANDLE
        kernel.CloseHandle.argtypes = [wintypes.HANDLE]
        ntdll = ctypes.WinDLL('ntdll')
        ntdll.NtSuspendProcess.argtypes = [wintypes.HANDLE]
        ntdll.NtResumeProcess.argtypes = [wintypes.HANDLE]
        handle = kernel.OpenProcess(0x0800, False, original['native']['pid'])
        self.assertTrue(handle)
        try:
            self.assertEqual(ntdll.NtSuspendProcess(handle), 0)
            # No navigation request triggers recovery: the idle heartbeat must.
            deadline = time.monotonic() + 25
            while time.monotonic() < deadline:
                status = client.result('delphi/indexStatus')
                if status['native']['state'] == 'connected' and status['native']['pid'] != original['native']['pid']:
                    break
                time.sleep(.1)
            self.assertNotEqual(status['native']['pid'], original['native']['pid'])
            self.assertEqual(status['native']['restart']['attemptsUsed'], 1)
        finally:
            ntdll.NtResumeProcess(handle)
            kernel.CloseHandle(handle)

    def test_first_cross_unit_definition_after_replay_is_native(self):
        client = self.start(hybrid=True, native=True, restarts=1, health=0)
        self.initialize(client)
        unit_text = self.unit.read_text().replace('interface\n', 'interface\ntype TRecoveryOnly = class end;\n')
        main_text = self.main.read_text().replace('var A: Integer;', 'var A: TRecoveryOnly;')
        for path, text in [(self.main, main_text), (self.unit, unit_text)]:
            client.notify('textDocument/didOpen', {'textDocument': {'uri':path.as_uri(),
                'version':7, 'languageId':'pascal', 'text':text}})
        params = {'textDocument': {'uri':self.main.as_uri()}, 'position': {'line':2, 'character':10}}
        navigation = {'method':'textDocument/definition', 'params':params}
        self.assertEqual(client.result('delphi/navigation', navigation)['backend'], 'native')
        original = client.result('delphi/indexStatus')
        os.kill(original['native']['pid'], signal.SIGTERM)
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            status = client.result('delphi/indexStatus')
            if status['native']['pid'] != original['native']['pid'] and status['native']['restart']['state'] == 'connected':
                break
            time.sleep(.1)
        self.assertEqual(status['native']['restart']['state'], 'connected', status)
        self.assertEqual(status['native']['restart']['attemptsUsed'], 1)
        # No client declaration/module request or read retry may prepare the model.
        result = client.result('delphi/navigation', navigation)
        self.assertEqual(result['backend'], 'native', result)
        self.assertFalse(result['approximate'])
        self.assertIn('MathUnit.pas', result['result']['uri'])
        self.assertEqual(result['result']['range']['start']['line'], 1)
        self.assertNotIn('TRecoveryOnly', self.unit.read_text())
        self.assertNotIn('TRecoveryOnly', self.main.read_text())

    def test_broken_index_does_not_disable_native_navigation(self):
        broken = self.root / 'broken.db'
        broken.write_bytes(b'not a SQLite database')
        client = Client([REPO / 'delphi-lsp-server.exe', '--hybrid', '--database', broken,
            '--settings', self.config, '--no-index-project', '--native-timeout', '15'])
        self.addCleanup(client.close)
        self.initialize(client)
        self.assertEqual(client.result('delphi/indexStatus')['native']['state'], 'connected')
        params = {'textDocument': {'uri': self.main.as_uri()}, 'position': {'line': 4, 'character': 7}}
        deadline = time.monotonic() + 30
        result = None
        while time.monotonic() < deadline:
            result = client.result('delphi/navigation', {'method': 'textDocument/definition', 'params': params})
            if result['backend'] == 'native' and result['result']:
                break
            time.sleep(.2)
        self.assertEqual(result['backend'], 'native', result)
        self.assertTrue(client.result('delphi/indexStatus')['indexErrors'])

    def test_selected_ide_environment_and_reject_foreign_config(self):
        executable, config = native_configuration(RAD, None, self.config, self.project)
        self.assertTrue(executable.is_relative_to(RAD))
        self.assertIn((RAD / 'source/vcl').as_uri(), config['settings']['browsingPaths'])
        env = child_environment(RAD)
        self.assertEqual(Path(env['BDS']).resolve(), RAD.resolve())
        bad = self.root / 'Foreign.delphilsp.json'
        config['settings']['browsingPaths'].append((RAD.parent / '37.0/source').as_uri())
        bad.write_text(json.dumps(config), encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'another RAD'):
            native_configuration(RAD, None, bad, self.project)
        config = json.loads(self.config.read_text(encoding='utf-8'))
        config['settings']['dllname'] = 'dcc64290.dll'
        bad.write_text(json.dumps(config), encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'DCU library paths'):
            native_configuration(RAD, None, bad, self.project)

    def test_claude_plugin_launcher_with_unicode_and_spaces(self):
        copied = self.project / 'tools with spaces'
        (copied / 'LSP').mkdir(parents=True)
        shutil.copy2(REPO / 'delphi-lsp-server.exe', copied)
        for script in (REPO / 'LSP').glob('*.py'):
            shutil.copy2(script, copied / 'LSP')
        installer = Path(__file__).resolve().parents[1] / 'claude-code/install-lsp-plugin.ps1'
        plugin = self.project / 'plugin with spaces'
        installed = subprocess.run(['powershell.exe', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', str(installer),
            '-ServerPath', str(copied / 'delphi-lsp-server.exe'), '-DatabasePath', str(self.db),
            '-SettingsFile', str(self.config), '-Python', sys.executable,
            '-StateHome', str(self.root / 'plugin-state'), '-PluginDir', str(plugin)],
            capture_output=True, timeout=15)
        self.assertEqual(installed.returncode, 0, installed.stderr.decode('mbcs', errors='replace'))
        config = json.loads((plugin / 'plugins/delphi-lsp/.claude-plugin/plugin.json').read_text(encoding='utf-8'))
        backend = config['lspServers']['delphi']
        self.assertNotIn(' ', backend['command'])
        env = os.environ.copy()
        env.update(backend['env'])
        client = Client([backend['command'], *backend['args']], env=env)
        self.addCleanup(client.close)
        self.initialize(client)
        self.assertEqual(client.result('delphi/indexStatus')['native']['state'], 'connected')
        found = client.result('workspace/symbol', {'query': 'TRemoteClass'})
        self.assertEqual(found[0]['name'], 'TRemoteClass')

    def test_real_native_delphilsp_cross_unit_navigation(self):
        client = self.start(hybrid=True, native=True)
        self.initialize(client)
        status = client.result('delphi/indexStatus')
        self.assertEqual(status['native']['state'], 'connected', status)
        client.notify('textDocument/didOpen', {'textDocument': {'uri': self.main.as_uri(),
            'languageId': 'pascal', 'version': 1, 'text': self.main.read_text()}})
        params = {'textDocument': {'uri': self.main.as_uri()}, 'position': {'line': 4, 'character': 7}}
        deadline = time.monotonic() + 30
        result = None
        while time.monotonic() < deadline:
            result = client.result('textDocument/definition', params)
            if result:
                break
            time.sleep(.3)
        self.assertTrue(result, '\n'.join(client.logs))
        locations = result if isinstance(result, list) else [result]
        self.assertIn('MathUnit.pas', locations[0].get('uri', locations[0].get('targetUri', '')))
        hover = client.result('textDocument/hover', params)
        self.assertTrue(hover)

    def test_real_native_win64_compiler_configuration(self):
        config = json.loads(self.config.read_text(encoding='utf-8'))
        config['settings']['dllname'] = 'dcc64290.dll'
        config['settings']['dccOptions'] = config['settings']['dccOptions'].replace('win32\\release', 'win64\\release').replace('win32/release', 'win64/release')
        settings = self.project / 'Main.Win64.delphilsp.json'
        settings.write_text(json.dumps(config), encoding='utf-8')
        client = Client([REPO / 'delphi-lsp-server.exe', '--hybrid', '--database', self.db,
            '--settings', settings, '--native-lsp', RAD / 'bin64/DelphiLSP.exe', '--no-index-project', '--native-health-interval', '0'])
        self.addCleanup(client.close)
        self.initialize(client)
        status = client.result('delphi/indexStatus')
        self.assertEqual(status['native']['state'], 'connected', status)
        self.assertTrue(status['native']['compilerDll'].endswith('dcc64290.dll'))
        params = {'textDocument': {'uri': self.main.as_uri()}, 'position': {'line': 4, 'character': 7}}
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            nav = client.result('delphi/navigation', {'method': 'textDocument/definition', 'params': params})
            if nav['backend'] == 'native' and nav['result']:
                break
            time.sleep(.2)
        self.assertEqual(nav['backend'], 'native', nav)


if __name__ == '__main__':
    unittest.main()
