"""Recovery policy independent of the licensed IDE: bounded retries and replay."""
import asyncio
import os
from pathlib import Path
import sys
import unittest

HOME = Path(os.environ.get('DELPHI_LOOKUP_TEST_HOME', str(Path(__file__).resolve().parents[1])))
sys.path.insert(0, str(HOME / 'LSP'))
from native_session import NativeSession


class Process:
    def __init__(self):
        self.returncode = None
        self.pid = 123
        self.exited = asyncio.Event()

    async def wait(self):
        await self.exited.wait()
        return self.returncode


class Peer:
    def __init__(self, hang=False):
        self.capabilities = {'hoverProvider': True}
        self.process = Process()
        self.transport_error = None
        self.pending = {}
        self.notifications = []
        self.hang = hang

    async def request(self, method, params, timeout):
        if self.hang:
            raise asyncio.TimeoutError()
        return {'method': method, 'params': params}

    async def notify(self, method, params):
        self.notifications.append((method, params))

    async def close(self):
        self.process.returncode = 0
        self.process.exited.set()


class RestartTests(unittest.IsolatedAsyncioTestCase):
    async def test_native_startup_failure_recovers_in_background(self):
        calls = []
        async def factory():
            calls.append(1)
            if len(calls) == 1:
                raise RuntimeError('native handshake interrupted')
            return Peer()
        async def noop(*args): pass
        session = NativeSession(factory, noop, noop, max_attempts=1, health_interval=0)
        await session.start()
        try:
            for _ in range(200):
                if session.state == 'connected':
                    break
                await asyncio.sleep(.02)
            self.assertEqual(session.state, 'connected')
            self.assertEqual(session.status()['attemptsUsed'], 1)
            self.assertEqual(len(calls), 2)
        finally:
            await session.close()

    async def test_total_attempt_budget_is_not_reset_by_calls(self):
        calls = []
        async def factory():
            calls.append(1)
            if len(calls) > 1:
                raise RuntimeError('persistent compiler failure')
            return Peer()
        async def noop(*args): pass
        session = NativeSession(factory, noop, noop, max_attempts=2, health_interval=0)
        await session.start()
        try:
            self.assertFalse(await session.restart(session.peer, 'crash'))
            self.assertEqual(session.status()['attemptsUsed'], 2)
            self.assertEqual(len(calls), 3)  # Initial start plus two retries.
            self.assertFalse(await session.restart(None, 'another call'))
            self.assertEqual(len(calls), 3)
            self.assertEqual(session.status()['state'], 'exhausted')
        finally:
            await session.close()

    async def test_concurrent_failures_restart_one_generation_and_replay(self):
        peers = []
        document = {'text': 'latest unsaved text', 'version': 7}
        async def factory():
            peer = Peer()
            peers.append(peer)
            return peer
        async def replay(peer):
            await peer.notify('textDocument/didOpen', dict(document))
        async def log(message): pass
        session = NativeSession(factory, replay, log, max_attempts=3, health_interval=0)
        await session.start()
        try:
            old = session.peer
            result = await asyncio.gather(session.restart(old, 'request A'), session.restart(old, 'request B'))
            self.assertEqual(result, [True, True])
            self.assertEqual(len(peers), 2)
            self.assertEqual(session.status()['attemptsUsed'], 1)
            self.assertEqual(peers[-1].notifications, [('textDocument/didOpen', document)])
        finally:
            await session.close()

    async def test_hung_request_is_retried_on_replacement_peer(self):
        peers = []
        async def factory():
            peer = Peer(hang=not peers)
            peers.append(peer)
            return peer
        async def noop(*args): pass
        session = NativeSession(factory, noop, noop, max_attempts=1, health_interval=0)
        await session.start()
        try:
            params = {'position': {'line': 4, 'character': 9}}
            result = await session.request('textDocument/definition', params)
            self.assertEqual(result, {'method': 'textDocument/definition', 'params': params})
            self.assertEqual(session.status()['attemptsUsed'], 1)
        finally:
            await session.close()

    async def test_health_watchdog_detects_an_idle_hang(self):
        peers = []
        async def factory():
            peer = Peer(hang=not peers)
            peers.append(peer)
            return peer
        async def noop(*args): pass
        session = NativeSession(factory, noop, noop, max_attempts=1, health_interval=.01,
                                health_params={'textDocument': {'uri': 'file:///project.pas'}})
        await session.start()
        try:
            for _ in range(200):
                if len(peers) == 2 and session.state == 'connected':
                    break
                await asyncio.sleep(.02)
            self.assertEqual(len(peers), 2)
            self.assertEqual(session.status()['attemptsUsed'], 1)
        finally:
            await session.close()

    async def test_preparation_timeout_uses_the_same_restart_budget(self):
        peers = []
        async def factory():
            peer = Peer()
            peers.append(peer)
            return peer
        async def prepare(peer):
            if peer is peers[0]:
                raise asyncio.TimeoutError('compiler-model preparation timed out')
        async def noop(*args): pass
        session = NativeSession(factory, noop, noop, max_attempts=1, health_interval=0, prepare=prepare)
        await session.start()
        try:
            result = await session.request('textDocument/definition', {})
            self.assertEqual(result['method'], 'textDocument/definition')
            self.assertEqual(len(peers), 2)
            self.assertEqual(session.status()['attemptsUsed'], 1)
        finally:
            await session.close()

    async def test_zero_budget_disables_restart(self):
        async def factory(): return Peer()
        async def noop(*args): pass
        session = NativeSession(factory, noop, noop, max_attempts=0, health_interval=0)
        await session.start()
        try:
            self.assertFalse(await session.restart(session.peer, 'crash'))
            self.assertEqual(session.status()['attemptsUsed'], 0)
            self.assertEqual(session.status()['state'], 'exhausted')
        finally:
            await session.close()

    async def test_query_cancellation_does_not_cancel_backend_recovery(self):
        peers = []
        async def factory():
            peer = Peer(hang=not peers)
            peers.append(peer)
            return peer
        async def noop(*args): pass
        session = NativeSession(factory, noop, noop, max_attempts=1, health_interval=0)
        await session.start()
        try:
            query = asyncio.create_task(session.request('definition', {}))
            while session.state != 'restarting':
                await asyncio.sleep(.01)
            query.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await query
            for _ in range(200):
                if session.state == 'connected':
                    break
                await asyncio.sleep(.02)
            self.assertEqual(session.state, 'connected')
            self.assertEqual(len(peers), 2)
            self.assertEqual(session.status()['attemptsUsed'], 1)
        finally:
            await session.close()

    async def test_document_changes_during_recovery_are_replayed(self):
        peers, calls = [], []
        entered, proceed = asyncio.Event(), asyncio.Event()
        document = {'version': 1, 'text': 'before restart'}
        async def factory():
            peer = Peer()
            peers.append(peer)
            return peer
        async def replay(peer):
            calls.append(1)
            await peer.notify('document', dict(document))
            if len(calls) == 2:
                entered.set()
                await proceed.wait()
        async def noop(*args): pass
        session = NativeSession(factory, replay, noop, max_attempts=1, health_interval=0)
        await session.start()
        try:
            recovery = asyncio.create_task(session.restart(session.peer, 'crash'))
            await asyncio.wait_for(entered.wait(), 3)
            document.update(version=2, text='typed during recovery')
            await session.notify('textDocument/didChange', {})
            proceed.set()
            self.assertTrue(await recovery)
            self.assertEqual(peers[-1].notifications[-1], ('document', document))
        finally:
            await session.close()


if __name__ == '__main__':
    unittest.main()
