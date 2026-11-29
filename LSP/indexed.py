"""Bounded, read-only symbol queries; each query sees the latest published DB."""
from contextlib import closing
from collections import OrderedDict
import threading
from pathlib import Path
import json
import re
import sqlite3
from urllib.parse import unquote, urlsplit

KINDS = {'field': 8, 'parameter': 13, 'typeparam': 26, 'typedecl': 26,
         'variable': 13, 'constant': 14, 'method': 6, 'class': 5, 'interface': 11,
         'record': 23, 'type': 26, 'unit': 2,
         'procedure': 12, 'function': 12, 'constructor': 9, 'destructor': 6,
         'property': 7, 'const': 14, 'resourcestring': 14, 'var': 13,
         'program': 2, 'library': 2, 'package': 4,
         'method_implementation': 6, 'reference': 13, 'file': 1}


def path_from_uri(uri):
    parsed = urlsplit(uri)
    if parsed.scheme.lower() != 'file':
        raise ValueError('Only file URIs are supported')
    value = unquote(parsed.path)
    if parsed.netloc and parsed.netloc.lower() != 'localhost':
        value = '//' + parsed.netloc + value
    elif re.match(r'^/[A-Za-z]:', value):
        value = value[1:]
    if re.match(r'^/mnt/[A-Za-z]/', value):
        value = value[5].upper() + ':' + value[6:]
    return Path(value)


def source_text(path):
    data = Path(path).read_bytes()
    if data.startswith((b'\xff\xfe', b'\xfe\xff')):
        return data.decode('utf-16')
    try:
        return data.decode('utf-8-sig')
    except UnicodeDecodeError:
        return data.decode('mbcs', errors='replace')


def span(line, start=0, end=None):
    return {'start': {'line': max(0, line), 'character': start},
            'end': {'line': max(0, line), 'character': start if end is None else end}}


def utf16_len(text):
    return len(text.encode('utf-16-le')) // 2


def identifier(text, position):
    lines = text.splitlines()
    line, column = position['line'], position['character']
    if line < 0 or line >= len(lines) or column < 0:
        return ''
    value = lines[line]
    offset = 0
    for offset in range(len(value) + 1):
        if utf16_len(value[:offset]) >= column:
            break
    if utf16_len(value[:offset]) != column:
        return ''
    for match in re.finditer(r'[^\W\d]\w*', value, re.UNICODE):
        if match.start() <= offset <= match.end():
            return match.group()
    return ''


def source_metadata(row):
    """Read optional UTF-16 physical spans; old databases keep line-only fallback."""
    try:
        full = json.loads(row.get('source_spans') or '{}')
        selection = json.loads(row.get('selection_span') or 'null')
        segments = full.get('segments', [])
        if full.get('kind', 'unknown') not in ('unknown', 'token', 'exact', 'derived', 'partial'):
            return [], None, 'unknown'
        def valid(item):
            return (isinstance(item, dict) and isinstance(item.get('fileName'), str) and
                    all(type(item.get(side, {}).get(key)) is int and item[side][key] >= 0
                        for side in ('start', 'end') for key in ('line', 'character')) and
                    (item['start']['line'], item['start']['character']) <=
                    (item['end']['line'], item['end']['character']))
        if not isinstance(segments, list) or any(not valid(item) for item in segments):
            return [], None, 'unknown'
        if selection is not None and not valid(selection):
            selection = None
        return segments, selection, full.get('kind', 'unknown')
    except (ValueError, TypeError, AttributeError):
        return [], None, 'unknown'


def symbol(row):
    segments, selection, kind = source_metadata(row)
    location = span(row['start_line'] - 1)
    if selection and selection['fileName'].casefold() == row['file_path'].casefold():
        location = {side: selection[side] for side in ('start', 'end')}
    elif len(segments) == 1 and segments[0]['fileName'].casefold() == row['file_path'].casefold():
        location = {side: segments[0][side] for side in ('start', 'end')}
    result = {'name': row['full_name'] or row['name'],
            'kind': KINDS.get(row['type'], 13),
            'location': {'uri': Path(row['file_path']).as_uri(),
                         'range': location},
            'containerName': row.get('parent_class') or ''}
    if segments:
        result['sourceSpans'] = segments
        result['sourceRangeKind'] = kind
        result['sourceOwner'] = row.get('owner_file_path') or row['file_path']
    if row.get('scope_candidate'):
        result['scopeCandidate'] = row['scope_candidate']
    return result


