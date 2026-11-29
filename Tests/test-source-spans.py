"""Anonymous physical-range, schema migration and compiled/hybrid LSP checks."""
from contextlib import closing
import importlib.util
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
import tempfile
import unittest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / 'LSP'))
from index_context import IndexContext
from indexed import source_text, utf16_len
from toolchain import child_environment, native_configuration

spec = importlib.util.spec_from_file_location('span_contract', Path(__file__).with_name('test-lsp-contract.py'))
contract = importlib.util.module_from_spec(spec)
spec.loader.exec_module(contract)

RAD = Path(os.environ.get('DELPHI_LOOKUP_TEST_IDE', r'D:\Embarcadero RAD Studio\23.0'))


def slice_span(item):
    text = source_text(item['fileName']).encode('utf-16-le')
    return text[item['startOffset'] * 2:item['endOffset'] * 2].decode('utf-16-le')


class SourceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.env = child_environment(RAD)

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='lookup-spans-')
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.root = self.base / 'source'; self.root.mkdir()
        self.includes = self.base / 'includes'; self.includes.mkdir()
        self.db = self.base / 'symbols.db'
        self.main = self.root / 'Example.dpr'
        self.main.write_text('program Example; begin end.', encoding='utf-8')
        self.unit = self.root / 'Example.pas'
        self.original = ('unit Example;\r\n{$DEFINE ENABLE_EXTRA}\r\ninterface\r'
                         "{😀} const Answer = '😀';\n"
                         'type TAcross = {$I body.inc};\r\n'
                         '{$IFDEF ENABLE_EXTRA}{$I declarations.inc}{$ENDIF}\n'
                         'implementation\r\nend.')
        self.unit.write_bytes(self.original.encode('utf-8'))
        (self.includes / 'body.inc').write_bytes(b'class\r\n{$I fields.inc}\nend')
        (self.includes / 'fields.inc').write_bytes(b'FCount: Integer;')
        (self.includes / 'declarations.inc').write_bytes(b'const FromInclude = 7;')
        self.second = self.root / 'Second.pas'
        self.second.write_text('unit Second; interface {$I declarations.inc} implementation end.', encoding='utf-8')
        self.settings = self.root / 'Example.delphilsp.json'
        self.settings.write_text(json.dumps({'settings': {'project': self.main.as_uri(),
            'dllname': 'dcc32290.dll', 'dccOptions': '-I"' + str(self.includes) + '"',
            'browsingPaths': [self.includes.as_uri()]}}), encoding='utf-8')
        self.index()

    def index(self):
        _, config = native_configuration(RAD, None, self.settings, self.root, self.env)
        context = IndexContext.resolve(RAD, config, self.root, self.env, self.settings)
        context = context.with_dependencies(list(self.root.glob('*.pas')))
        manifest = self.base / 'context.json'; manifest.write_text(context.serialized, encoding='utf-8')
        result = subprocess.run([str(REPO / 'delphi-indexer.exe'), str(self.root), '--no-config',
            '--database', str(self.db), '--index-context', str(manifest)], capture_output=True, timeout=45)
        self.assertEqual(result.returncode, 0, (result.stdout + result.stderr).decode(errors='replace'))

    def rows(self, name):
        with closing(sqlite3.connect(self.db)) as conn:
            conn.row_factory = sqlite3.Row
            return [dict(row) for row in conn.execute('SELECT * FROM symbols WHERE name=?', [name])]

    def client(self, hybrid=False, database=None):
        command = [REPO / 'delphi-lsp-server.exe', '--database', database or self.db]
        if hybrid:
            command += ['--hybrid', '--index-only', '--no-index-project']
        client = contract.Client(command); self.addCleanup(client.close)
        client.result('initialize', {'rootUri': self.root.as_uri(), 'capabilities': {
            'textDocument': {'documentSymbol': {'hierarchicalDocumentSymbolSupport': True}}}})
        client.notify('initialized', {})
        return client

    def test_utf16_offsets_exact_snippets_and_include_segments(self):
        answer = self.rows('Answer')[0]
        self.assertEqual(answer['content'], "Answer = '😀';")
        full = json.loads(answer['source_spans']); selection = json.loads(answer['selection_span'])
        self.assertEqual(slice_span(full['segments'][0]), answer['content'])
        self.assertEqual(selection['start'], {'line': 3, 'character': 11})
        self.assertEqual(slice_span(selection), 'Answer')
        across = json.loads(self.rows('TAcross')[0]['source_spans'])['segments']
        self.assertEqual([Path(item['fileName']).name for item in across],
                         ['Example.pas', 'body.inc', 'fields.inc', 'body.inc', 'Example.pas'])
        self.assertEqual(slice_span(across[2]), 'FCount: Integer;')
        included = next(row for row in self.rows('FromInclude') if row['owner_file_path'] == str(self.unit))
        self.assertEqual(included['file_path'], str(self.includes / 'declarations.inc'))
        self.assertEqual(slice_span(json.loads(included['selection_span'])), 'FromInclude')

    def test_shared_include_ownership_survives_incremental_changes(self):
        self.assertEqual(len(self.rows('FromInclude')), 2)
        self.unit.write_bytes(self.original.replace('{$DEFINE ENABLE_EXTRA}', '{$UNDEF ENABLE_EXTRA}').encode('utf-8'))
        self.index()
        rows = self.rows('FromInclude')
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['owner_file_path'], str(self.second))
        self.second.unlink(); self.index()
        self.assertEqual(self.rows('FromInclude'), [])

    def test_compiled_and_hybrid_utf16_navigation(self):
        for hybrid in (False, True):
            with self.subTest(hybrid=hybrid):
                client = self.client(hybrid)
                result = client.result('textDocument/definition', {'textDocument': {'uri': self.unit.as_uri()},
                    'position': {'line': 3, 'character': 13}})
                location = result[0] if isinstance(result, list) else result
                self.assertEqual(location['range']['start'], {'line': 3, 'character': 11})
                self.assertEqual(location['range']['end'], {'line': 3, 'character': 17})
                symbols = client.result('textDocument/documentSymbol', {'textDocument': {'uri': self.unit.as_uri()}})
                item = next(item for item in symbols if item['name'] == 'Answer')
                self.assertEqual(item['selectionRange'], location['range'])
                self.assertGreater(item['range']['end']['character'], item['selectionRange']['end']['character'])
                # A multi-file declaration is not represented as a fictitious single-file full range.
                item = next(item for item in symbols if item['name'] == 'TAcross')
                self.assertEqual(item['range'], item['selectionRange'])

    def test_upgrade_pre_span_project_schema(self):
        with closing(sqlite3.connect(self.db)) as conn:
            schema = conn.execute("SELECT sql FROM sqlite_master WHERE name='symbols'").fetchone()[0]
            columns = [row[1] for row in conn.execute('PRAGMA table_info(symbols)')
                       if row[1] not in ('source_spans', 'selection_span', 'owner_file_path')]
            schema = re.sub(r'CREATE TABLE (?:"symbols"|symbols)', 'CREATE TABLE legacy_symbols', schema, count=1)
            schema = re.sub(r'\s*(?:source_spans TEXT|selection_span TEXT|owner_file_path TEXT NOT NULL DEFAULT \'\'),', '', schema)
            schema = schema.replace('UNIQUE(name, file_path, type, start_line, owner_file_path)',
                                    'UNIQUE(name, file_path, type, start_line)')
            conn.execute(schema)
            # A legacy index collapses declarations at one physical location.
            names = ','.join(columns)
            conn.execute('INSERT OR REPLACE INTO legacy_symbols (' + names + ') SELECT ' + names + ' FROM symbols')
            conn.execute('DROP TABLE symbols'); conn.execute('ALTER TABLE legacy_symbols RENAME TO symbols')
            conn.execute("UPDATE metadata SET value='3' WHERE key='index_format'"); conn.commit()
        self.index()
        self.assertEqual(len(self.rows('FromInclude')), 2)
        self.assertEqual(slice_span(json.loads(self.rows('Answer')[0]['selection_span'])), 'Answer')

    def test_old_or_malformed_range_metadata_remains_readable(self):
        with closing(sqlite3.connect(self.db)) as conn:
            conn.execute("UPDATE symbols SET source_spans='[]', selection_span='invalid' WHERE name='Answer'")
            conn.commit()
        for hybrid in (False, True):
            client = self.client(hybrid)
            symbols = client.result('workspace/symbol', {'query': 'Answer'})
            self.assertEqual(symbols[0]['location']['range']['start']['character'], 0)

    def test_legacy_unique_migration_preserves_unmodified_source_metadata(self):
        # Keep these rows outside the refreshed root: a reparse must not hide a
        # positional INSERT that exchanges ranges, ownership and scope payloads.
        with closing(sqlite3.connect(self.db)) as conn:
            schema = conn.execute("SELECT sql FROM sqlite_master WHERE name='symbols'").fetchone()[0]
            schema = re.sub(r'CREATE TABLE (?:"symbols"|symbols)', 'CREATE TABLE legacy_symbols', schema, count=1)
            schema = schema.replace('UNIQUE(name, file_path, type, start_line, owner_file_path)',
                                    'UNIQUE(name, file_path, type, start_line)')
            conn.execute(schema)
            columns = ','.join(row[1] for row in conn.execute('PRAGMA table_info(symbols)'))
            conn.execute(f'INSERT OR REPLACE INTO legacy_symbols ({columns}) SELECT {columns} FROM symbols')
            conn.execute('DROP TABLE symbols'); conn.execute('ALTER TABLE legacy_symbols RENAME TO symbols')
            expected = []
            for number, graph in enumerate((None, '{"schemaVersion":1}')):
                path = str(self.base / f'Library{number}.pas')
                values = (f'Library{number}', path, f'{{"range":{number}}}',
                          f'{{"selection":{number}}}', path, graph)
                cursor = conn.execute('''INSERT INTO symbols
                    (name,type,file_path,content,source_spans,selection_span,owner_file_path,scope_graph)
                    VALUES (?,'unit',?,'unit Library;',?,?,?,?)''', values)
                expected.append((cursor.lastrowid, *values))
            conn.execute("UPDATE metadata SET value='3' WHERE key='index_format'"); conn.commit()
        self.index()
        with closing(sqlite3.connect(self.db)) as conn:
            actual = conn.execute('''SELECT id,name,file_path,source_spans,selection_span,
                owner_file_path,scope_graph FROM symbols WHERE name LIKE 'Library%' ORDER BY id''').fetchall()
            self.assertEqual(actual, expected)
            self.assertEqual(conn.execute('PRAGMA quick_check').fetchone()[0], 'ok')


if __name__ == '__main__':
    unittest.main()
