"""Curated local Pascal indexing. No changes to source folders; original paths retained."""
import argparse
import hashlib
import json
import msvcrt
import os
from pathlib import Path
import re
import sqlite3
import stat
import subprocess
import time
from collections import Counter
from contextlib import closing

INSTALL = Path(os.environ.get('DELPHI_LOOKUP_HOME', r'D:\Embarcadero RAD Studio\23.0\tools\delphi-lookup'))
STATE = INSTALL / 'local-index'
ROOTS = []  # Loaded from private installation state; never embed project paths here.
EXCLUDED_DIRS = {'.git', '.svn', '.hg', '__history', '__recovery', 'backup',
    'backups', 'bak', 'old', 'archive', 'archives', 'win32', 'win64', 'debug',
    'release', '__dcu_cache', '.vs', '.idea', 'node_modules', '$recycle.bin'}
BACKUP_DIR = re.compile(r'^(?:backup|backups|bak|old|archive)(?:[-_. ].*)?$', re.I)
BACKUP_FILE = re.compile(
    r'(?:[._ -](?:bak|backup|old|orig|save|copy|копия)(?:[._ -]?\d+)?|\s*\(\d+\))\.(?:pas|inc|dpr|dpk|lpr|pp)$'
    r'|^(?:copy of |копия |~)', re.I)

def key(path):
    return os.path.normcase(os.path.abspath(path))


