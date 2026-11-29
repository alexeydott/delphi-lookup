"""Compiler-model preparation for unsaved cross-unit navigation, without an IDE."""
import asyncio
import copy
import os
from pathlib import Path
from types import SimpleNamespace
import sys
import tempfile
import unittest

HOME = Path(os.environ.get('DELPHI_LOOKUP_TEST_HOME', str(Path(__file__).resolve().parents[1])))
sys.path.insert(0, str(HOME / 'LSP'))
from native_session import NativeSession
if os.name == 'nt':
    from delphi_lsp import Server


class Process:
    def __init__(self):
        self.pid, self.returncode = 123, None
        self.exited = asyncio.Event()

    async def wait(self):
        await self.exited.wait()
        return self.returncode


class LazyPeer:
    """Notifications stage text; querying a module builds its compiler model."""
    def __init__(self):
        self.capabilities = {'hoverProvider': True, 'definitionProvider': True}
        self.process = Process()
        self.transport_error = None
        self.pending = {}
        self.documents, self.models, self.calls = {}, {}, []
        self.delay = 0

    async def notify(self, method, params):
        uri = params['textDocument']['uri']
        if method == 'textDocument/didClose':
            self.documents.pop(uri, None)
            self.models.pop(uri, None)
        else:
            text = params['textDocument'].get('text') if method.endswith('didOpen') else params['contentChanges'][0]['text']
            self.documents[uri] = text

    async def request(self, method, params, timeout):
        self.calls.append((method, copy.deepcopy(params)))
        if self.delay:
            await asyncio.sleep(self.delay)
        uri = params['textDocument']['uri']
        if method == 'textDocument/hover':
            self.models[uri] = self.documents[uri]
            return None  # A module query need not have a symbol at line zero.
        if method == 'textDocument/definition':
            provider = next(u for u in self.documents if u.endswith('ZProvider.pas'))
            if self.models.get(provider) == self.documents[provider]:
                return {'uri': provider, 'range': {'start': {'line': 2, 'character': 0}, 'end': {'line': 2, 'character': 0}}}
            return None
        raise AssertionError(method)

    async def close(self):
        self.process.returncode = 0
        self.process.exited.set()


class NoIndex:
    def scoped_search(self, *args):
        return None

    def search(self, *args):
        return []


