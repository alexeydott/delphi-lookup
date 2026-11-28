"""Check overlapping roots, DevExpress version preference and backup filtering."""
import contextlib
import importlib.util
import io
import json
import sqlite3
from pathlib import Path
import tempfile
import unittest

spec = importlib.util.spec_from_file_location(
    'local_index', Path(__file__).resolve().parents[1] / 'Tools' / 'index-local-sources.py')
index = importlib.util.module_from_spec(spec)
spec.loader.exec_module(index)


class InventoryTest(unittest.TestCase):
    def test_file_fallback_is_searchable_and_idempotent(self):
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            source = base / 'Unparsed.pas'
            source.write_text('unit Unparsed; interface UniqueFallbackToken implementation end.', encoding='utf-8')
            db = base / 'test.db'
            c = sqlite3.connect(db)
            c.executescript('''
                CREATE TABLE symbols (id INTEGER PRIMARY KEY, name TEXT, full_name TEXT,
                    type TEXT, file_path TEXT, content TEXT, comments TEXT, content_type TEXT,
                    source_category TEXT, framework TEXT, start_line INTEGER, end_line INTEGER,
                    is_declaration INTEGER, content_hash TEXT);
                CREATE VIRTUAL TABLE symbols_fts USING fts5(name,full_name,content,comments,
                    content='symbols',content_rowid='id');
                CREATE TABLE indexed_folders(folder_path TEXT,chunks_count INTEGER);
                CREATE TABLE query_cache(cache_valid INTEGER);
                CREATE TABLE query_log(cache_valid INTEGER);
            ''')
            c.close()
            roots = [{'path': str(base), 'files': [str(source)], 'category': 'user'}]
            self.assertEqual(index.add_file_fallbacks(db, roots), [str(source)])
            self.assertEqual(index.add_file_fallbacks(db, roots), [str(source)])
            c = sqlite3.connect(db)
            self.assertEqual(c.execute('SELECT COUNT(*) FROM symbols').fetchone()[0], 1)
            self.assertEqual(c.execute("SELECT type,is_declaration FROM symbols").fetchone(), ('file', 0))
            self.assertEqual(c.execute("SELECT COUNT(*) FROM symbols_fts WHERE symbols_fts MATCH 'UniqueFallbackToken'").fetchone()[0], 1)
            c.execute("INSERT INTO symbols_fts(symbols_fts,rank) VALUES ('integrity-check',1)")
            c.close()

    def test_prune_only_stale_curated_sources(self):
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            db = base / 'test.db'
            root = base / 'project'
            paths = [root / 'Keep.pas', root / 'Moved.pas', root / 'Include.inc', base / 'stdlib' / 'System.pas']
            c = sqlite3.connect(db)
            c.execute('CREATE TABLE symbols (id INTEGER PRIMARY KEY, file_path TEXT)')
            c.execute('CREATE TABLE indexed_files (file_path TEXT)')
            for path in paths:
                c.execute('INSERT INTO symbols(file_path) VALUES (?)', (str(path),))
                c.execute('INSERT INTO indexed_files VALUES (?)', (str(path),))
            c.commit()
            c.close()
            roots = [{'path': str(root), 'files': [str(paths[0])]}]
            self.assertEqual(index.prune_excluded_paths(db, roots), [str(paths[1])])
            c = sqlite3.connect(db)
            try:
                self.assertEqual(c.execute('SELECT COUNT(*) FROM symbols').fetchone()[0], 3)
                self.assertEqual(c.execute('SELECT COUNT(*) FROM indexed_files').fetchone()[0], 3)
            finally:
                c.close()

    def test_curated_sources(self):
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            dx23 = base / 'devexpress' / 'dxvcl23' / 'source'
            dx25 = base / 'devexpress' / 'dxvcl25' / 'source'
            project = base / 'project'
            sources = {
                dx23 / 'Grid.pas': 'unit Grid; interface type TGrid23 = class end; implementation end.',
                dx25 / 'Moved' / 'Grid.pas': 'unit Grid; interface type TGrid25 = class end; implementation end.',
                dx25 / 'Unique.pas': 'unit Unique; interface implementation end.',
                project / 'editor' / 'Editor.pas': 'unit Editor; interface implementation end.',
                project / 'Clone.pas': 'unit Editor; interface implementation end.',
                project / '__history' / 'History.pas': 'unit History; interface implementation end.',
                project / 'Previous.old.pas': 'unit Previous; interface implementation end.',
                # Different bytes outside DevExpress must remain even for the same unit name.
                project / 'Variant' / 'Editor.pas': 'unit Editor; interface type TVariant = class end; implementation end.',
            }
            for path, text in sources.items():
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(text, encoding='utf-8')
            index.INSTALL = base / 'installation'
            index.STATE = base / 'state'
            index.ROOTS = [(str(dx23), 'third_party'), (str(dx25), 'third_party'),
                (str(project), 'user'), (str(project / 'editor'), 'user')]
            with contextlib.redirect_stdout(io.StringIO()):
                roots, manifest = index.prepare()
            summary = json.loads((index.STATE / 'inventory.json').read_text(encoding='utf-8'))
            excluded = json.loads((index.STATE / 'excluded.json').read_text(encoding='utf-8'))
            self.assertEqual(len(roots), 3)
            self.assertEqual(summary['selected_pas'], 4)
            self.assertEqual(summary['excluded'], {
                'nested_root': 1, 'devexpress23_unit_preferred': 1,
                'backup_build_or_link_directory': 1, 'backup_filename': 1, 'identical_sha256': 1})
            self.assertIn(str(dx23 / 'Grid.pas'), manifest.read_text(encoding='utf-8').splitlines())
            preferred = next(item for item in excluded if item['reason'] == 'devexpress23_unit_preferred')
            self.assertEqual(preferred['canonical'], str(dx23 / 'Grid.pas'))


if __name__ == '__main__':
    unittest.main()
