"""Portable graph-cache validation, freshness and lexical candidate checks."""
from contextlib import closing
import copy
import hashlib
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'LSP'))
from indexed import Indexes, source_text, utf16_len
from scope_graph import decode_graph


class ScopeModelTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name); self.path = self.root / 'Example.pas'
        self.text = ('unit Example; interface var Value: Integer; implementation '
                     'procedure Work; var Value: Integer; begin {😀} Value := 1; end; end.')
        self.path.write_bytes(self.text.encode('utf-8'))
        self.db = self.root / 'symbols.db'
        self.graph = dict(schemaVersion=1, complete=True, unitName='Example', owner=str(self.path),
                          configurationKey='context', sourceHashes={str(self.path): hashlib.sha256(self.text.encode()).hexdigest()},
                          scopes=[], declarations=[], imports=[])
        def scope(i, parent, kind, start, section='implementation'):
            return dict(id=i, parentId=parent, kind=kind, section=section, ownerTypeName='',
                        spans=[self.span(start, len(self.text))])
        self.graph['scopes'] = [scope(0, -1, 'unit', 0, 'unit'),
                                scope(1, 0, 'section', self.text.index('implementation')),
                                scope(2, 1, 'routine', self.text.index('procedure')),
                                scope(3, 2, 'block', self.text.index('begin'))]
        self.graph['declarations'] = [self.decl(0, 0, self.text.index('Value'), 'interface'),
                                      self.decl(1, 2, self.text.index('Value', self.text.index('procedure')))]
        with closing(sqlite3.connect(self.db)) as conn:
            conn.executescript("""CREATE TABLE metadata(key TEXT PRIMARY KEY,value TEXT);
                INSERT INTO metadata VALUES('index_context_fingerprint','context');
                CREATE TABLE symbols(id INTEGER PRIMARY KEY,type TEXT,name TEXT,owner_file_path TEXT,scope_graph TEXT);
                CREATE TABLE scope_graph_files(owner_file_path TEXT,file_path TEXT);""")
            conn.execute("INSERT INTO scope_graph_files VALUES(?,?)", [str(self.path), str(self.path)])
            conn.execute("INSERT INTO symbols VALUES(1,'unit','Example',?,?)", [str(self.path), json.dumps(self.graph)])
            conn.commit()
        self.indexes = Indexes(self.db)

    def span(self, start, end):
        a, b = utf16_len(self.text[:start]), utf16_len(self.text[:end])
        return dict(fileName=str(self.path), sourceId=1, startOffset=a, endOffset=b,
                    start=dict(line=0, character=a), end=dict(line=0, character=b), startSequence=a, endSequence=b)

    def decl(self, i, scope, start, section='implementation'):
        return dict(id=i, scopeId=scope, memberScopeId=-1, name='Value', qualifiedName='Example.Value',
                    kind='variable', section=section, visibility='default', typeName='Integer',
                    ancestorNames=[], isImplementation=False, selection=self.span(start, start + 5),
                    spans=[self.span(start, start + len('Value: Integer;'))])

    def search(self, read_text=source_text):
        position = dict(line=0, character=utf16_len(self.text[:self.text.index('Value :=')]) + 2)
        return self.indexes.scoped_search('Value', self.path, position, self.text, read_text)

    def store(self, graph):
        with closing(sqlite3.connect(self.db)) as conn:
            conn.execute('UPDATE symbols SET scope_graph=?', [json.dumps(graph)]); conn.commit()

    def test_nearest_scope_and_utf16_selection(self):
        rows = self.search()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['scope_candidate']['declarationId'], 1)
        self.assertTrue(rows[0]['scope_candidate']['approximate'])
        self.assertEqual(rows[0]['content'], 'Value: Integer;')
        self.assertEqual(len(self.indexes.scope_cache), 1)

    def test_unsaved_snapshots_and_changed_includes_disable_graph(self):
        self.assertIsNotNone(self.search())
        self.assertIsNone(self.search(lambda p: source_text(p).replace('procedure Work', 'procedure Changed')))
        inc = self.root / 'defines.inc'; inc.write_text('{$DEFINE ONE}', encoding='utf-8')
        self.graph['sourceHashes'][str(inc)] = hashlib.sha256(inc.read_bytes()).hexdigest()
        self.store(self.graph); self.assertIsNotNone(self.search())
        inc.write_text('{$DEFINE TWO}', encoding='utf-8')
        self.assertIsNone(self.search())

    def test_old_partial_and_different_contexts_remain_optional(self):
        self.graph['complete'] = False; self.store(self.graph)
        self.assertIsNone(self.search())
        self.graph['complete'] = True; self.graph['configurationKey'] = 'other'; self.store(self.graph)
        self.assertIsNone(self.search())
        with closing(sqlite3.connect(self.db)) as conn:
            conn.execute('ALTER TABLE symbols DROP COLUMN scope_graph'); conn.commit()
        self.assertIsNone(self.search())

    def test_malformed_ranges_and_cycles_are_rejected(self):
        cases = [None, [], 5, {'schemaVersion': 1}]
        for key, value in [('parentId', 2), ('id', -1), ('spans', [dict(fileName='missing')])]:
            bad = copy.deepcopy(self.graph); bad['scopes'][2][key] = value; cases.append(bad)
        bad = copy.deepcopy(self.graph); del bad['declarations'][1]['selection']['endOffset']; cases.append(bad)
        bad = copy.deepcopy(self.graph); bad['declarations'][0]['scopeId'] = 100; cases.append(bad)
        for case in cases:
            with self.subTest(case=case):
                self.assertIsNone(decode_graph(json.dumps(case)))
                self.store(case)
                self.assertIsNone(self.search())

    def test_published_metadata_is_reloaded_after_update(self):
        self.assertEqual(self.search()[0]['scope_candidate']['declarationId'], 1)
        self.graph['declarations'].pop(); self.store(self.graph)
        rows = self.search()
        self.assertEqual(rows[0]['scope_candidate']['declarationId'], 0)
        with closing(sqlite3.connect(self.db)) as conn:
            conn.execute('DELETE FROM symbols'); conn.commit()
        self.assertIsNone(self.search())


if __name__ == '__main__':
    unittest.main()
