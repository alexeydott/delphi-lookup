"""Combined DelphiLSP navigation and isolated project/shared identifier search."""
import argparse
import asyncio
import copy
import contextvars
import json
import math
import os
import re
from pathlib import Path
import sys

from indexed import Indexes, identifier, occurrences, path_from_uri, source_text, span, symbol, document_symbol
from project_index import ProjectIndex
from index_context import IndexContext
from toolchain import child_environment, native_configuration
from transport import NativePeer, RpcError, encode, read_frame
from native_session import NativeSession

ORIGIN = contextvars.ContextVar('navigation_origin', default='index')

NATIVE_METHODS = {'completionItem/resolve': 'completionProvider', 'textDocument/definition': 'definitionProvider',
    'textDocument/declaration': 'declarationProvider', 'textDocument/implementation': 'implementationProvider',
    'textDocument/hover': 'hoverProvider', 'textDocument/references': 'referencesProvider',
    'textDocument/documentSymbol': 'documentSymbolProvider',
    'textDocument/completion': 'completionProvider', 'textDocument/signatureHelp': 'signatureHelpProvider',
    'textDocument/typeDefinition': 'typeDefinitionProvider'}


class Server:
    def __init__(self, args, event_sink=None):
        self.args = args
        self.event_sink = event_sink
        self.indexes = Indexes(args.database)
        self.projects = []
        self.native = None
        self.native_error = None
        self.native_documents = {}
        self.native_browse = []
        self.native_project_files = set()
        self.native_details = {}
        self.documents = {}
        self.folders = []
        self.initialized = False
        self.hierarchical_symbols = False
        self.shutdown = False
        self.pending = {}
        self.write_lock = asyncio.Lock()
        self.semaphore = asyncio.Semaphore(16)

    async def send(self, message):
        if self.event_sink is not None:
            await self.event_sink(message)
            return
        async with self.write_lock:
            sys.stdout.buffer.write(encode(message))
            sys.stdout.buffer.flush()

    async def log(self, message):
        print(message, file=sys.stderr, flush=True)
        await self.send({'jsonrpc': '2.0', 'method': 'window/logMessage',
                         'params': {'type': 2, 'message': message}})

    async def initialize(self, params):
        if self.initialized:
            raise RpcError(-32600, 'Already initialized')
        self.hierarchical_symbols = bool(params.get('capabilities', {}).get('textDocument', {}).get(
            'documentSymbol', {}).get('hierarchicalDocumentSymbolSupport'))
        self.folders = params.get('workspaceFolders') or []
        if not self.folders and params.get('rootUri'):
            self.folders = [{'uri': params['rootUri'], 'name': 'project'}]
        if not self.folders and params.get('rootPath'):
            self.folders = [{'uri': Path(params['rootPath']).resolve().as_uri(), 'name': 'project'}]
        roots = [path_from_uri(folder['uri']).resolve() for folder in self.folders]
        if any(not root.is_dir() for root in roots):
            raise RpcError(-32602, 'Workspace directory does not exist')
        env = await asyncio.to_thread(child_environment, self.args.delphi_root)
        selected_configuration = None
        if self.args.index_project:
            if len(roots) != 1:
                raise RpcError(-32602, 'Project indexing requires one selected project per session')
            try:
                selected_configuration = native_configuration(self.args.delphi_root, self.args.native_lsp,
                                                              self.args.settings, roots[0], env)
                context = await asyncio.to_thread(IndexContext.resolve, self.args.delphi_root,
                                                  selected_configuration[1], roots[0], env, self.args.settings)
            except Exception as error:
                raise RpcError(-32602, 'Cannot resolve the selected indexing context: ' + str(error)) from error
            self.projects = [ProjectIndex(roots[0], self.args.lookup_home, self.args.state_home, env, context)]
            self.indexes.projects = [project.database for project in self.projects]
            for project in self.projects:
                project.schedule()
        capabilities = {}
        if not self.args.index_only and roots:
            try:
                if len(roots) != 1:
                    raise ValueError('Native DelphiLSP requires one project per session; run separate sessions for different IDE projects')
                executable, config = selected_configuration or native_configuration(
                    self.args.delphi_root, self.args.native_lsp, self.args.settings, roots[0], env)
                self.native_details = {'project': config['settings']['project'], 'compilerDll': str((executable.parent / config['settings']['dllname']).resolve()), 'rsvars': str(Path(self.args.delphi_root) / 'bin/rsvars.bat'), 'browsingPathCount': len(config['settings']['browsingPaths'])}
                self.native_browse = [path_from_uri(p).resolve() for p in config['settings']['browsingPaths'] if p.startswith('file:')]
                self.native_project_files = {path_from_uri(p).resolve() for p in config['settings'].get('projectFiles', []) if isinstance(p, str) and p.startswith('file:')}
                native_params = copy.deepcopy(params)
                native_params['processId'] = os.getpid()
                native_params.setdefault('capabilities', {}).setdefault('workspace', {})['configuration'] = True
                native_params['initializationOptions'] = dict(native_params.get('initializationOptions') or {},
                    serverType='agent', returnDccFlags=True, enableFileWatcher=False)
                async def start_peer():
                    peer = NativePeer(self.send, config, self.folders)
                    try:
                        await peer.start(executable, roots[0], env)
                        result = await peer.request('initialize', copy.deepcopy(native_params), self.args.native_timeout)
                        peer.capabilities = result.get('capabilities', {})
                        await peer.notify('initialized', {})
                        await peer.notify('workspace/didChangeConfiguration', config)
                        return peer
                    except BaseException:
                        await peer.close()
                        raise
                self.native = NativeSession(start_peer, self.restore_native_documents, self.log,
                    self.args.native_restart_attempts, self.args.native_timeout, self.args.native_health_interval,
                    {'textDocument': {'uri': config['settings']['project']}, 'position': {'line': 0, 'character': 0}},
                    prepare=self.prepare_native_documents)
                await self.native.start()
                capabilities = {key: value for key, value in self.native.capabilities.items()
                                if key in NATIVE_METHODS.values()}
            except Exception as error:
                self.native_error = str(error)
                if self.native:
                    await self.native.close()
                    self.native = None
                await self.log('Native DelphiLSP unavailable; indexed navigation remains active: ' + str(error))
        self.initialized = True
        capabilities.update(textDocumentSync={'openClose': True, 'change': 1, 'save': {'includeText': True}},
            positionEncoding='utf-16', definitionProvider=True, hoverProvider=True,
            documentSymbolProvider=True, referencesProvider=True, workspaceSymbolProvider=True,
            executeCommandProvider={'commands': ['delphi.lookup.search', 'delphi.lookup.reindex', 'delphi.lookup.status']})
        return {'capabilities': capabilities, 'serverInfo': {'name': 'delphi-lookup-hybrid', 'version': '2.0.0'}}

    def text(self, path):
        key = str(path).casefold()
        if key in self.documents:
            return self.documents[key]['text']
        return source_text(path)

    def update_document(self, method, params):
        document = params.get('textDocument', {})
        path = path_from_uri(document['uri'])
        key = str(path).casefold()
        if method == 'textDocument/didClose':
            self.documents.pop(key, None)
            return
        if method == 'textDocument/didOpen':
            self.documents[key] = {'text': document['text'], 'version': document['version'], 'path': path, 'dirty': False}
        elif method == 'textDocument/didChange':
            existing = self.documents[key]
            if document['version'] <= existing['version']:
                return
            text = existing['text']
            for change in params['contentChanges']:
                if 'range' not in change:
                    text = change['text']
                else:
                    def offset(position):
                        lines = text.splitlines(keepends=True)
                        line, char = position['line'], position['character']
                        if line < 0 or line > len(lines) or char < 0:
                            raise ValueError('Invalid change range')
                        before = ''.join(lines[:line])
                        tail = lines[line] if line < len(lines) else ''
                        prefix = tail.encode('utf-16-le')[:char * 2].decode('utf-16-le')
                        return len(before) + len(prefix)
                    start, end = offset(change['range']['start']), offset(change['range']['end'])
                    if end < start:
                        raise ValueError('Reversed change range')
                    text = text[:start] + change['text'] + text[end:]
            existing.update(text=text, version=document['version'], dirty=True)
        elif method == 'textDocument/didSave':
            if key in self.documents:
                if 'text' in params:
                    self.documents[key]['text'] = params['text']
                self.documents[key]['dirty'] = False
            for project in self.projects:
                if path.resolve().is_relative_to(project.root):
                    project.schedule(force=path.suffix.lower() == '.inc')

    async def restore_native_documents(self, peer):
        states = dict(self.native_documents)
        for document in self.documents.values():
            states[document['path'].as_uri()] = document['version']
        replayed = getattr(peer, 'replayed_documents', {})
        peer.replayed_documents = replayed
        for uri in sorted(set(replayed) - set(states)):
            replayed.pop(uri, None)
            getattr(peer, 'prepared_documents', {}).pop(uri, None)
            await peer.notify('textDocument/didClose', {'textDocument': {'uri': uri}})
        for uri, version in sorted(states.items()):
            try:
                text = self.text(path_from_uri(uri))
            except OSError:
                continue
            previous = replayed.get(uri)
            if previous and previous[1] == text and version <= previous[0]:
                continue
            native_version = max(1, version, previous[0] + 1 if previous else 1)
            self.native_documents[uri] = native_version
            replayed[uri] = (native_version, text)
            if previous:
                await peer.notify('textDocument/didChange', {'textDocument': {'uri': uri, 'version': native_version},
                                                          'contentChanges': [{'text': text}]})
            else:
                await peer.notify('textDocument/didOpen', {'textDocument': {
                    'uri': uri, 'languageId': 'pascal', 'version': native_version, 'text': text}})
        await self.prepare_native_documents(peer, {uri: value[0] for uri, value in replayed.items()})

    async def prepare_native_documents(self, peer, versions=None):
        # DelphiLSP can acknowledge didOpen without building the module's model.
        # In particular, another module can still see the disk declaration after
        # replay. A per-document request processes each overlay before binding at
        # the original use site. A null hover is a valid synchronization response.
        if not peer.capabilities.get('hoverProvider'):
            return
        if not hasattr(peer, 'document_sync_lock'):
            peer.document_sync_lock = asyncio.Lock()
            peer.prepared_documents = {}
        # Bound the entire phase, including concurrent callers waiting for the
        # same preparation, rather than allowing one timeout per open document.
        async with asyncio.timeout(self.args.native_timeout):
            async with peer.document_sync_lock:
                selected = self.native_documents if versions is None else versions
                pending = [(d['path'].as_uri(), selected.get(d['path'].as_uri()))
                           for d in list(self.documents.values())]
                for uri, version in pending:
                    if version is None or peer.prepared_documents.get(uri) == version:
                        continue
                    await peer.request('textDocument/hover', {
                        'textDocument': {'uri': uri}, 'position': {'line': 0, 'character': 0}},
                        self.args.native_timeout)
                    peer.prepared_documents[uri] = version

    async def prepare_navigation(self, method, params):
        if not method.startswith('textDocument/'):
            return
        path = path_from_uri(params['textDocument']['uri'])
        candidates = []
        if 'position' in params:
            name = identifier(self.text(path), params['position'])
            if name:
                candidates = await asyncio.to_thread(self.indexes.scoped_search, name, path, params['position'], self.text(path), self.text)
                if candidates is None:
                    candidates = await asyncio.to_thread(self.indexes.search, name, 'all', 3, True)
        # Index candidates are hints. Binding is always requested at the original
        # use site in the compiler's validated project/defines/search paths.
        paths = [path] + [Path(row['file_path']) for row in candidates]
        for candidate in paths:
            uri = candidate.as_uri()
            if uri in self.native_documents:
                continue
            resolved = candidate.resolve()
            # An index name match must not add an inactive same-named unit to
            # the compiler model. Libraries are resolved through IDE search/browse
            # paths; only explicit project files are prefetched as documents.
            if candidate != path and resolved not in self.native_project_files:
                continue
            try:
                text = self.text(candidate)
            except OSError:
                continue
            self.native_documents[uri] = 1
            await self.native.notify('textDocument/didOpen', {'textDocument': {
                'uri': uri, 'languageId': 'pascal', 'version': 1, 'text': text}})

    def status(self):
        return {'apiVersion': '2.0', 'native': {'state': 'connected' if self.native and self.native.process.returncode is None and not self.native.transport_error else 'unavailable',
                           'reason': self.native_error,
                           'executable': str(self.args.native_lsp or Path(self.args.delphi_root) / 'bin' / 'DelphiLSP.exe'),
                           'delphiRoot': str(self.args.delphi_root),
                           'capabilities': self.native.capabilities if self.native else {},
                           'pid': self.native.process.pid if self.native else None,
                           'restart': self.native.status() if self.native else {'state': 'unavailable', 'attemptsUsed': 0, 'maxAttempts': self.args.native_restart_attempts, 'attemptsRemaining': self.args.native_restart_attempts, 'lastReason': self.native_error, 'responseTimeout': self.args.native_timeout, 'healthInterval': self.args.native_health_interval},
                           **self.native_details},
                'projects': [dict(project.status) for project in self.projects],
                'sharedDatabase': str(self.indexes.shared),
                'sharedDatabaseExists': self.indexes.shared.is_file(),
                'indexErrors': dict(self.indexes.errors),
                'referencesFallback': 'lexical Pascal tokens; not compiler-resolved references'}

    async def dispatch(self, method, params):
        if method == 'initialize':
            return await self.initialize(params)
        if not self.initialized:
            raise RpcError(-32002, 'Server not initialized')
        if self.projects:
            self.indexes.projects = [project.database for project in self.projects
                                     if project.status.get('contextValid', True)]
        if any(project.status.get('requiresReconnect') for project in self.projects):
            if method in NATIVE_METHODS or method == 'delphi/navigation':
                raise RpcError(-32602, 'Project configuration changed; regenerate IDE settings and reconnect')
        if self.shutdown:
            raise RpcError(-32600, 'Server has shut down')
        if method == 'shutdown':
            self.shutdown = True
            return None
        if method in ('initialized', '$/setTrace', '$/cancelRequest'):
            return None
        if method.startswith('textDocument/did'):
            self.update_document(method, params)
            if self.native:
                uri = path_from_uri(params['textDocument']['uri']).as_uri()
                forwarded = copy.deepcopy(params)
                forwarded['textDocument']['uri'] = uri
                native_method = method
                if method == 'textDocument/didOpen' and uri in self.native_documents:
                    native_method = 'textDocument/didChange'
                    forwarded = {'textDocument': {'uri': uri}, 'contentChanges': [{'text': params['textDocument']['text']}]}
                if native_method in ('textDocument/didOpen', 'textDocument/didChange'):
                    version = max(self.native_documents.get(uri, 0) + 1, params['textDocument'].get('version', 1))
                    forwarded['textDocument']['version'] = version
                    self.native_documents[uri] = version
                if method == 'textDocument/didClose':
                    self.native_documents.pop(uri, None)
                    getattr(getattr(self.native, 'peer', None), 'prepared_documents', {}).pop(uri, None)
                await self.native.notify(native_method, forwarded)
            return None
        if method == 'workspace/didChangeWatchedFiles':
            for project in self.projects:
                project.schedule(force=any(path_from_uri(item['uri']).suffix.lower() == '.inc'
                                           for item in params.get('changes', [])))
            if self.native:
                await self.native.notify(method, params)
            return None
        if method == 'workspace/didChangeConfiguration':
            # Native compiler settings are bound to the validated IDE config.
            for project in self.projects:
                project.schedule()
            return None
        if method == 'workspace/executeCommand':
            commands = {'delphi.lookup.search': 'delphi/searchIdentifiers',
                        'delphi.lookup.status': 'delphi/indexStatus', 'delphi.lookup.reindex': 'delphi/reindex'}
            command = params.get('command')
            if command not in commands:
                raise RpcError(-32602, 'Unknown command')
            arguments = params.get('arguments') or [{}]
            return await self.dispatch(commands[command], arguments[0])
        if method == 'delphi/navigation':
            operation = params['method']
            if operation not in NATIVE_METHODS:
                raise ValueError('Unsupported navigation operation')
            ORIGIN.set('index')
            value = await self.dispatch(operation, params['params'])
            return {'backend': ORIGIN.get(), 'approximate': ORIGIN.get() != 'native', 'result': value}
        if method == 'delphi/indexStatus':
            return self.status()
        if method == 'delphi/reindex':
            for project in self.projects:
                project.schedule(force=bool(params.get('force')))
            return self.status()
        if method in ('workspace/symbol', 'delphi/searchIdentifiers'):
            rows = await asyncio.to_thread(self.indexes.search, params.get('query', ''),
                                            params.get('scope', 'all'), params.get('limit', 100))
            return [symbol(row) for row in rows]
        if method in NATIVE_METHODS and self.native and self.native.capabilities.get(NATIVE_METHODS[method]):
            try:
                await self.prepare_navigation(method, params)
                value = await self.native.request(method, params, self.args.native_timeout)
                if value is not None and value != []:
                    ORIGIN.set('native')
                    return value
            except (RpcError, asyncio.TimeoutError, OSError) as error:
                self.native_error = str(error)
                await self.log(f'Native {method} failed; trying the index: {error}')
        if method == 'textDocument/documentSymbol':
            path = path_from_uri(params['textDocument']['uri'])
            rows = await asyncio.to_thread(self.indexes.search, '', 'all', 1000, False, path)
            return [document_symbol(row) if self.hierarchical_symbols else symbol(row) for row in rows]
        if method in ('textDocument/definition', 'textDocument/declaration', 'textDocument/hover', 'textDocument/references'):
            path = path_from_uri(params['textDocument']['uri'])
            text = self.text(path)
            name = identifier(text, params['position'])
            if not name:
                return [] if method.endswith('references') else None
            rows = await asyncio.to_thread(self.indexes.search, name, 'all', 100, True)
            if method == 'textDocument/references':
                candidates = await asyncio.to_thread(self.indexes.reference_files, name)
                candidates = sorted(set(candidates + [str(d['path']) for d in self.documents.values()] + [str(path)]))
                snapshots = {key: value['text'] for key, value in self.documents.items()}
                def collect():
                    texts = {}
                    def text_of(file):
                        key = str(file).casefold()
                        if key not in texts:
                            texts[key] = snapshots[key] if key in snapshots else source_text(file)
                        return texts[key]
                    declarations = set()
                    include = params.get('context', {}).get('includeDeclaration', True)
                    if not include:
                        for row in rows:
                            if row['type'] == 'reference':
                                continue
                            try:
                                lines = text_of(row['file_path']).splitlines()
                                line = row['start_line'] - 1
                                if not 0 <= line < len(lines):
                                    continue
                                match = re.search(r'(?<!\w)' + re.escape(name) + r'(?!\w)', lines[line], re.I)
                                if match:
                                    column = len(lines[line][:match.start()].encode('utf-16-le')) // 2
                                    declarations.add((row['file_path'].casefold(), line, column))
                            except OSError:
                                continue
                    results = []
                    for candidate in candidates:
                        try:
                            for location in occurrences(text_of(candidate), name):
                                key = (candidate.casefold(), location['start']['line'], location['start']['character'])
                                if include or key not in declarations:
                                    results.append({'uri': Path(candidate).as_uri(), 'range': location})
                                    if len(results) >= 1000:
                                        return results
                        except OSError:
                            continue
                    return results
                return await asyncio.to_thread(collect)
            scoped = await asyncio.to_thread(self.indexes.scoped_search, name, path, params['position'], text, self.text)
            if scoped is not None:
                rows = scoped
            if not rows:
                return None
            if method == 'textDocument/hover':
                return {'contents': {'kind': 'markdown', 'value': '```pascal\n' + rows[0]['content'] + '\n```\n\nIndexed declaration'},
                        **({'scopeCandidate': rows[0]['scope_candidate']} if rows[0].get('scope_candidate') else {})}
            selected = [row for row in rows if row['is_declaration']] or rows[:1]
            return [dict(symbol(row)['location'], **({'scopeCandidate': row['scope_candidate']} if row.get('scope_candidate') else {}))
                    for row in selected]
        raise RpcError(-32601, 'Method not supported: ' + method)

    async def handle(self, message):
        ident = message.get('id')
        try:
            async with self.semaphore:
                params = message.get('params') or {}
                if not isinstance(params, dict):
                    raise RpcError(-32602, 'Parameters must be an object')
                value = await self.dispatch(message['method'], params)
            if 'id' in message:
                await self.send({'jsonrpc': '2.0', 'id': ident, 'result': value})
        except asyncio.CancelledError:
            if 'id' in message:
                await self.send({'jsonrpc': '2.0', 'id': ident, 'error': {'code': -32800, 'message': 'Request cancelled'}})
        except Exception as error:
            code = error.code if isinstance(error, RpcError) else -32602 if isinstance(error, (ValueError, KeyError, TypeError)) else -32603
            if 'id' in message:
                await self.send({'jsonrpc': '2.0', 'id': ident, 'error': {'code': code, 'message': str(error)}})
            else:
                print(str(error), file=sys.stderr, flush=True)
        finally:
            if 'id' in message:
                self.pending.pop(ident, None)

    async def run(self):
        try:
            while True:
                try:
                    message = await asyncio.to_thread(read_frame, sys.stdin.buffer)
                except RpcError as error:
                    await self.send({'jsonrpc': '2.0', 'id': None, 'error': {'code': error.code, 'message': str(error)}})
                    continue
                if message is None:
                    return 0 if self.shutdown else 1
                if not isinstance(message, dict) or message.get('jsonrpc') != '2.0' or not isinstance(message.get('method'), str):
                    await self.send({'jsonrpc': '2.0', 'id': None, 'error': {'code': -32600, 'message': 'Invalid JSON-RPC request'}})
                    continue
                if message['method'] == 'exit':
                    return 0 if self.shutdown else 1
                if message['method'] == '$/cancelRequest':
                    task = self.pending.get((message.get('params') or {}).get('id'))
                    if task:
                        task.cancel()
                    continue
                ident = message.get('id')
                if 'id' in message and (not isinstance(ident, (str, int)) or isinstance(ident, bool) or ident in self.pending):
                    await self.send({'jsonrpc': '2.0', 'id': None, 'error': {'code': -32600, 'message': 'Invalid or duplicate request id'}})
                    continue
                # Lifecycle and sync notifications are ordered before subsequent requests.
                if message['method'] in ('initialize', 'shutdown') or 'id' not in message:
                    await self.handle(message)
                else:
                    self.pending[ident] = asyncio.create_task(self.handle(message))
        finally:
            await self.close()

    async def close(self):
        self.shutdown = True
        tasks = list(self.pending.values())
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        await asyncio.gather(*(project.close() for project in self.projects))
        if self.native:
            await self.native.close()


