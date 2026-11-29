"""Check overlapping roots, DevExpress version preference and backup filtering."""
import contextlib
import importlib.util
import io
import json
import sqlite3
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location(
    'local_index', Path(__file__).resolve().parents[1] / 'Tools' / 'index-local-sources.py')
index = importlib.util.module_from_spec(spec)
spec.loader.exec_module(index)


class InventoryTest(unittest.TestCase):
    def test_multiple_extensions_filter_hidden_backups_generated_and_exact_copies(self):
        import ctypes
        from ctypes import wintypes
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp); source = base / 'source'; source.mkdir()
            extensions = ('.pas', '.inc', '.dpr', '.dpk', '.lpr', '.pp')
            for number, suffix in enumerate(extensions):
                (source / f'Input{suffix}').write_text(f'Unique source text {number}')
            (source / 'Identical.inc').write_text('Unique source text 0')
            for name in ('.Hidden.pas', 'Input.backup.pp', 'Generated_TLB.pas'):
                (source / name).write_text('Excluded text ' + name)
            (source / '.hidden').mkdir(); (source / '.hidden' / 'Nested.pas').write_text('Hidden nested')
            hidden = source / 'AttributeHidden.inc'; hidden.write_text('Hidden by Windows attribute')
            api = ctypes.WinDLL('kernel32', use_last_error=True)
            api.SetFileAttributesW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD]
            self.assertTrue(api.SetFileAttributesW(str(hidden), 2))
            try:
                with patch.object(index, 'INSTALL', base / 'install'), patch.object(index, 'STATE', base / 'state'), \
                     patch.object(index, 'ROOTS', [(str(source), 'user')]), contextlib.redirect_stdout(io.StringIO()):
                    roots, _ = index.prepare(extensions)
            finally:
                api.SetFileAttributesW(str(hidden), 128)
            selected = roots[0]['files']
            self.assertEqual(len(selected), 6)
            self.assertEqual(len({index.sha(path) for path in selected}), 6)
            self.assertTrue(all(Path(path).name.startswith(('Input', 'Identical')) for path in selected))

    def test_report_publication_retries_transient_windows_readers(self):
        with tempfile.TemporaryDirectory() as temp:
            target = Path(temp) / 'progress.json'; target.write_text('{"old":true}')
            replace = Path.replace
            attempts = []
            conflict = PermissionError('Temporary reader'); conflict.winerror = 32
            def intermittent(path, destination):
                attempts.append(path)
                if len(attempts) < 3: raise conflict
                return replace(path, destination)
            with patch.object(Path, 'replace', intermittent), patch.object(index.time, 'sleep'):
                index.write_json(target, {'status': 'completed'})
            self.assertEqual(json.loads(target.read_text()), {'status': 'completed'})
            with patch.object(Path, 'replace', side_effect=conflict), patch.object(index.time, 'sleep'):
                with self.assertRaises(PermissionError): index.write_json(target, {'status': 'unpublished'})
            self.assertEqual(json.loads(target.read_text()), {'status': 'completed'})

    def test_nested_and_duplicate_roots_are_collapsed_independent_of_order(self):
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp); source = base / 'source'; child = source / 'editor'; child.mkdir(parents=True)
            unit = child / 'Example.pas'; unit.write_text('unit Example; interface implementation end.')
            with patch.object(index, 'INSTALL', base / 'install'), patch.object(index, 'STATE', base / 'state'), \
                 patch.object(index, 'ROOTS', [(str(child), 'user'), (str(source), 'user'), (str(source), 'user')]), \
                 contextlib.redirect_stdout(io.StringIO()):
                roots, manifest = index.prepare()
            self.assertEqual(len(roots), 1)
            self.assertEqual(roots[0]['path'], str(source))
            self.assertEqual(manifest.read_text(encoding='utf-8').splitlines(), [str(unit)])

    def test_library_preference_under_a_broad_parent_root(self):
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp); libraries = base / 'libraries'
            older = libraries / 'devexpress' / 'dxvcl23' / 'source' / 'Grid.pas'
            newer = libraries / 'devexpress' / 'dxvcl25' / 'source' / 'Grid.pas'
            for number, path in enumerate((older, newer)):
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(f'unit Grid; interface const Version = {number}; implementation end.')
            with patch.object(index, 'INSTALL', base / 'install'), patch.object(index, 'STATE', base / 'state'), \
                 patch.object(index, 'ROOTS', [(str(libraries), 'third_party')]), \
                 contextlib.redirect_stdout(io.StringIO()):
                _, manifest = index.prepare()
            self.assertEqual(manifest.read_text(encoding='utf-8').splitlines(), [str(older)])

    def test_private_configuration_validation_and_preference_order(self):
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            config = base / 'sources.json'
            dx23 = base / 'devexpress' / 'dxvcl23' / 'source'
            dx25 = base / 'devexpress' / 'dxvcl25' / 'source'
            data = {'schemaVersion': 1, 'roots': [
                {'path': str(dx25), 'category': 'third_party'},
                {'path': str(dx23), 'category': 'third_party'}]}
            config.write_text(json.dumps(data), encoding='utf-8-sig')
            self.assertEqual(index.load_roots(config), [(str(dx23), 'third_party'), (str(dx25), 'third_party')])
            for invalid in ({}, {'schemaVersion': 2, 'roots': []},
                            {'schemaVersion': 1, 'roots': []},
                            {'schemaVersion': 1, 'roots': [{'path': 'relative', 'category': 'user'}]},
                            {'schemaVersion': 1, 'roots': [{'path': str(base), 'category': 'unknown'}]}):
                config.write_text(json.dumps(invalid), encoding='utf-8')
                with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                    index.load_roots(config)

    def test_publishing_keeps_the_previous_database_as_a_backup(self):
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp); state = base / 'local-index'; state.mkdir()
            live = base / 'delphi_symbols.db'; working = state / 'working.db'
            with contextlib.closing(sqlite3.connect(live)) as conn:
                conn.execute('CREATE TABLE original_marker(value TEXT)')
                conn.execute("INSERT INTO original_marker VALUES ('previous snapshot')"); conn.commit()
            with contextlib.closing(sqlite3.connect(working)) as conn:
                conn.executescript('''CREATE TABLE symbols(id INTEGER PRIMARY KEY, type TEXT, file_path TEXT);
                    CREATE VIRTUAL TABLE symbols_fts USING fts5(name);
                    INSERT INTO symbols VALUES(1,'unit','Example.pas');''')
            progress = {}
            with patch.object(index, 'INSTALL', base), patch.object(index, 'STATE', state), \
                 patch.object(index, 'prune_excluded_paths'), patch.object(index, 'add_file_fallbacks', return_value=[]):
                index.publish_working([], progress)
            self.assertEqual(progress['status'], 'completed')
            with contextlib.closing(sqlite3.connect(progress['backup'])) as conn:
                self.assertEqual(conn.execute('SELECT value FROM original_marker').fetchone(), ('previous snapshot',))
            with contextlib.closing(sqlite3.connect(live)) as conn:
                self.assertEqual(conn.execute('SELECT type FROM symbols').fetchone(), ('unit',))
            self.assertFalse(working.exists())

    def test_failed_validation_preserves_the_live_database(self):
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp); state = base / 'local-index'; state.mkdir()
            live = base / 'delphi_symbols.db'; live.write_bytes(b'unchanged live snapshot')
            with contextlib.closing(sqlite3.connect(state / 'working.db')) as conn:
                conn.executescript('''CREATE TABLE symbols(id INTEGER PRIMARY KEY, type TEXT, file_path TEXT);
                    CREATE VIRTUAL TABLE symbols_fts USING fts5(name);''')
            roots = [{'path': str(base / 'source'), 'files': [str(base / 'source' / 'Missing.pas')]}]
            with patch.object(index, 'INSTALL', base), patch.object(index, 'STATE', state), \
                 patch.object(index, 'prune_excluded_paths'), patch.object(index, 'add_file_fallbacks', return_value=[]):
                with self.assertRaisesRegex(RuntimeError, 'missing from the index'):
                    index.publish_working(roots, {})
            self.assertEqual(live.read_bytes(), b'unchanged live snapshot')
            self.assertFalse(list(state.glob('before-local-*.db')))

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

    def test_pruning_removes_excluded_owners_and_preserves_physical_includes(self):
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp); root = base / 'source'; db = base / 'symbols.db'
            keep = str(root / 'Keep.pas'); removed = str(root / 'Removed.pas')
            include = str(root / 'Shared.pas')
            with contextlib.closing(sqlite3.connect(db)) as conn:
                conn.executescript('''CREATE TABLE symbols(id INTEGER PRIMARY KEY,file_path TEXT,owner_file_path TEXT);
                    CREATE TABLE scope_graph_files(owner_file_path TEXT,file_path TEXT);''')
                conn.executemany('INSERT INTO symbols(file_path,owner_file_path) VALUES(?,?)',
                                 [(keep, keep), (include, keep), (include, removed), (removed, removed)])
                conn.execute('INSERT INTO scope_graph_files VALUES(?,?)', [removed, include]); conn.commit()
            self.assertEqual(index.prune_excluded_paths(db, [{'path': str(root), 'files': [keep]}]), [removed])
            with contextlib.closing(sqlite3.connect(db)) as conn:
                self.assertEqual(conn.execute('SELECT file_path FROM symbols ORDER BY id').fetchall(), [(keep,), (include,)])
                self.assertEqual(conn.execute('SELECT COUNT(*) FROM scope_graph_files').fetchone()[0], 0)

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
