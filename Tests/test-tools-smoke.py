"""Real indexer, lookup and framed LSP checks against an isolated fixture DB."""
import argparse
from contextlib import closing
import json
import queue
import sqlite3
import subprocess
import tempfile
import threading
from pathlib import Path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--bin-dir', type=Path, default=Path(__file__).resolve().parents[1])
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix='lookup-smoke-') as tmp:
        root = Path(tmp)
        source = root / 'Smoke.pas'
        source.write_text("unit Smoke; interface type TSmokePublic = class end;\n"
                          "implementation const SmokeInternal = 'Unicode τ → ≥ ✅'; end.", encoding='utf-8-sig')
        db = root / 'symbols.db'
        def run(name, *arguments):
            return subprocess.run([str(args.bin_dir / name), *map(str, arguments)],
                                  capture_output=True, timeout=60, check=True).stdout.decode('utf-8-sig' if name == 'delphi-lookup.exe' else 'mbcs')
        run('delphi-indexer.exe', root, '--no-config', '--database', db, '--category', 'user', '--force')
        with closing(sqlite3.connect(db)) as conn:
            assert conn.execute('select value from metadata where key="index_format"').fetchone() == ('14',)
            content = conn.execute('select content from symbols where name="SmokeInternal"').fetchone()[0]
            assert 'τ → ≥ ✅' in content
        found = run('delphi-lookup.exe', 'SmokeInternal', '--no-config', '--database', db)
        assert 'SmokeInternal' in found and 'τ → ≥ ✅' in found, found
        proc = subprocess.Popen([str(args.bin_dir / 'delphi-lsp-server.exe'), '--database', str(db)],
                                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        responses = queue.Queue()
        def read():
            try:
                while True:
                    headers = {}
                    while True:
                        line = proc.stdout.readline()
                        if not line:
                            return
                        if line == b'\r\n':
                            break
                        key, value = line.decode().split(':', 1)
                        headers[key.lower()] = value.strip()
                    responses.put(json.loads(proc.stdout.read(int(headers['content-length']))))
            except Exception as error:
                responses.put(error)
        threading.Thread(target=read, daemon=True).start()
        def send(method, params, ident=None):
            message = dict(jsonrpc='2.0', method=method, params=params)
            if ident is not None:
                message['id'] = ident
            body = json.dumps(message).encode()
            proc.stdin.write(f'Content-Length: {len(body)}\r\n\r\n'.encode() + body)
            proc.stdin.flush()
            if ident is not None:
                while True:
                    response = responses.get(timeout=15)
                    if isinstance(response, Exception):
                        raise response
                    if response.get('id') == ident:
                        assert 'error' not in response, response
                        return response.get('result')
        try:
            init = send('initialize', {'processId': None, 'rootUri': root.as_uri(), 'capabilities': {}}, 1)
            assert init['capabilities']['workspaceSymbolProvider']
            send('initialized', {})
            symbols = send('workspace/symbol', {'query': 'TSmokePublic'}, 2)
            assert any(s['name'] == 'TSmokePublic' for s in symbols), symbols
            symbols = send('workspace/symbol', {'query': 'SmokeInternal'}, 3)
            assert any(s['name'] == 'SmokeInternal' for s in symbols), symbols
            send('shutdown', None, 4)
            send('exit', None)
            assert proc.wait(timeout=10) == 0
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()
            proc.stdin.close()
            proc.stdout.close()
    print('PASS: index format, full implementation, Unicode lookup, LSP initialize/search/shutdown')


if __name__ == '__main__':
    main()
