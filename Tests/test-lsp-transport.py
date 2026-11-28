"""Independent protocol peer: cancellation, backend crashes and frame limits."""
import asyncio
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

HOME = Path(os.environ.get('DELPHI_LOOKUP_TEST_HOME', str(Path(__file__).resolve().parents[1])))
sys.path.insert(0, str(HOME / 'LSP'))
from transport import NativePeer, RpcError, encode, read_frame

PEER = r'''
import json,sys
def send(message):
    body=json.dumps(message,ensure_ascii=False).encode('utf-8')
    sys.stdout.buffer.write(f'Content-Length: {len(body)}\r\n\r\n'.encode()+body)
    sys.stdout.buffer.flush()
waiting=None
while True:
    headers={}
    while True:
        line=sys.stdin.buffer.readline()
        if not line: sys.exit(0)
        if line==b'\r\n': break
        k,v=line.decode().split(':',1);headers[k.lower()]=v.strip()
    m=json.loads(sys.stdin.buffer.read(int(headers['content-length'])))
    method=m.get('method')
    if method=='exit': break
    if method=='crash': sys.exit(7)
    if method=='oversize':
        sys.stdout.buffer.write(b'Content-Length: 999999999\r\n\r\n');sys.stdout.buffer.flush();continue
    if method=='wait': continue
    if method=='$/cancelRequest':
        send({'jsonrpc':'2.0','method':'test/cancelled','params':m['params']});continue
    if method=='configuration':
        waiting=m['id'];send({'jsonrpc':'2.0','id':'config','method':'workspace/configuration','params':{'items':[{'section':'compiler'}]}});continue
    if m.get('id')=='config':
        send({'jsonrpc':'2.0','id':waiting,'result':m['result']});continue
    if 'id' in m: send({'jsonrpc':'2.0','id':m['id'],'result':m.get('params')})
'''


class FrameTests(unittest.TestCase):
    def test_utf8_and_fragment_boundaries(self):
        message = {'jsonrpc': '2.0', 'id': 2**40, 'method': 'search', 'params': {'query': 'Класс ✅'}}
        data = encode(message)
        self.assertEqual(read_frame(io.BytesIO(data)), message)
        self.assertEqual(int(data.split(b'\r\n')[0].split(b':')[1]), len(data.split(b'\r\n\r\n', 1)[1]))

    def test_reject_oversized_and_truncated_frames(self):
        with self.assertRaises(ValueError):
            read_frame(io.BytesIO(b'Content-Length: 999999999\r\n\r\n'))
        with self.assertRaises(EOFError):
            read_frame(io.BytesIO(b'Content-Length: 10\r\n\r\n{}'))
        with self.assertRaises(ValueError):
            read_frame(io.BytesIO(b'Content-Length: 2\r\nContent-Length: 2\r\n\r\n{}'))

    def test_malformed_json_is_parse_error(self):
        with self.assertRaises(RpcError) as error:
            read_frame(io.BytesIO(b'Content-Length: 1\r\n\r\n{'))
        self.assertEqual(error.exception.code, -32700)


class PeerTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        script = root / 'peer.py'
        script.write_text(PEER, encoding='utf-8')
        self.notifications = asyncio.Queue()
        self.peer = NativePeer(self.notifications.put, {'settings': {'compiler': {'dll': 'selected'}}}, [])
        await self.peer.start([sys.executable, '-u', str(script)], root, os.environ.copy())

    async def asyncTearDown(self):
        await self.peer.close()
        self.temp.cleanup()

    async def test_cancellation_does_not_break_next_request(self):
        task = asyncio.create_task(self.peer.request('wait', timeout=30))
        await asyncio.sleep(.1)
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        notification = await asyncio.wait_for(self.notifications.get(), 2)
        self.assertEqual(notification['method'], 'test/cancelled')
        self.assertEqual(await self.peer.request('ping', {'unicode': 'τ ✅'}), {'unicode': 'τ ✅'})

    async def test_configuration_request_while_awaiting_result(self):
        self.assertEqual(await self.peer.request('configuration'), [{'dll': 'selected'}])

    async def test_crash_fails_pending_requests_immediately(self):
        with self.assertRaises(RpcError):
            await self.peer.request('crash', timeout=2)
        self.assertTrue(self.peer.transport_error)
        with self.assertRaises(RpcError):
            await self.peer.request('ping', timeout=2)

    async def test_oversized_native_frame_fails_pending_requests(self):
        with self.assertRaises(RpcError):
            await self.peer.request('oversize', timeout=2)


if __name__ == '__main__':
    unittest.main()
