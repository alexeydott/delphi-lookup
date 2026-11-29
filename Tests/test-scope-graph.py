"""Anonymous AST graph -> index -> current hybrid/MCP candidate navigation."""
from contextlib import closing
import importlib.util
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / 'LSP'))
from index_context import IndexContext
from indexed import Indexes, source_text, symbol, utf16_len
from toolchain import child_environment, native_configuration
spec = importlib.util.spec_from_file_location('scope_contract', Path(__file__).with_name('test-lsp-contract.py'))
contract = importlib.util.module_from_spec(spec); spec.loader.exec_module(contract)
RAD = Path(os.environ.get('DELPHI_LOOKUP_TEST_IDE', r'D:\Embarcadero RAD Studio\23.0'))

SOURCE = """unit Example;
interface
uses Alpha, Beta;
type TBase = class public Common: Integer; end;
 TAlias = TBase;
 TChild = class(TAlias) private FField: Integer; strict private FStrict: Integer; public procedure Work; end;
var Value: Integer; Obj: TChild;
const Exported = SharedName;
procedure Run;
implementation
uses Hidden;
procedure Run;
var Value: Integer;
 procedure Inner(Value: string);
 begin Value := 'inner'; end;
begin
 {😀} Value := 2;
 begin var BlockOnly: Integer; BlockOnly := Value; end;
 BlockOnly := 1;
 SharedName;
 HiddenValue;
 Alpha.Secret;
 Obj.Common := 1;
 Obj.FStrict := 1;
end;
procedure TChild.Work;
begin FField := Common; FStrict := 3; end;
{$I body.inc}
end.
"""


def position(text, marker, offset=0):
    before = text[:text.index(marker) + offset]
    return dict(line=before.count('\n'), character=utf16_len(before.rsplit('\n', 1)[-1]))


class GraphTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.env = child_environment(RAD)

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='lookup-scopes-'); self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name); self.root = self.base / 'source'; self.root.mkdir()
        self.db = self.base / 'symbols.db'; self.unit = self.root / 'Example.pas'
        self.unit.write_text(SOURCE, encoding='utf-8')
        self.main = self.root / 'Example.dpr'; self.main.write_text('program Example; begin end.', encoding='utf-8')
        for name, text in {
            'Alpha.pas': 'unit Alpha; interface const SharedName = 1; procedure Over(A: Integer); overload; procedure Over(A: string); overload; implementation const Secret = 1; end.',
            'Beta.pas': 'unit Beta; interface const SharedName = 2; implementation end.',
            'Unused.pas': 'unit Unused; interface const SharedName = 3; implementation end.',
            'Hidden.pas': 'unit Hidden; interface const HiddenValue = 1; implementation end.',
            'Second.pas': 'unit Second; interface implementation {$I body.inc} end.',
            'body.inc': 'procedure Included(P: Integer); begin P := 9; end;',
        }.items():
            (self.root / name).write_text(text, encoding='utf-8')
        self.settings = self.root / 'Example.delphilsp.json'
        self.settings.write_text(json.dumps({'settings': {'project': self.main.as_uri(),
            'dllname': 'dcc32290.dll', 'dccOptions': '-I"' + str(self.root) + '"',
            'browsingPaths': [self.root.as_uri()]}}), encoding='utf-8')
        self.index()
        self.indexes = Indexes(self.db)

    def index(self):
        _, config = native_configuration(RAD, None, self.settings, self.root, self.env)
        context = IndexContext.resolve(RAD, config, self.root, self.env, self.settings)
        self.context = context.with_dependencies(list(self.root.glob('*.pas')))
        manifest = self.base / 'context.json'; manifest.write_text(self.context.serialized, encoding='utf-8')
        result = subprocess.run([str(REPO / 'delphi-indexer.exe'), str(self.root), '--no-config',
            '--database', str(self.db), '--index-context', str(manifest)], capture_output=True, timeout=45)
        self.assertEqual(result.returncode, 0, (result.stdout + result.stderr).decode(errors='replace'))

    def search(self, name, marker, text=SOURCE, path=None):
        return self.indexes.scoped_search(name, path or self.unit, position(text, marker), text, source_text)

    def test_lexical_shadowing_and_block_lifetime(self):
        inner = self.search('Value', "Value := 'inner'")
        self.assertEqual(len(inner), 1)
        self.assertEqual(inner[0]['type'], 'parameter')
        self.assertEqual(json.loads(inner[0]['selection_span'])['start']['line'], 13)
        outer = self.search('Value', 'Value := 2')
        self.assertEqual(len(outer), 1)
        self.assertEqual(json.loads(outer[0]['selection_span'])['start']['line'], 12)
        self.assertEqual(self.search('BlockOnly', 'BlockOnly := 1'), [])
        self.assertEqual(len(self.search('BlockOnly', 'BlockOnly := Value')), 1)
        candidate = outer[0]['scope_candidate']
        self.assertTrue(candidate['approximate'])
        self.assertEqual(candidate['configurationFingerprint'], self.context.fingerprint)

    def test_imports_sections_ambiguities_and_overloads(self):
        rows = self.search('SharedName', 'SharedName;')
        self.assertEqual({r['scope_candidate']['unitName'] for r in rows}, {'Alpha', 'Beta'})
        self.assertEqual(self.search('Secret', 'Secret;'), [])
        self.assertEqual(len(self.search('HiddenValue', 'HiddenValue;')), 1)
        self.assertEqual(self.search('HiddenValue', 'Exported = SharedName'), [])
        rows = self.search('Over', 'SharedName;')
        self.assertEqual(len(rows), 2)
        self.assertEqual(len({r['scope_candidate']['declarationId'] for r in rows}), 2)

    def test_type_alias_ancestor_and_visibility(self):
        self.assertEqual(len(self.search('Common', 'Common;')), 1)
        self.assertEqual(len(self.search('FField', 'FField := Common')), 1)
        self.assertEqual(len(self.search('Common', 'Common := 1')), 1)
        self.assertEqual(self.search('FStrict', 'FStrict := 1'), [])
        self.assertEqual(len(self.search('FStrict', 'FStrict := 3')), 1)

    def test_include_occurrences_preserve_owner_ambiguity(self):
        path = self.root / 'body.inc'; text = source_text(path)
        rows = self.search('P', 'P := 9', text, path)
        self.assertEqual(len(rows), 2)
        self.assertEqual({Path(r['owner_file_path']).name for r in rows}, {'Example.pas', 'Second.pas'})
        self.assertEqual({symbol(r)['location']['uri'] for r in rows}, {path.as_uri()})

    def test_repeated_include_case_variants_keep_occurrences(self):
        updated = SOURCE.replace('{$I body.inc}', '{$I body.inc}{$I BODY.inc}')
        self.unit.write_text(updated, encoding='utf-8'); self.index()
        path = self.root / 'body.inc'; text = source_text(path)
        rows = self.search('P', 'P := 9', text, path)
        self.assertEqual(len(rows), 3)
        self.assertEqual(sum(r['owner_file_path'] == str(self.unit) for r in rows), 2)
        with closing(sqlite3.connect(self.db)) as conn:
            self.assertEqual(conn.execute('SELECT count(*) FROM scope_graph_files WHERE owner_file_path=? AND file_path=?',
                [str(self.unit), str(path)]).fetchone()[0], 1)

    def test_stale_malformed_and_wrong_configuration_fall_back(self):
        with closing(sqlite3.connect(self.db)) as conn:
            value = conn.execute("SELECT scope_graph FROM symbols WHERE name='Example' AND type='unit'").fetchone()[0]
            graph = json.loads(value)
            graph['configurationKey'] = 'another-context'
            conn.execute("UPDATE symbols SET scope_graph=? WHERE name='Example' AND type='unit'", [json.dumps(graph)])
            conn.commit()
        self.assertIsNone(self.search('Value', 'Value := 2'))
        with closing(sqlite3.connect(self.db)) as conn:
            conn.execute("UPDATE symbols SET scope_graph=? WHERE name='Example' AND type='unit'", [value]); conn.commit()
        self.unit.write_text(SOURCE.replace('begin\n {', 'begin\n var NewValue: Integer;\n {'), encoding='utf-8')
        self.assertIsNone(self.search('Value', 'Value := 2'))
        self.unit.write_text(SOURCE, encoding='utf-8')
        with closing(sqlite3.connect(self.db)) as conn:
            conn.execute("UPDATE symbols SET scope_graph='[]'"); conn.commit()
        self.assertIsNone(self.search('Value', 'Value := 2'))

    def test_upgrade_v4_rebuilds_unchanged_sources(self):
        with closing(sqlite3.connect(self.db)) as conn:
            conn.execute('DROP TRIGGER scope_graph_owner_delete')
            conn.execute('DROP TABLE scope_graph_files')
            conn.execute('ALTER TABLE symbols DROP COLUMN scope_graph')
            conn.execute("UPDATE metadata SET value='4' WHERE key='index_format'"); conn.commit()
        self.assertIsNone(self.search('Value', 'Value := 2'))
        self.index()
        rows = self.search('Value', 'Value := 2')
        self.assertEqual(json.loads(rows[0]['selection_span'])['start']['line'], 12)
        with closing(sqlite3.connect(self.db)) as conn:
            self.assertEqual(conn.execute("SELECT value FROM metadata WHERE key='index_format'").fetchone()[0], '12')
            self.assertGreater(conn.execute('SELECT count(*) FROM scope_graph_files').fetchone()[0], 0)

    def test_wire_navigation_and_incremental_graph_refresh(self):
        client = contract.Client([REPO / 'delphi-lsp-server.exe', '--hybrid', '--index-only', '--no-index-project', '--database', self.db])
        self.addCleanup(client.close)
        client.result('initialize', {'rootUri': self.root.as_uri(), 'capabilities': {}})
        client.notify('initialized', {})
        params = dict(textDocument={'uri': self.unit.as_uri()}, position=position(SOURCE, 'Value := 2'))
        reply = client.result('delphi/navigation', dict(method='textDocument/definition', params=params))
        self.assertEqual(reply['backend'], 'index'); self.assertTrue(reply['approximate'])
        self.assertEqual(reply['result'][0]['range']['start']['line'], 12)
        self.assertEqual(reply['result'][0]['scopeCandidate']['configurationFingerprint'], self.context.fingerprint)
        updated = SOURCE.replace('var Value: Integer;\n procedure Inner', 'var Local: Integer;\n procedure Inner')
        self.unit.write_text(updated, encoding='utf-8'); self.index()
        rows = self.search('Value', 'Value := 2', updated)
        self.assertEqual(json.loads(rows[0]['selection_span'])['start']['line'], 6)
        self.unit.unlink(); self.index()
        with closing(sqlite3.connect(self.db)) as conn:
            self.assertEqual(conn.execute('SELECT count(*) FROM scope_graph_files WHERE owner_file_path=?', [str(self.unit)]).fetchone()[0], 0)


if __name__ == '__main__':
    unittest.main()