def document_symbol(row):
    result = symbol(row)
    segments, selection, _ = source_metadata(row)
    selection_range = result['location']['range']
    full_range = selection_range
    if len(segments) == 1 and segments[0]['fileName'].casefold() == row['file_path'].casefold():
        candidate = {side: segments[0][side] for side in ('start', 'end')}
        if (candidate['start']['line'], candidate['start']['character']) <= (selection_range['start']['line'], selection_range['start']['character']) and (selection_range['end']['line'], selection_range['end']['character']) <= (candidate['end']['line'], candidate['end']['character']):
            full_range = candidate
    return dict(name=result['name'], kind=result['kind'], range=full_range,
                selectionRange=selection_range, **{key: result[key] for key in ('sourceSpans', 'sourceRangeKind', 'sourceOwner') if key in result})


class Indexes:
    def __init__(self, shared):
        self.shared = Path(shared).resolve()
        self.projects = []
        self.errors = {}
        self.scope_cache = OrderedDict()
        self.scope_cache_bytes = 0
        self.scope_cache_lock = threading.Lock()

    def databases(self, scope):
        if scope not in ('project', 'index', 'all'):
            raise ValueError('scope must be project, index or all')
        return ([p for p in self.projects if p.is_file()] if scope != 'index' else []) + (
            [self.shared] if scope != 'project' and self.shared.is_file() else [])

    def select(self, database, sql, params):
        with closing(sqlite3.connect(database.as_uri() + '?mode=ro', uri=True, timeout=2)) as conn:
            conn.row_factory = sqlite3.Row
            return [dict(row) for row in conn.execute(sql, params)]

    def search(self, query, scope='all', limit=100, exact=False, file=None):
        if not isinstance(query, str) or len(query) > 512:
            raise ValueError('query must be a string of at most 512 characters')
        limit = min(max(int(limit), 1), 1000)
        output, seen = [], set()
        escaped = query.replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_')
        for database in self.databases(scope):
            if file:
                where, params = 'file_path = ? COLLATE NOCASE', [str(file)]
            elif exact:
                where, params = '(name = ? COLLATE NOCASE OR full_name = ? COLLATE NOCASE)', [query, query]
            else:
                where, params = "(name LIKE ? ESCAPE '\\' OR full_name LIKE ? ESCAPE '\\')", [escaped + '%', escaped + '%']
            try:
                rows = self.select(database,
                    'SELECT * FROM symbols WHERE ' + where + ' AND type <> \'file\' '
                    'ORDER BY CASE WHEN name = ? COLLATE NOCASE THEN 0 ELSE 1 END, '
                    'is_declaration DESC, name COLLATE NOCASE, file_path, start_line LIMIT ?',
                    params + [query, limit])
                self.errors.pop(str(database), None)
            except sqlite3.Error as error:
                self.errors[str(database)] = str(error)
                continue
            for row in rows:
                key = (row['file_path'].casefold(), row['name'].casefold(), row['type'], row['start_line'],
                       (row.get('owner_file_path') or '').casefold())
                if key not in seen:
                    seen.add(key)
                    output.append(row)
                    if len(output) == limit:
                        return output
        return output

    def scoped_search(self, name, path, position, text, read_text):
        from scope_graph import ScopeResolver
        return ScopeResolver(self, read_text).candidates(name, path, position, text)

    def reference_files(self, name, limit=200):
        paths = set()
        # The candidate search is lexical, never a claim of semantic binding.
        for database in self.databases('all'):
            phrase = 'content:"' + name.replace('"', '""').replace('_', ' ') + '"'
            try:
                rows = self.select(database,
                    'SELECT DISTINCT s.file_path FROM symbols s JOIN symbols_fts f ON s.id=f.rowid '
                    'WHERE symbols_fts MATCH ? LIMIT ?', [phrase, limit])
            except sqlite3.OperationalError:
                rows = self.select(database,
                    'SELECT DISTINCT file_path FROM symbols WHERE content LIKE ? LIMIT ?',
                    ['%' + name.replace('%', '').replace('_', '%') + '%', limit])
            paths.update(row['file_path'] for row in rows)
        return sorted(paths)[:limit]


def occurrences(text, name):
    """Pascal identifier tokens outside strings/comments, with UTF-16 ranges."""
    tokens = re.compile(r"//[^\r\n]*|\{[^}]*\}|\(\*.*?\*\)|'(?:''|[^'])*'|[^\W\d]\w*", re.S)
    line, line_start, previous = 0, 0, 0
    for match in tokens.finditer(text):
        segment = text[previous:match.start()]
        line += segment.count('\n')
        last = text.rfind('\n', previous, match.start())
        if last >= 0:
            line_start = last + 1
        value = match.group()
        if value.casefold() == name.casefold():
            start = utf16_len(text[line_start:match.start()])
            yield span(line, start, start + utf16_len(value))
        line += value.count('\n')
        if '\n' in value:
            line_start = text.rfind('\n', match.start(), match.end()) + 1
        previous = match.end()