def hidden(path):
    path = Path(path)
    return path.name.startswith('.') or bool(getattr(path.stat(follow_symlinks=False),
        'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_HIDDEN)

def sha(path):
    with open(path, 'rb') as source:
        return hashlib.file_digest(source, 'sha256').hexdigest()


def is_generated_copy(path):
    """A binding/implementation filename alone does not establish generation."""
    path = Path(path)
    if not (path.name.lower().endswith(('_tlb.pas', '_impl.pas')) or '.generated.' in path.name.lower()):
        return False
    with path.open('rb') as source:
        header = source.read(32768)
    if header.startswith((b'\xff\xfe', b'\xfe\xff')):
        text = header.decode('utf-16', errors='replace')
    else:
        try:
            text = header.decode('utf-8-sig')
        except UnicodeDecodeError:
            text = header.decode('mbcs', errors='replace')
    comment = r'(?:\{.*?\}|\(\*.*?\*\)|//[^\r\n]*)'
    prefix = re.match(r'\s*(?:' + comment + r'\s*)*(?:unit\b[^;]*;\s*)?(?:'
        + comment + r'\s*)*', text, re.I | re.S).group()
    return bool(re.search(
        r'automatically (?:generated|created)|auto[- ]generated|generated (?:by|from)'
        r'|(?:do not|don\x27t) (?:edit|modify|change) (?:this (?:file|unit)|it)'
        r'|this (?:file|unit) (?:is|was) generated'
        r'|(?:сгенерирован\w*|создан\w*)\s+автоматически', prefix, re.I))

def write_json(path, value):
    temp = path.with_suffix(path.suffix + '.tmp')
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding='utf-8')
    # Windows readers may briefly open reports without FILE_SHARE_DELETE.
    # Preserve atomic old/new snapshots, with a bounded sharing-conflict retry.
    for attempt in range(16):
        try:
            temp.replace(path)
            break
        except PermissionError as error:
            if getattr(error, 'winerror', None) not in (5, 32, 33) or attempt == 15:
                raise
            time.sleep(0.025)

def load_roots(config):
    """Read the complete source selection without executing configuration code."""
    data = json.loads(Path(config).read_text(encoding='utf-8-sig'))
    if not isinstance(data, dict) or data.get('schemaVersion') != 1:
        raise ValueError('Source configuration requires schemaVersion 1')
    entries = data.get('roots')
    if not isinstance(entries, list) or not entries:
        raise ValueError('Source configuration requires a nonempty roots list')
    roots = []
    for entry in entries:
        if not isinstance(entry, dict) or not isinstance(entry.get('path'), str) or not entry['path'].strip():
            raise ValueError('Each source root requires a nonempty absolute path')
        path = os.path.expandvars(entry['path'])
        if not Path(path).is_absolute():
            raise ValueError('Source roots must use absolute paths')
        category = entry.get('category')
        if category not in ('stdlib', 'third_party', 'user'):
            raise ValueError('Source category must be stdlib, third_party or user')
        roots.append((str(Path(path)), category))
    # Selection order must not accidentally invert the supported library preference.
    return sorted(roots, key=lambda item: 'devexpress\\dxvcl25\\' in item[0].lower())

def add_file_fallbacks(database, roots):
    """Retain searchable source text when AST extraction produced no symbols."""
    fallback_files = []
    with closing(sqlite3.connect(database)) as connection:
        ast_paths = {key(row[0]) for row in connection.execute("SELECT DISTINCT file_path FROM symbols WHERE type<>'file'")}
        obsolete = [row[0] for row in connection.execute("SELECT id,file_path FROM symbols WHERE type='file'")
            if key(row[1]) in ast_paths]
        connection.executemany('DELETE FROM symbols WHERE id=?', [(row_id,) for row_id in obsolete])
        present = {key(row[0]) for row in connection.execute('SELECT DISTINCT file_path FROM symbols')}
        for root in roots:
            added = 0
            for path in root['files']:
                if key(path) in present:
                    continue
                raw = Path(path).read_bytes()
                if raw.startswith((b'\xff\xfe', b'\xfe\xff')):
                    text = raw.decode('utf-16')
                else:
                    try:
                        text = raw.decode('utf-8-sig')
                    except UnicodeDecodeError:
                        text = raw.decode('cp1251', errors='replace')
                name = Path(path).stem
                framework = 'FMX' if name.lower().startswith('fmx.') else None
                comment = 'Full-text source file; AST declarations were not extracted.'
                cursor = connection.execute('''INSERT INTO symbols
                    (name,full_name,type,file_path,content,comments,content_type,
                     source_category,framework,start_line,end_line,is_declaration,content_hash)
                    VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)''',
                    (name, name, 'file', path, text, comment, 'code', root['category'],
                     framework, 1, len(text.splitlines()), 0, hashlib.md5(text.encode('utf-8')).hexdigest()))
                connection.execute('''INSERT INTO symbols_fts(rowid,name,full_name,content,comments)
                    VALUES (?,?,?,?,?)''', (cursor.lastrowid, name, name, text, comment))
                fallback_files.append(path)
                added += 1
            if added:
                connection.execute('UPDATE indexed_folders SET chunks_count=chunks_count+? WHERE folder_path=?',
                    (added, root['path']))
        if fallback_files:
            connection.execute('UPDATE query_cache SET cache_valid=0')
            connection.execute('UPDATE query_log SET cache_valid=0')
        connection.commit()
        # Include pre-existing file fallbacks when this is an incremental update.
        all_fallbacks = [row[0] for row in connection.execute("SELECT file_path FROM symbols WHERE type='file'")]
    return all_fallbacks

def prepare(extensions=('.pas',)):
    extensions = {'.' + value.lstrip('.').lower() for value in extensions}
    if not extensions or not extensions <= {'.pas', '.inc', '.dpr', '.dpk', '.lpr', '.pp'}:
        raise ValueError('Unsupported Pascal source extensions')
    STATE.mkdir(parents=True, exist_ok=True)
    roots, excluded, seen_paths = [], [], set()
    preferred_units = {}
    for source, _ in ROOTS:
        if not Path(source).is_dir():
            raise FileNotFoundError(source)
    for source, category in ROOTS:
        path = Path(source)
        ancestors = [candidate for candidate, _ in ROOTS
                     if key(path).startswith(key(candidate) + os.sep)]
        parent = min(ancestors, key=lambda item: len(key(item)), default=None)
        duplicate = next((r for r in roots if key(path) == key(r['path'])), None)
        if parent:
            excluded.append({'path': source, 'reason': 'nested_root', 'canonical': parent})
        elif duplicate:
            excluded.append({'path': source, 'reason': 'duplicate_root', 'canonical': duplicate['path']})
        else:
            roots.append({'path': source, 'category': category, 'files': []})

    hashes = {}
    db = INSTALL / 'delphi_symbols.db'
    if db.exists():
        with closing(sqlite3.connect(db.as_uri() + '?mode=ro', uri=True)) as connection:
            indexed = [r[0] for r in connection.execute('SELECT DISTINCT file_path FROM symbols')]
        # Existing source paths outside this batch are canonical, e.g. RAD Studio.
        for path in indexed:
            if not any(key(path).startswith(key(r['path']) + os.sep) for r in roots) and Path(path).is_file():
                hashes.setdefault(sha(path), path)

    for root in roots:
        for folder, dirs, files in os.walk(root['path']):
            dirs.sort(key=str.casefold)
            if (Path(folder) / '.noindex').exists():
                excluded.append({'path': folder, 'reason': 'noindex'})
                dirs[:] = []
                continue
            for name in dirs[:]:
                child = Path(folder) / name
                if hidden(child) or name.lower() in EXCLUDED_DIRS or BACKUP_DIR.match(name) or child.is_junction() or child.is_symlink():
                    excluded.append({'path': str(child), 'reason': 'backup_build_or_link_directory'})
                    dirs.remove(name)
            for name in sorted(files, key=str.casefold):
                if Path(name).suffix.lower() not in extensions:
                    continue
                path = str(Path(folder) / name)
                devexpress23 = 'devexpress\\dxvcl23\\' in path.lower()
                devexpress25 = 'devexpress\\dxvcl25\\' in path.lower()
                reason = None
                if hidden(path):
                    reason = 'hidden_source'
                elif key(path) in seen_paths:
                    reason = 'duplicate_path'
                elif BACKUP_FILE.search(name):
                    reason = 'backup_filename'
                elif is_generated_copy(path):
                    reason = 'generated_copy'
                seen_paths.add(key(path))
                if reason:
                    excluded.append({'path': path, 'reason': reason})
                    continue
                if devexpress23 or devexpress25:
                    # Match actual Pascal unit names, even if a version moved its file.
                    header = Path(path).read_bytes().decode('utf-8-sig', errors='replace')
                    unit = re.search(r'^\s*unit\s+([\w.]+)\s*;', header, re.I | re.M)
                    unit_key = unit.group(1).casefold() if unit else name.casefold()
                    if devexpress25 and unit_key in preferred_units:
                        excluded.append({'path': path, 'reason': 'devexpress23_unit_preferred',
                            'canonical': preferred_units[unit_key]})
                        continue
                digest = sha(path)
                if digest in hashes:
                    excluded.append({'path': path, 'reason': 'identical_sha256', 'canonical': hashes[digest], 'sha256': digest})
                    continue
                hashes[digest] = path
                root['files'].append(path)
                if devexpress23:
                    preferred_units[unit_key] = path
    selected = [path for root in roots for path in root['files']]
    manifest = STATE / 'selected-files.txt'
    manifest.write_text('\n'.join(selected) + '\n', encoding='utf-8')
    write_json(STATE / 'roots.json', roots)
    write_json(STATE / 'excluded.json', excluded)
    per_extension = Counter(Path(path).suffix.lower() for path in selected)
    summary = {'roots': len(roots), 'selected_files': len(selected),
        'selected_pas': per_extension['.pas'], 'selected_by_extension': dict(per_extension),
        'selected_bytes': sum(Path(path).stat().st_size for path in selected),
        'excluded': dict(Counter(item['reason'] for item in excluded)),
        'per_root': {r['path']: len(r['files']) for r in roots}}
    write_json(STATE / 'inventory.json', summary)
    print(json.dumps(summary, ensure_ascii=False, indent=2), flush=True)
    return roots, manifest

def prune_excluded_paths(database, roots):
    """Drop stale curated sources after moves, deletions or deduplication changes."""
    allowed = {key(path) for root in roots for path in root['files']}
    with closing(sqlite3.connect(database)) as connection:
        tables = {r[0] for r in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        has_owner = any(r[1] == 'owner_file_path' for r in connection.execute('PRAGMA table_info(symbols)'))
        owner = "COALESCE(NULLIF(owner_file_path,''),file_path)" if has_owner else 'file_path'
        stale = [path for (path,) in connection.execute(f'SELECT DISTINCT {owner} FROM symbols')
                 if key(path) not in allowed and (has_owner or Path(path).suffix.lower() != '.inc')
                 and any(key(path).startswith(key(root['path']) + os.sep) for root in roots)]
        for path in stale:
            if 'vec_embeddings' in tables:
                connection.execute(f'DELETE FROM vec_embeddings WHERE symbol_id IN (SELECT id FROM symbols WHERE {owner}=?)', (path,))
            connection.execute(f'DELETE FROM symbols WHERE {owner}=?', (path,))
            if 'scope_graph_files' in tables:
                connection.execute('DELETE FROM scope_graph_files WHERE owner_file_path=?', (path,))
            for table in ('indexed_files', 'file_hashes'):
                if table in tables:
                    connection.execute(f'DELETE FROM {table} WHERE file_path=?', (path,))
        connection.commit()
    return stale


def publish_working(roots, progress):
    live_db = INSTALL / 'delphi_symbols.db'
    working_db = STATE / 'working.db'
    progress.pop('error', None)
    prune_excluded_paths(working_db, roots)
    fallback_files = add_file_fallbacks(working_db, roots)
    with closing(sqlite3.connect(working_db)) as connection:
        # Replacements/deletions in older indexes can leave stale FTS row IDs.
        # Rebuild from the authoritative symbols table before publishing.
        connection.execute("INSERT INTO symbols_fts(symbols_fts) VALUES ('rebuild')")
        connection.commit()
        connection.execute("INSERT INTO symbols_fts(symbols_fts,rank) VALUES ('integrity-check',1)")
        connection.commit()
        actual_paths = [r[0] for r in connection.execute('SELECT DISTINCT file_path FROM symbols')]
        allowed = {key(path) for root in roots for path in root['files']}
        batch_paths = {key(path) for path in actual_paths if any(
            key(path).startswith(key(root['path']) + os.sep) for root in roots)}
        has_owner = any(r[1] == 'owner_file_path' for r in connection.execute('PRAGMA table_info(symbols)'))
        if has_owner:
            included_dependencies = {key(path) for path, owner in connection.execute(
                'SELECT DISTINCT file_path,owner_file_path FROM symbols')
                if owner and key(owner) in allowed and key(path) not in allowed}
        else:
            included_dependencies = {path for path in batch_paths - allowed if Path(path).suffix.lower() == '.inc'}
        unexpected = sorted(batch_paths - allowed - included_dependencies)
        if unexpected:
            raise RuntimeError(f'Excluded paths found in index: {unexpected[:10]}')
        if allowed - batch_paths:
            raise RuntimeError('Some selected source files are missing from the index')
        fallback_files = [path for path in fallback_files if key(path) in allowed]
        write_json(STATE / 'coverage.json', {
            'selected_files': len(allowed), 'files_with_symbols': len(batch_paths & allowed),
            'files_with_ast_symbols': len(batch_paths & allowed) - len(fallback_files),
            'included_dependencies': sorted(included_dependencies),
            'fallback_files': fallback_files,
            'without_symbols': sorted(allowed - batch_paths),
            'excluded_paths_in_index': unexpected,
            'fts_integrity': 'ok',
        })
        result = connection.execute('PRAGMA quick_check').fetchone()[0]
        if result != 'ok':
            raise RuntimeError(f'Database quick_check: {result}')
        connection.execute('PRAGMA wal_checkpoint(TRUNCATE)')
        connection.execute('PRAGMA journal_mode=DELETE')
    with closing(sqlite3.connect(live_db)) as connection:
        connection.execute('PRAGMA wal_checkpoint(TRUNCATE)')
        connection.execute('PRAGMA journal_mode=DELETE')
    backup = STATE / ('before-local-' + time.strftime('%Y%m%d-%H%M%S') +
                      f'-{time.time_ns() % 1_000_000_000:09d}.db')
    live_db.replace(backup)
    try:
        working_db.replace(live_db)
    except BaseException:
        backup.replace(live_db)
        raise
    progress['backup'] = str(backup)
    progress['status'] = 'completed'
    progress['finished'] = time.strftime('%Y-%m-%d %H:%M:%S')

def run(roots, manifest, force=False, extensions=('.pas',)):
    env = os.environ.copy()
    env['DELPHI_LOOKUP_FILE_LIST'] = str(manifest)
    progress = {'started': time.strftime('%Y-%m-%d %H:%M:%S'), 'completed': [], 'status': 'running'}
    live_db = INSTALL / 'delphi_symbols.db'
    working_db = STATE / 'working.db'
    # Keep installed searches available while the new index is being built.
    with closing(sqlite3.connect(live_db.as_uri() + '?mode=ro', uri=True)) as source:
        with closing(sqlite3.connect(working_db)) as target:
            source.backup(target)
    try:
        for i, root in enumerate(roots, 1):
            if not root['files']:
                continue
            progress['current'] = root['path']
            write_json(STATE / 'progress.json', progress)
            log = STATE / f'{i:02d}-{Path(root["path"]).parent.name}-{Path(root["path"]).name}.log'
            print(f'[{i}/{len(roots)}] {root["path"]}: {len(root["files"])} sources', flush=True)
            with log.open('w', encoding='utf-8') as output:
                command = [str(INSTALL / 'delphi-indexer.exe'), root['path'],
                    '--database', str(working_db), '--category', root['category'],
                    '--extensions', ','.join(extensions)]
                if force:
                    command.append('--force')
                result = subprocess.run(command, env=env, cwd=INSTALL,
                    stdout=output, stderr=subprocess.STDOUT)
            if result.returncode:
                raise RuntimeError(f'Indexer exited {result.returncode}: {log}')
            progress['completed'].append({'path': root['path'], 'log': str(log)})
        publish_working(roots, progress)
    except BaseException as error:
        progress['status'] = 'failed'
        progress['error'] = str(error)
        raise
    finally:
        write_json(STATE / 'progress.json', progress)

def main():
    global ROOTS
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', type=Path, default=STATE / 'sources.json',
                        help='Private source roots JSON (default: local-index/sources.json)')
    parser.add_argument('--inventory-only', action='store_true')
    parser.add_argument('--force', action='store_true', help='Full parse with per-buffer checkpoints')
    parser.add_argument('--extensions', default='pas', help='Comma-separated Pascal source suffixes (default pas)')
    args = parser.parse_args()
    ROOTS = load_roots(args.config)
    STATE.mkdir(parents=True, exist_ok=True)
    with (STATE / 'update.lock').open('a+b') as lock:
        if lock.tell() == 0:
            lock.write(b'0')
            lock.flush()
        lock.seek(0)
        try:
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            raise RuntimeError('Another local index update is already running') from None
        try:
            extensions = args.extensions.split(',')
            selected_roots, selected_manifest = prepare(extensions)
            if not args.inventory_only:
                run(selected_roots, selected_manifest, args.force, extensions)
        finally:
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)

if __name__ == '__main__':
    main()