def arguments():
    home = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--lookup-home', type=Path, default=home)
    parser.add_argument('--database', type=Path, default=home / 'delphi_symbols.db')
    parser.add_argument('--delphi-root', type=Path, default=Path(r'D:\Embarcadero RAD Studio\23.0'))
    parser.add_argument('--native-lsp', type=Path)
    parser.add_argument('--settings', type=Path)
    parser.add_argument('--native-timeout', type=float, default=20)
    parser.add_argument('--native-restart-attempts', type=int, default=3, help='Total restart budget per session; 0 disables recovery')
    parser.add_argument('--native-health-interval', type=float, default=30, help='Seconds between health checks; 0 disables heartbeat checks')
    parser.add_argument('--state-home', type=Path, default=Path(os.environ.get('LOCALAPPDATA', str(Path.home()))) / 'delphi-lookup')
    parser.add_argument('--index-only', action='store_true', help='Disable native semantic navigation')
    parser.add_argument('--no-index-project', dest='index_project', action='store_false')
    args = parser.parse_args()
    if not 0 <= args.native_restart_attempts <= 20 or not math.isfinite(args.native_timeout) or args.native_timeout <= 0 or not math.isfinite(args.native_health_interval) or args.native_health_interval < 0:
        parser.error('restart attempts must be 0..20, response timeout positive and health interval nonnegative')
    return args


if __name__ == '__main__':
    try:
        raise SystemExit(asyncio.run(Server(arguments()).run()))
    except (BrokenPipeError, EOFError, ValueError) as error:
        print(str(error), file=sys.stderr)
        raise SystemExit(1)
