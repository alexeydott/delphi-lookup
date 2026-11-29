"""Anonymous installed update entry point and manifest traversal checks."""
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest

REPO = Path(__file__).resolve().parents[1]


class UpdateTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='lookup-update-')
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.home = self.base / 'installation'; (self.home / 'Tools').mkdir(parents=True)
        (self.home / 'local-index').mkdir()
        self.root = self.base / 'source folder'; self.root.mkdir()
        self.unit = self.root / 'Example.pas'
        self.unit.write_text('unit Example; interface type TOriginal = class end; implementation end.')
        for name in ('delphi-indexer.exe', 'sqlite3.dll', 'vec0.dll'):
            source = REPO / name
            if not source.exists(): source = REPO / 'bin' / name
            shutil.copy2(source, self.home / name)
        shutil.copy2(REPO / 'Tools' / 'Update-Index.ps1', self.home)
        shutil.copy2(REPO / 'Tools' / 'index-local-sources.py', self.home / 'Tools')
        self.config = self.home / 'local-index' / 'sources.json'
        self.config.write_text(json.dumps({'schemaVersion': 1, 'roots': [
            {'path': str(self.root), 'category': 'user'}]}), encoding='utf-8')
        self.db = self.home / 'delphi_symbols.db'
        self.run_index()

    def run_index(self, env=None, *args):
        result = subprocess.run([str(self.home / 'delphi-indexer.exe'), str(self.root),
            '--no-config', '--database', str(self.db), *args], env=env, capture_output=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stdout.decode(errors='replace'))
        return result.stdout.decode('mbcs')

    def update(self, *args):
        result = subprocess.run(['powershell.exe', '-NoProfile', '-ExecutionPolicy', 'Bypass',
            '-File', str(self.home / 'Update-Index.ps1'), '-PythonPath', sys.executable, *args],
            capture_output=True, timeout=30)
        self.assertEqual(result.returncode, 0, (result.stdout + result.stderr).decode(errors='replace'))

    def test_update_backs_up_database_and_keeps_editable_configuration(self):
        previous_config = self.config.read_bytes()
        self.unit.write_text('unit Example; interface type TReplacement = class end; implementation end.')
        self.update()
        self.assertEqual(self.config.read_bytes(), previous_config)
        progress = json.loads((self.home / 'local-index' / 'progress.json').read_text(encoding='utf-8'))
        self.assertEqual(progress['status'], 'completed')
        for database, wanted, absent in ((self.db, 'TReplacement', 'TOriginal'),
                                         (Path(progress['backup']), 'TOriginal', 'TReplacement')):
            with closing(sqlite3.connect(database)) as conn:
                self.assertEqual(conn.execute('SELECT COUNT(*) FROM symbols WHERE name=?', [wanted]).fetchone()[0], 1)
                self.assertEqual(conn.execute('SELECT COUNT(*) FROM symbols WHERE name=?', [absent]).fetchone()[0], 0)
        digest = hashlib.sha256(self.db.read_bytes()).digest()
        alternate = self.base / 'alternate sources.json'; shutil.copy2(self.config, alternate)
        self.update('-InventoryOnly', '-Config', str(alternate))
        self.assertEqual(hashlib.sha256(self.db.read_bytes()).digest(), digest)

    def test_partial_and_deletion_updates_preserve_totals_and_owner_hashes(self):
        self.root = self.base / 'source_%!'; self.root.mkdir()
        self.unit = self.root / 'Example.pas'
        (self.root / 'Shared.inc').write_text('type TIncluded = class end;')
        original = 'unit Example; interface {$I Shared.inc} implementation end.'
        self.unit.write_text(original)
        unchanged = self.root / 'Unchanged.pas'
        unchanged.write_text('unit Unchanged; interface type TUnchanged = class end; implementation end.')
        self.run_index(None, '--force')
        primary = self.root
        self.root = self.base / 'sourceAX!'; self.root.mkdir()
        (self.root / 'Sibling.pas').write_text('unit Sibling; interface type TSibling = class end; implementation end.')
        self.run_index(None, '--force')
        self.root = primary
        with closing(sqlite3.connect(self.db)) as conn:
            # An upgrade can leave a partial newer hash table beside current checkpoints.
            conn.execute('INSERT INTO indexed_files(file_path,folder_path,file_hash,last_modified,indexed_at,chunks_count) '
                         'SELECT file_path,?,file_hash,0,0,chunk_count FROM file_hashes WHERE file_path=?',
                         [str(self.root), str(unchanged)])
            conn.execute('INSERT INTO file_hashes(file_path,file_hash,file_size,last_indexed,chunk_count) '
                         'SELECT upper(file_path),file_hash,file_size,last_indexed,chunk_count FROM file_hashes WHERE file_path=?',
                         [str(unchanged)])
            conn.commit()
        self.unit.write_text(original.replace('implementation', 'type TAdded = class end; implementation'))
        self.run_index()
        with closing(sqlite3.connect(self.db)) as conn:
            self.assertEqual(conn.execute('SELECT files_count,chunks_count FROM indexed_folders WHERE folder_path=?',
                [str(self.root)]).fetchone(), (2, 5))
            paths = {Path(r[0]) for r in conn.execute('SELECT file_path FROM indexed_files UNION SELECT file_path FROM file_hashes') if Path(r[0]).parent == self.root}
            self.assertEqual(paths, {self.unit, unchanged})
            conn.execute("INSERT INTO query_cache(query_hash,query_text,result_count,cache_valid) VALUES('fixture','removed declaration',1,1)")
            conn.execute("INSERT INTO query_log(query_hash,query_text,duration_ms,result_count,cache_valid) VALUES('fixture','removed declaration',0,1,1)")
            conn.execute("UPDATE metadata SET value='old-snapshot' WHERE key='last_update'")
            conn.commit()
        self.unit.unlink()
        self.run_index()
        with closing(sqlite3.connect(self.db)) as conn:
            self.assertEqual(conn.execute('SELECT files_count,chunks_count FROM indexed_folders WHERE folder_path=?',
                [str(self.root)]).fetchone(), (1, 2))
            self.assertEqual(conn.execute("SELECT cache_valid FROM query_cache WHERE query_hash='fixture'").fetchone()[0], 0)
            self.assertEqual(conn.execute("SELECT cache_valid FROM query_log WHERE query_hash='fixture'").fetchone()[0], 0)
            self.assertNotEqual(conn.execute("SELECT value FROM metadata WHERE key='last_update'").fetchone()[0], 'old-snapshot')

    def test_manifest_prunes_unselected_directories(self):
        excluded = self.root / 'unselected'; excluded.mkdir()
        (excluded / 'Ignored.pas').write_text('unit Ignored; interface type TIgnored = class end; implementation end.')
        manifest = self.base / 'files.txt'; manifest.write_text(str(self.unit), encoding='utf-8')
        env = os.environ.copy(); env['DELPHI_LOOKUP_FILE_LIST'] = str(manifest)
        output = self.run_index(env, '--force')
        self.assertIn('[SKIP] Excluded folder:', output)
        with closing(sqlite3.connect(self.db)) as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM symbols WHERE name='TIgnored'").fetchone()[0], 0)

    def test_streamed_files_keep_independent_unicode_snapshots_at_checkpoints(self):
        expected = {}
        for number, name in enumerate(('First', 'Second', 'Third')):
            path = self.root / f'{name}.pas'
            value = f'Value {number} τ 😀'
            path.write_text(f"unit {name}; interface const {name}Text = '{value}'; implementation end.", encoding='utf-8-sig')
            expected[name] = (path, value)
        self.run_index(None, '--force', '--buffer-size', '1')
        with closing(sqlite3.connect(self.db)) as conn:
            for name, (path, value) in expected.items():
                content, owner = conn.execute('SELECT content,owner_file_path FROM symbols WHERE name=?', [name+'Text']).fetchone()
                self.assertIn(value, content)
                self.assertEqual(owner, str(path))
                graph = json.loads(conn.execute("SELECT scope_graph FROM symbols WHERE type='unit' AND name=?", [name]).fetchone()[0])
                self.assertEqual(set(graph['sourceHashes']), {str(path)})
            conn.execute("INSERT INTO symbols_fts(symbols_fts,rank) VALUES ('integrity-check',1)")

    def test_same_line_overloads_and_locals_keep_distinct_source_locations(self):
        source = self.root / 'Overloads.pas'
        source.write_text('unit Overloads; interface '
            'procedure Work(I: Integer); overload; procedure Work(S: string); overload; '
            'implementation procedure Work(I: Integer); var Value: Integer; begin Value := I; end; '
            'procedure Work(S: string); var Value: Integer; begin Value := Length(S); end; end.')
        # Upgrade a format-6 database, including its owner-aware but lossy key.
        with closing(sqlite3.connect(self.db)) as conn:
            schema = conn.execute("SELECT sql FROM sqlite_master WHERE name='symbols'").fetchone()[0]
            schema = schema.replace('CREATE TABLE symbols', 'CREATE TABLE legacy_symbols', 1)
            schema = schema.replace('CREATE TABLE "symbols"', 'CREATE TABLE legacy_symbols', 1)
            schema = schema.rstrip().removesuffix(')') + ', UNIQUE(name, file_path, type, start_line, owner_file_path))'
            conn.execute(schema)
            columns = ','.join(row[1] for row in conn.execute('PRAGMA table_info(symbols)'))
            conn.execute(f'INSERT INTO legacy_symbols ({columns}) SELECT {columns} FROM symbols')
            conn.execute('DROP TABLE symbols'); conn.execute('ALTER TABLE legacy_symbols RENAME TO symbols')
            conn.execute("UPDATE metadata SET value='6' WHERE key='index_format'"); conn.commit()
        self.run_index(None, '--force')
        with closing(sqlite3.connect(self.db)) as conn:
            routines = conn.execute("SELECT selection_span,is_declaration FROM symbols WHERE name='Work'").fetchall()
            self.assertEqual(len(routines), 4)
            self.assertEqual(sum(row[1] for row in routines), 2)
            self.assertEqual(len({json.loads(row[0])['startOffset'] for row in routines}), 4)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM symbols WHERE name='Value'").fetchone()[0], 2)
            conn.execute("INSERT INTO symbols_fts(symbols_fts,rank) VALUES ('integrity-check',1)")
            for collation in ('BINARY', 'NOCASE'):
                plan = conn.execute('EXPLAIN QUERY PLAN SELECT id FROM symbols WHERE name=? COLLATE '+collation, ['Work']).fetchall()
                self.assertTrue(any('INDEX' in row[3].upper() for row in plan), plan)

    def test_forced_refresh_of_pas_include_preserves_other_owners(self):
        owner = self.root / 'Owner.pas'; part = self.root / 'Part.pas'
        part.write_text('type\n TIncluded = class\n end;')
        owner.write_text('unit Owner; interface {$I Part.pas} implementation end.')
        manifest = self.base / 'files.txt'
        env = os.environ.copy(); env['DELPHI_LOOKUP_FILE_LIST'] = str(manifest)
        for selected in (owner, part):
            manifest.write_text(str(selected), encoding='utf-8')
            self.run_index(env, '--force')
        with closing(sqlite3.connect(self.db)) as conn:
            self.assertEqual({row[0] for row in conn.execute(
                "SELECT owner_file_path FROM symbols WHERE name='TIncluded'")}, {str(owner), str(part)})
        part.write_text('type\n TIncluded = class\n FValue: Integer;\n end;')
        self.run_index()
        with closing(sqlite3.connect(self.db)) as conn:
            self.assertEqual({row[0] for row in conn.execute(
                "SELECT owner_file_path FROM symbols WHERE name='TIncluded'")}, {str(owner), str(part)})

    @unittest.skipUnless(sys.platform == 'win32', 'Windows junction regression')
    def test_directory_junctions_do_not_duplicate_external_sources(self):
        import _winapi
        outside = self.base / 'external'; outside.mkdir()
        (outside / 'External.pas').write_text('unit External; interface type TExternal = class end; implementation end.')
        junction = self.root / 'linked'
        _winapi.CreateJunction(str(outside), str(junction))
        self.addCleanup(lambda: os.rmdir(junction))
        self.run_index(None, '--force')
        with closing(sqlite3.connect(self.db)) as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM symbols WHERE name='TExternal'").fetchone()[0], 0)


if __name__ == '__main__':
    unittest.main()
