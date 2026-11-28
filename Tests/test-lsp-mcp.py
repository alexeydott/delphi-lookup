"""Real MCP SDK client -> typed adapter -> shared engine -> selected DelphiLSP."""
import asyncio
import json
import os
import importlib.util
from pathlib import Path
import sys
import tempfile
import unittest

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

REPO = Path(os.environ.get('DELPHI_LOOKUP_TEST_HOME', str(Path(__file__).resolve().parents[1])))


class McpTests(unittest.IsolatedAsyncioTestCase):
    async def test_real_mcp_native_navigation(self):
        spec = importlib.util.spec_from_file_location('contract_fixture', Path(__file__).with_name('test-lsp-contract.py'))
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        fixture = module.ContractTests
        fixture.setUpClass()
        try:
            fixture.unit.write_text(fixture.unit.read_text(encoding='utf-8').replace('implementation\n',
                '{$IFDEF DEBUG}const DebugContextChoice = 2;{$ELSE}const ReleaseContextChoice = 3;{$ENDIF}\nimplementation\n', 1), encoding='utf-8')
            fixture.main.write_text(fixture.main.read_text(encoding='utf-8').replace('Twice(2)', 'Twice(DebugContextChoice)'), encoding='utf-8')
            parameters = StdioServerParameters(command=sys.executable,
                args=[str(REPO / 'LSP/mcp_bridge.py'), '--lookup-home', str(REPO),
                      '--database', str(fixture.db), '--state-home', str(fixture.root / 'mcp-state')])
            async with stdio_client(parameters) as streams:
                async with ClientSession(*streams) as session:
                    await session.initialize()
                    async def call(name, arguments):
                        reply = await session.call_tool(name, arguments)
                        self.assertFalse(reply.isError, reply)
                        return reply.structuredContent or json.loads(reply.content[0].text)
                    status = await call('delphi_connect', {'workspace': str(fixture.project),
                        'settings_file': str(fixture.config)})
                    self.assertEqual(status['native']['state'], 'connected', status)
                    await call('delphi_open_document', {'file': str(fixture.main)})
                    for _ in range(50):
                        nav = await call('delphi_navigation', {'file': str(fixture.main),
                            'operation': 'definition', 'line': 4, 'character': 7})
                        if nav['backend'] == 'native' and nav['result']:
                            break
                        await asyncio.sleep(.2)
                    self.assertEqual(nav['backend'], 'native', nav)
                    self.assertFalse(nav['approximate'])
                    locations = nav['result'] if isinstance(nav['result'], list) else [nav['result']]
                    self.assertIn('MathUnit.pas', locations[0].get('uri', locations[0].get('targetUri', '')))
                    for _ in range(100):
                        state = await call('delphi_status', {})
                        if state['projects'][0]['state'] in ('ready', 'failed'):
                            break
                        await asyncio.sleep(.1)
                    self.assertEqual(state['projects'][0]['state'], 'ready', state)
                    found = await call('delphi_search', {'query': 'DebugContextChoice', 'scope': 'project'})
                    self.assertTrue(found['results'])
                    absent = await call('delphi_search', {'query': 'ReleaseContextChoice', 'scope': 'project'})
                    self.assertEqual(absent['results'], [])
                    nav = await call('delphi_navigation', {'file': str(fixture.main),
                        'operation': 'definition', 'line': 4, 'character': 15})
                    self.assertEqual(nav['backend'], 'native', nav)
                    self.assertTrue(nav['result'], nav)
        finally:
            fixture.tearDownClass()

    async def test_real_search_navigation_and_unsaved_document(self):
        with tempfile.TemporaryDirectory(prefix='lookup-mcp-') as temp:
            root = Path(temp)
            source = root / 'Example.pas'
            source.write_text('unit Example; interface\nconst UniqueMcpValue = 42;\nimplementation end.', encoding='utf-8')
            main = root / 'Example.dpr'
            main.write_text('program Example; uses Example; begin end.', encoding='utf-8')
            settings = root / 'Example.delphilsp.json'
            settings.write_text(json.dumps({'settings': {'project': main.as_uri(),
                'dllname': 'dcc32290.dll', 'dccOptions': '-DPROJECT_CONTEXT',
                'browsingPaths': [root.as_uri()]}}), encoding='utf-8')
            parameters = StdioServerParameters(command=sys.executable,
                args=[str(REPO / 'LSP/mcp_bridge.py'), '--lookup-home', str(REPO),
                      '--database', str(root / 'absent-shared.db'), '--state-home', str(root.parent / (root.name + '-state'))])
            async with stdio_client(parameters) as streams:
                async with ClientSession(*streams) as session:
                    await session.initialize()
                    tools = await session.list_tools()
                    by_name = {tool.name: tool for tool in tools.tools}
                    self.assertEqual(set(by_name), {'delphi_connect', 'delphi_search', 'delphi_navigation',
                        'delphi_open_document', 'delphi_status', 'delphi_reindex'})
                    self.assertEqual(by_name['delphi_search'].inputSchema['properties']['scope']['enum'], ['project', 'index', 'all'])
                    self.assertEqual(by_name['delphi_connect'].inputSchema['properties']['native_restart_attempts']['maximum'], 20)
                    invalid = await session.call_tool('delphi_search', {'query': 'X', 'scope': 'invalid'})
                    self.assertTrue(invalid.isError)
                    async def call(name, arguments=None):
                        reply = await session.call_tool(name, arguments or {})
                        self.assertFalse(reply.isError, reply)
                        if reply.structuredContent:
                            return reply.structuredContent
                        return json.loads(reply.content[0].text)
                    status = await call('delphi_connect', {'workspace': str(root), 'index_only': True,
                                                         'settings_file': str(settings)})
                    self.assertEqual(status['apiVersion'], '2.0')
                    self.assertEqual(status['projects'][0]['target']['platform'], 'Win32')
                    self.assertIn('PROJECT_CONTEXT', status['projects'][0]['target']['defines'])
                    for _ in range(100):
                        status = await call('delphi_status')
                        if status['projects'][0]['state'] in ('ready', 'failed'):
                            break
                        await asyncio.sleep(.1)
                    self.assertEqual(status['projects'][0]['state'], 'ready', status)
                    found = await call('delphi_search', {'query': 'UniqueMcpValue', 'scope': 'project'})
                    self.assertEqual(found['results'][0]['name'], 'UniqueMcpValue')
                    unsaved = root / 'Unsaved.pas'
                    await call('delphi_open_document', {'file': str(unsaved), 'text': 'UniqueMcpValue'})
                    nav = await call('delphi_navigation', {'file': str(unsaved), 'operation': 'definition', 'character': 3})
                    self.assertEqual(nav['backend'], 'index')
                    self.assertTrue(nav['approximate'])
                    self.assertEqual(nav['result'][0]['uri'], source.as_uri())
                    self.assertFalse(unsaved.exists())
                    changed = json.loads(settings.read_text())
                    changed['settings']['dccOptions'] = '-DCHANGED_CONFIGURATION'
                    settings.write_text(json.dumps(changed), encoding='utf-8')
                    await call('delphi_reindex')
                    for _ in range(100):
                        status = await call('delphi_status')
                        if status['projects'][0]['state'] == 'failed':
                            break
                        await asyncio.sleep(.1)
                    self.assertTrue(status['projects'][0]['requiresReconnect'], status)
                    found = await call('delphi_search', {'query': 'UniqueMcpValue', 'scope': 'project'})
                    self.assertEqual(found['results'], [])


if __name__ == '__main__':
    unittest.main()
