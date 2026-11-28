"""Debounced background indexing into isolated per-workspace shadow databases."""
import asyncio
from contextlib import closing
import hashlib
import json
import msvcrt
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import stat
import uuid

SKIP = {'.git', '.svn', '.hg', '__history', '__recovery', '__dcu_cache', 'win32',
        'win64', 'debug', 'release', 'node_modules', '.vs', '.idea', 'backup', 'backups', 'bak', 'old'}


async def background_io(function, *args):
    # Do not release the per-workspace writer lock while a cancelled publisher
    # still runs in an executor thread and could overwrite another writer.
    task = asyncio.create_task(asyncio.to_thread(function, *args))
    try:
        return await asyncio.shield(task)
    except asyncio.CancelledError:
        await task
        raise


def source_files(root):
    files = []
    for directory, dirs, names in os.walk(root, followlinks=False):
        dirs[:] = [name for name in dirs if name.casefold() not in SKIP and
                   not re.match(r'^(backup|backups|bak|old|archive)([-_. ].*)?$', name, re.I) and
                   not (Path(directory, name).stat().st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT)]
        for name in names:
            if name.lower().endswith('.pas') and not re.search(r'([._ -](bak|old|orig|backup|copy)|\(\d+\))\.pas$', name, re.I):
                path = Path(directory, name)
                if not path.is_symlink():
                    files.append(str(path))
    return sorted(files, key=str.casefold)


class ProjectIndex:
    def __init__(self, root, home, state_home, env, context):
        self.root = Path(root).resolve()
        self.context = context
        digest = hashlib.sha256((str(self.root).casefold() + ':' + context.fingerprint).encode()).hexdigest()[:20]
        self.state = Path(state_home).resolve() / ('lsp-' + digest)
        if self.state.resolve().is_relative_to(self.root):
            raise ValueError('Project index state must be outside the checkout')
        self.database = self.state / 'symbols.db'
        if self.database.resolve() == (Path(home) / 'delphi_symbols.db').resolve():
            raise ValueError('Project index must not overwrite the shared database')
        self.home, self.env = Path(home).resolve(), env
        self.event = asyncio.Event()
        self.force = False
        self.status = {'root': str(self.root), 'database': str(self.database), 'state': 'queued',
                       'contextFingerprint': context.fingerprint, 'target': context.data,
                       'contextValid': True, 'requiresReconnect': False}
        self.process = None
        self.task = None

    def schedule(self, force=False):
        self.force |= force
        self.event.set()
        if self.task is None:
            self.task = asyncio.create_task(self.worker())

    async def worker(self):
        self.state.mkdir(parents=True, exist_ok=True)
        while True:
            await self.event.wait()
            self.event.clear()
            await asyncio.sleep(1)
            if self.event.is_set():
                continue
            lock = (self.state / 'writer.lock').open('a+b')
            if lock.tell() == 0:
                lock.write(b'0')
                lock.flush()
            lock.seek(0)
            try:
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError:
                lock.close()
                self.status['state'] = 'waiting-for-writer'
                await asyncio.sleep(3)
                self.event.set()
                continue
            try:
                await self.update()
            except asyncio.CancelledError:
                raise
            except Exception as error:
                self.status.update(state='failed', error=str(error))
            finally:
                lock.seek(0)
                msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)
                lock.close()
                (self.state / 'status.json').write_text(json.dumps(self.status, indent=2), encoding='utf-8')

    async def update(self):
        self.status.update(state='indexing', error=None)
        force, self.force = self.force, False
        files = await asyncio.to_thread(source_files, self.root)
        try:
            context = await asyncio.to_thread(self.context.with_dependencies, files)
        except ValueError:
            self.status.update(contextValid=False, requiresReconnect=True)
            raise
        context_file = self.state / 'index-context.json'
        context_file.write_text(context.serialized, encoding='utf-8')
        manifest = self.state / 'files.txt'
        manifest.write_text('\n'.join(files), encoding='utf-8')
        working = self.state / ('working-' + uuid.uuid4().hex + '.db')
        if not force:
            await background_io(self.clone_snapshot, working)
        env = self.env.copy()
        env['DELPHI_LOOKUP_FILE_LIST'] = str(manifest)
        command = [str(self.home / 'delphi-indexer.exe'), str(self.root), '--database', str(working),
                   '--category', 'user', '--no-config', '--index-context', str(context_file)]
        if force:
            command.append('--force')
        with (self.state / 'indexer.log').open('wb') as log:
            self.process = await asyncio.create_subprocess_exec(*command, env=env, cwd=str(self.home),
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0,
                stdout=log, stderr=log)
            code = await self.process.wait()
        self.process = None
        if code:
            raise RuntimeError(f'Indexer exited {code}; see {self.state / "indexer.log"}')
        try:
            checked = await asyncio.to_thread(self.context.with_dependencies, files)
        except ValueError:
            self.status.update(contextValid=False, requiresReconnect=True)
            raise
        if checked.fingerprint != context.fingerprint:
            self.event.set()
            raise RuntimeError('Include dependencies changed while indexing; retry scheduled')
        count = await background_io(self.publish_snapshot, working, context.fingerprint)
        self.status.update(state='ready', files=len(files), symbols=count,
                           contextFingerprint=context.fingerprint)

    def clone_snapshot(self, working):
        if self.database.exists():
            with closing(sqlite3.connect(self.database.as_uri() + '?mode=ro', uri=True)) as source:
                with closing(sqlite3.connect(working)) as target:
                    source.backup(target)

    def publish_snapshot(self, working, fingerprint):
        with closing(sqlite3.connect(working)) as conn:
            row = conn.execute("SELECT value FROM metadata WHERE key='index_context_fingerprint'").fetchone()
            if not row or row[0] != fingerprint:
                raise RuntimeError('Indexer did not preserve the selected IDE/project context')
            if conn.execute('PRAGMA quick_check').fetchone()[0] != 'ok':
                raise RuntimeError('Project database integrity check failed')
            conn.execute("INSERT INTO symbols_fts(symbols_fts) VALUES ('rebuild')")
            conn.commit()
            conn.execute("INSERT INTO symbols_fts(symbols_fts,rank) VALUES ('integrity-check',1)")
            conn.commit()
            count = conn.execute('SELECT COUNT(*) FROM symbols').fetchone()[0]
            conn.execute('PRAGMA wal_checkpoint(TRUNCATE)')
            conn.execute('PRAGMA journal_mode=DELETE')
        working.replace(self.database)
        return count

    async def close(self):
        if self.process is not None and self.process.returncode is None:
            self.process.kill()
            await self.process.wait()
        if self.task is not None:
            self.task.cancel()
            await asyncio.gather(self.task, return_exceptions=True)