@unittest.skipUnless(os.name == 'nt', 'The hybrid engine uses Windows project-index locking')
class ModelSyncTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='lookup-model-sync-')
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.consumer, self.provider = self.root/'AConsumer.pas', self.root/'ZProvider.pas'
        self.server = Server(SimpleNamespace(database=self.root/'absent.db', native_timeout=1), event_sink=self.noop)
        self.server.initialized = True
        self.server.indexes = NoIndex()
        self.peers = []
        async def factory():
            peer = LazyPeer()
            self.peers.append(peer)
            return peer
        self.server.native = NativeSession(factory, self.server.restore_native_documents, self.noop,
            max_attempts=1, timeout=1, health_interval=0, prepare=self.server.prepare_native_documents)
        await self.server.native.start()
        self.addAsyncCleanup(self.server.native.close)
        # The dependent module sorts before its provider during replay.
        for path, text in [(self.consumer, 'unit AConsumer; interface uses ZProvider;\nvar Value: TUnsaved;\nimplementation end.'),
                           (self.provider, 'unit ZProvider; interface\ntype\n TUnsaved = class end;\nimplementation end.')]:
            await self.server.dispatch('textDocument/didOpen', {'textDocument': {
                'uri': path.as_uri(), 'version': 7, 'languageId': 'pascal', 'text': text}})
        self.params = {'textDocument': {'uri': self.consumer.as_uri()}, 'position': {'line': 1, 'character': 13}}

    async def noop(self, *args):
        pass

    async def definition(self):
        result = await self.server.dispatch('delphi/navigation', {'method':'textDocument/definition', 'params':self.params})
        self.assertEqual(result['backend'], 'native', result)
        self.assertFalse(result['approximate'])
        self.assertEqual(result['result']['uri'], self.provider.as_uri())
        self.assertEqual(self.peers[-1].calls[-1], ('textDocument/definition', self.params))
        return result

    async def test_first_use_site_query_prepares_both_unsaved_models(self):
        await self.definition()
        self.assertEqual([params['textDocument']['uri'] for method, params in self.peers[-1].calls[:-1]],
                         [self.consumer.as_uri(), self.provider.as_uri()])
        self.assertFalse(self.consumer.exists())
        self.assertFalse(self.provider.exists())

    async def test_first_query_after_restart_needs_no_client_warmup(self):
        await self.definition()
        old = self.server.native.peer
        self.assertTrue(await self.server.native.restart(old, 'simulated transport failure'))
        replacement = self.server.native.peer
        self.assertEqual(set(replacement.models), {self.consumer.as_uri(), self.provider.as_uri()})
        await self.definition()
        self.assertEqual([m for m, _ in replacement.calls], ['textDocument/hover', 'textDocument/hover', 'textDocument/definition'])
        self.assertEqual(self.server.native.status()['attemptsUsed'], 1)

    async def test_new_buffer_version_is_prepared_once(self):
        await self.definition()
        peer = self.peers[-1]
        await self.definition()
        self.assertEqual(len([m for m, _ in peer.calls if m.endswith('hover')]), 2)
        await self.server.dispatch('textDocument/didChange', {'textDocument': {'uri':self.provider.as_uri(), 'version':8},
            'contentChanges':[{'text':'unit ZProvider; interface type TUnsaved = class end; implementation end.'}]})
        await self.definition()
        self.assertEqual(len([m for m, _ in peer.calls if m.endswith('hover')]), 3)
        self.assertEqual(peer.models[self.provider.as_uri()], self.server.text(self.provider))

    async def test_concurrent_navigation_shares_document_preparation(self):
        self.peers[-1].delay = .01
        await asyncio.gather(*(self.definition() for _ in range(4)))
        self.assertEqual(len([m for m, _ in self.peers[-1].calls if m.endswith('hover')]), 2)

    async def test_preparation_has_one_deadline_for_all_documents(self):
        self.server.args.native_timeout = .03
        peer = self.peers[-1]
        request = peer.request
        async def blocked(method, params, timeout):
            if params['textDocument']['uri'] == self.provider.as_uri():
                await asyncio.Event().wait()
            return await request(method, params, timeout)
        peer.request = blocked
        with self.assertRaises(asyncio.TimeoutError):
            await self.server.prepare_native_documents(peer)
        self.assertEqual(peer.prepared_documents, {self.consumer.as_uri():7})

    async def test_close_reopen_with_reused_version_prepares_new_text(self):
        await self.definition()
        await self.server.dispatch('textDocument/didClose', {'textDocument': {'uri':self.provider.as_uri()}})
        value = 'unit ZProvider; interface type TUnsaved = class end; implementation end.'
        await self.server.dispatch('textDocument/didOpen', {'textDocument': {
            'uri':self.provider.as_uri(), 'version':7, 'languageId':'pascal', 'text':value}})
        await self.definition()
        self.assertEqual(self.peers[-1].models[self.provider.as_uri()], value)

    async def test_equivalent_encoded_document_uri_shares_model_state(self):
        encoded = self.provider.as_uri().replace('ZProvider', '%5AProvider')
        await self.server.dispatch('textDocument/didClose', {'textDocument': {'uri':encoded}})
        value = 'unit ZProvider; interface type TUnsaved = class end; implementation end.'
        await self.server.dispatch('textDocument/didOpen', {'textDocument': {
            'uri':encoded, 'version':1, 'languageId':'pascal', 'text':value}})
        await self.definition()
        self.assertEqual(self.peers[-1].models[self.provider.as_uri()], value)
        self.assertNotIn(encoded, self.server.native_documents)

    async def test_replay_snapshot_does_not_mark_newer_unsent_version_prepared(self):
        peer = self.peers[-1]
        self.server.native_documents[self.provider.as_uri()] = 9
        await self.server.prepare_native_documents(peer, {self.consumer.as_uri():7, self.provider.as_uri():7})
        self.assertEqual(peer.prepared_documents[self.provider.as_uri()], 7)

    async def test_backend_without_hover_is_not_sent_unsupported_requests(self):
        peer = self.peers[-1]
        peer.capabilities.pop('hoverProvider')
        await self.server.prepare_native_documents(peer)
        self.assertEqual(peer.calls, [])


if __name__ == '__main__':
    unittest.main()
