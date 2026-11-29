"""Official MCP SDK -> installed/common engine -> AST scope candidates."""
import asyncio
import importlib.util
import json
import os
from pathlib import Path
import sys
import unittest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

REPO = Path(os.environ.get('DELPHI_LOOKUP_TEST_HOME', str(Path(__file__).resolve().parents[1])))


class ScopeMcpTests(unittest.IsolatedAsyncioTestCase):
    async def test_scope_navigation_at_original_use_site(self):
        spec = importlib.util.spec_from_file_location('scope_fixture', Path(__file__).with_name('test-scope-graph.py'))
        module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
        module.GraphTests.setUpClass(); fixture = module.GraphTests(); fixture.setUp()
        try:
            parameters = StdioServerParameters(command=sys.executable,
                args=[str(REPO / 'LSP/mcp_bridge.py'), '--lookup-home', str(REPO),
                      '--database', str(fixture.db), '--state-home', str(fixture.base / 'mcp-state')])
            async with stdio_client(parameters) as streams:
                async with ClientSession(*streams) as session:
                    await session.initialize()
                    async def call(name, arguments=None):
                        reply = await session.call_tool(name, arguments or {})
                        self.assertFalse(reply.isError, reply)
                        return reply.structuredContent or json.loads(reply.content[0].text)
                    await call('delphi_connect', dict(workspace=str(fixture.root), index_only=True,
                        delphi_root=str(module.RAD), settings_file=str(fixture.settings)))
                    for _ in range(100):
                        status = await call('delphi_status')
                        if status['projects'][0]['state'] in ('ready', 'failed'):
                            break
                        await asyncio.sleep(.1)
                    self.assertEqual(status['projects'][0]['state'], 'ready', status)
                    site = module.position(module.SOURCE, 'Value := 2')
                    reply = await call('delphi_navigation', dict(file=str(fixture.unit), operation='definition', **site))
                    self.assertEqual(reply['backend'], 'index'); self.assertTrue(reply['approximate'])
                    self.assertEqual(len(reply['result']), 1)
                    result = reply['result'][0]
                    self.assertEqual(result['range']['start']['line'], 12)
                    self.assertEqual(result['scopeCandidate']['configurationFingerprint'], status['projects'][0]['contextFingerprint'])
                    self.assertEqual(result['scopeCandidate']['reason'], 'lexical scope')
                    site = module.position(module.SOURCE, 'SharedName;')
                    reply = await call('delphi_navigation', dict(file=str(fixture.unit), operation='definition', **site))
                    self.assertEqual({r['scopeCandidate']['unitName'] for r in reply['result']}, {'Alpha', 'Beta'})
        finally:
            fixture.doCleanups()


if __name__ == '__main__':
    unittest.main()
