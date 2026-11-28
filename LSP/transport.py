"""LSP UTF-8 framing and an isolated asynchronous native server connection."""
import asyncio
import json
import os
import subprocess
from collections import deque

MAX_CONTENT = 16 * 1024 * 1024


class RpcError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def encode(message):
    body = json.dumps(message, ensure_ascii=False, allow_nan=False).encode('utf-8')
    return f'Content-Length: {len(body)}\r\n\r\n'.encode('ascii') + body


def read_frame(stream):
    headers, size = {}, 0
    while True:
        line = stream.readline(8193)
        if not line:
            return None
        size += len(line)
        if size > 8192 or not line.endswith(b'\n'):
            raise ValueError('Oversized LSP header')
        if line in (b'\r\n', b'\n'):
            break
        key, value = line.decode('ascii').split(':', 1)
        key = key.strip().lower()
        if key in headers:
            raise ValueError('Duplicate LSP header')
        headers[key] = value.strip()
    length = int(headers.get('content-length', -1))
    if not 0 <= length <= MAX_CONTENT:
        raise ValueError('Invalid LSP Content-Length')
    data = bytearray()
    while len(data) < length:
        part = stream.read(length - len(data))
        if not part:
            raise EOFError('Truncated LSP content')
        data.extend(part)
    try:
        return json.loads(data.decode('utf-8'))
    except (UnicodeError, json.JSONDecodeError) as error:
        raise RpcError(-32700, 'Invalid JSON') from error


class NativePeer:
    def __init__(self, notify, configuration, folders):
        self.process = None
        self.pending = {}
        self.sequence = 0
        self.notify_client = notify
        self.configuration = configuration
        self.folders = folders
        self.capabilities = {}
        self.transport_error = None
        self.stderr_tail = deque(maxlen=30)
        self.tasks = []
        self.lock = asyncio.Lock()

    async def start(self, executable, cwd, env):
        command = executable if isinstance(executable, list) else [str(executable)]
        self.process = await asyncio.create_subprocess_exec(*command, cwd=str(cwd), env=env,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0,
            stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
        self.tasks = [asyncio.create_task(self.read()), asyncio.create_task(self.stderr())]

    async def stderr(self):
        while line := await self.process.stderr.readline():
            self.stderr_tail.append(line.decode('utf-8', errors='replace')[:2000])

    async def send(self, message):
        if self.process is None or self.process.returncode is not None or self.transport_error:
            raise RpcError(-32001, 'Native DelphiLSP is disconnected')
        async with self.lock:
            self.process.stdin.write(encode(message))
            await self.process.stdin.drain()

    async def notify(self, method, params=None):
        await self.send({'jsonrpc': '2.0', 'method': method, 'params': params})

    async def request(self, method, params=None, timeout=20):
        self.sequence += 1
        ident = self.sequence
        future = asyncio.get_running_loop().create_future()
        self.pending[ident] = future
        try:
            await self.send({'jsonrpc': '2.0', 'id': ident, 'method': method, 'params': params})
            reply = await asyncio.wait_for(future, timeout)
            if 'error' in reply:
                raise RpcError(reply['error']['code'], reply['error']['message'])
            return reply.get('result')
        except (asyncio.CancelledError, asyncio.TimeoutError):
            try:
                await self.notify('$/cancelRequest', {'id': ident})
            except (Exception, asyncio.CancelledError):
                pass
            raise
        finally:
            self.pending.pop(ident, None)

    async def read(self):
        try:
            while True:
                header = await self.process.stdout.readuntil(b'\r\n\r\n')
                fields = dict(line.split(':', 1) for line in header.decode('ascii').strip().split('\r\n'))
                size = int(next(v for k, v in fields.items() if k.lower() == 'content-length'))
                if not 0 <= size <= MAX_CONTENT:
                    raise ValueError('Invalid native LSP frame length')
                message = json.loads(await self.process.stdout.readexactly(size))
                if 'method' not in message:
                    future = self.pending.get(message.get('id'))
                    if future is not None and not future.done():
                        future.set_result(message)
                elif 'id' in message:
                    method = message['method']
                    if method == 'workspace/configuration':
                        value = []
                        for item in message.get('params', {}).get('items', []):
                            settings = self.configuration['settings']
                            section = item.get('section')
                            value.append(settings.get(section, settings) if section else settings)
                    elif method == 'workspace/workspaceFolders':
                        value = self.folders
                    elif method == 'window/workDoneProgress/create':
                        value = None
                    elif method == 'workspace/applyEdit':
                        value = {'applied': False, 'failureReason': 'Read-only navigation server'}
                    else:
                        await self.send({'jsonrpc': '2.0', 'id': message['id'],
                                         'error': {'code': -32601, 'message': 'Unsupported native server request'}})
                        continue
                    await self.send({'jsonrpc': '2.0', 'id': message['id'], 'result': value})
                else:
                    await self.notify_client(message)
        except (Exception, asyncio.CancelledError) as error:
            self.transport_error = str(error) or 'Native transport closed'
            for future in list(self.pending.values()):
                if not future.done():
                    future.set_exception(RpcError(-32001, 'Native LSP transport closed: ' + str(error)))

    async def close(self):
        if self.process is not None and self.process.returncode is None:
            try:
                await self.request('shutdown', timeout=2)
                await self.notify('exit')
                await asyncio.wait_for(self.process.wait(), 2)
            except (Exception, asyncio.CancelledError):
                if self.process.returncode is None:
                    self.process.kill()
                    await self.process.wait()
        for task in self.tasks:
            task.cancel()
        await asyncio.gather(*self.tasks, return_exceptions=True)
