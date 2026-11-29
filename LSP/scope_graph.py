"""Optional AST scope/import candidates. Never a compiler binding or rename model."""
from contextlib import closing
import hashlib
import json
from pathlib import Path
import re
import sqlite3


def point(value):
    return value['line'], value['character']


def contains(span, path, position):
    return (span['fileName'].casefold() == str(path).casefold() and
            point(span['start']) <= point(position) < point(span['end']))


def base_type(name):
    return re.sub(r'<[^<>]*>', '', name).casefold()


def qualifier(text, position):
    lines = text.splitlines()
    if not 0 <= position['line'] < len(lines):
        return None
    line = lines[position['line']]
    prefix = line.encode('utf-16-le')[:position['character'] * 2].decode('utf-16-le', errors='ignore')
    # A cursor can be inside the current identifier; remove that partial token.
    prefix = re.sub(r'[^\W\d]\w*$', '', prefix)
    if not prefix.rstrip().endswith('.'):
        return ''
    match = re.search(r'([^\W\d]\w*(?:\s*\.\s*[^\W\d]\w*)*)\s*\.\s*$', prefix)
    return re.sub(r'\s+', '', match[1]) if match else None


def decode_graph(value):
    """Validate optional cache metadata before following any graph edges."""
    try:
        graph = json.loads(value)
        if (graph['schemaVersion'] != 1 or type(graph['complete']) is not bool or
                not isinstance(graph['unitName'], str) or not isinstance(graph['owner'], str) or
                not isinstance(graph['configurationKey'], str) or not isinstance(graph['sourceHashes'], dict)):
            return None
        scopes, declarations, imports = graph['scopes'], graph['declarations'], graph['imports']
        if not scopes or not all(isinstance(v, list) for v in (scopes, declarations, imports)):
            return None
        def spans(items):
            return isinstance(items, list) and all(isinstance(s['fileName'], str) and
                type(s['sourceId']) is int and s['sourceId'] > 0 and
                all(type(s[k]) is int and s[k] >= 0 for k in ('startOffset', 'endOffset', 'startSequence', 'endSequence')) and
                s['startOffset'] <= s['endOffset'] and s['startSequence'] <= s['endSequence'] and
                all(type(s[side][key]) is int and s[side][key] >= 0
                    for side in ('start', 'end') for key in ('line', 'character')) and
                point(s['start']) <= point(s['end']) and
                (s['start']['line'] != s['end']['line'] or
                 s['endOffset'] - s['startOffset'] == s['end']['character'] - s['start']['character'])
                for s in items)
        for i, scope in enumerate(scopes):
            if (type(scope['id']) is not int or scope['id'] != i or
                    type(scope['parentId']) is not int or not -1 <= scope['parentId'] < i or
                    scope['kind'] not in ('unit', 'section', 'routine', 'type', 'block') or
                    not isinstance(scope['section'], str) or not isinstance(scope['ownerTypeName'], str) or
                    not spans(scope['spans'])):
                return None
        for i, decl in enumerate(declarations):
            if (type(decl['id']) is not int or decl['id'] != i or
                    type(decl['scopeId']) is not int or not 0 <= decl['scopeId'] < len(scopes) or
                    type(decl['memberScopeId']) is not int or not -1 <= decl['memberScopeId'] < len(scopes) or
                    not all(isinstance(decl[k], str) for k in
                        ('name', 'qualifiedName', 'kind', 'section', 'visibility', 'typeName')) or
                    not isinstance(decl['ancestorNames'], list) or
                    not all(isinstance(n, str) for n in decl['ancestorNames']) or
                    type(decl['isImplementation']) is not bool or not spans(decl['spans']) or
                    ('selection' in decl and not spans([decl['selection']]))):
                return None
        for item in imports:
            if (not isinstance(item['unitName'], str) or item['section'] not in ('interface', 'implementation', 'unit') or
                    type(item['order']) is not int):
                return None
        if not all(isinstance(k, str) and isinstance(v, str) and re.fullmatch('[0-9a-f]{64}', v)
                   for k, v in graph['sourceHashes'].items()):
            return None
        physical = {name.casefold() for name in graph['sourceHashes']}
        all_spans = [v for item in scopes + declarations + imports for v in item.get('spans', [])]
        all_spans += [d['selection'] for d in declarations if 'selection' in d]
        if any(s['fileName'].casefold() not in physical for s in all_spans):
            return None
        return graph
    except (ValueError, KeyError, TypeError, IndexError, RecursionError):
        return None


class ScopeResolver:
    def __init__(self, indexes, read_text):
        self.indexes, self.read_text = indexes, read_text
        self.texts = {}

    def text(self, path):
        key = str(path).casefold()
        if key not in self.texts:
            self.texts[key] = self.read_text(Path(path))
        return self.texts[key]

    def cached_graph(self, conn, database, revision, row_id, size):
        key = (str(database), revision, row_id)
        with self.indexes.scope_cache_lock:
            cached = self.indexes.scope_cache.get(key)
            if cached:
                self.indexes.scope_cache.move_to_end(key)
                return cached[0]
        value = conn.execute('SELECT scope_graph FROM symbols WHERE id=?', [row_id]).fetchone()[0]
        graph = decode_graph(value)
        # A per-Indexes LRU owns immutable decoded metadata, not ASTs or source buffers.
        budget = 64 * 1024 * 1024
        if graph is not None and size <= budget:
            with self.indexes.scope_cache_lock:
                if key not in self.indexes.scope_cache:
                    while self.indexes.scope_cache and self.indexes.scope_cache_bytes + size > budget:
                        _, (_, old_size) = self.indexes.scope_cache.popitem(last=False)
                        self.indexes.scope_cache_bytes -= old_size
                    self.indexes.scope_cache[key] = graph, size
                    self.indexes.scope_cache_bytes += size
        return graph

    def load(self, database, owners=None, units=None):
        # Read only graphs for this owner and its direct imports, never all ASTs.
        if owners:
            where, params = 'owner_file_path COLLATE NOCASE IN (' + ','.join('?' for _ in owners) + ')', owners
        else:
            where, params = 'name COLLATE NOCASE IN (' + ','.join('?' for _ in units) + ')', units
        try:
            with closing(sqlite3.connect(database.as_uri() + '?mode=ro', uri=True, timeout=2)) as conn:
                conn.execute('BEGIN')
                context = conn.execute("SELECT value FROM metadata WHERE key='index_context_fingerprint'").fetchone()
                fingerprint = context[0] if context else ''
                stat = database.stat()
                wal = Path(str(database) + '-wal')
                wal_stat = wal.stat() if wal.exists() else None
                revision = (stat.st_mtime_ns, stat.st_size, wal_stat.st_mtime_ns if wal_stat else 0, wal_stat.st_size if wal_stat else 0)
                rows = list(conn.execute("SELECT id, length(CAST(scope_graph AS BLOB)) FROM symbols WHERE type='unit' AND " + where, params))
                graphs = [self.cached_graph(conn, database, revision, row_id, size) for row_id, size in rows if size]
            result = []
            for graph in graphs:
                if graph is None or graph['configurationKey'] != fingerprint:
                    continue
                if not graph['sourceHashes'] or not all(
                        hashlib.sha256(self.text(path).encode('utf-8')).hexdigest() == checksum
                        for path, checksum in graph['sourceHashes'].items()):
                    continue
                graph = dict(graph, database=str(database))
                result.append(graph)
            return result
        except (sqlite3.Error, OSError, UnicodeError):
            return []

    @staticmethod
    def chain(graph, scope_id):
        result = []
        while scope_id >= 0:
            result.append(scope_id)
            scope_id = graph['scopes'][scope_id]['parentId']
        return result

    @staticmethod
    def top_level(graph, declaration):
        scope = graph['scopes'][declaration['scopeId']]
        return scope['kind'] in ('unit', 'section') and '.' not in declaration['name']

    def imports(self, graph, section):
        return [i['unitName'] for i in graph['imports']
                if i['section'] in ('interface', 'unit') or section == 'implementation']

    def imported(self, graph, section):
        names = self.imports(graph, section)
        result = []
        if names:
            for db in self.indexes.databases('all'):
                # SQLite's portable parameter limit is 999.
                for start in range(0, len(names), 200):
                    result.extend(self.load(db, units=names[start:start + 200]))
        order = {name.casefold(): i for i, name in enumerate(names)}
        return sorted(result, key=lambda g: -order[g['unitName'].casefold()])

    def named_types(self, graphs, name):
        name = base_type(name)
        return [(g, d) for g in graphs for d in g['declarations']
                if d['memberScopeId'] >= 0 and g['scopes'][d['memberScopeId']]['kind'] == 'type' and
                base_type(d['qualifiedName']) in (name, base_type(g['unitName']) + '.' + name)]

    def members(self, graphs, types, name, own, protected=False, visited=None, strict_types=()):
        visited = set() if visited is None else visited
        result = []
        if len(visited) >= 128:
            return result
        for graph, decl in types:
            key = graph['owner'].casefold(), decl['id']
            if key in visited:
                continue
            visited.add(key)
            values = [d for d in graph['declarations'] if d['scopeId'] == decl['memberScopeId'] and
                      d['name'].casefold() == name.casefold() and
                      (d['visibility'] != 'strictprivate' or key in strict_types) and
                      (d['visibility'] != 'strictprotected' or protected) and
                      (graph['owner'].casefold() == own.casefold() or
                       d['visibility'] in ('public', 'published', 'automated', 'default') or
                       (protected and d['visibility'] in ('protected', 'strictprotected')))]
            if values:
                result.extend((graph, d, 0, 'type member') for d in values)
            else:
                if decl['typeName']:
                    result.extend(self.members(graphs, self.named_types(graphs, decl['typeName']), name, own, protected, visited, strict_types))
                for ancestor in decl['ancestorNames']:
                    result.extend((g, d, rank + 1, 'ancestor member') for g, d, rank, _ in
                        self.members(graphs, self.named_types(graphs, ancestor), name, own, protected, visited, strict_types))
        return result

    def lexical(self, graph, active, name, path, position):
        chain = self.chain(graph, active)
        section = graph['scopes'][active]['section']
        result = []
        for d in graph['declarations']:
            if d['name'].casefold() != name.casefold():
                continue
            if d['scopeId'] in chain:
                rank = 100 if graph['scopes'][d['scopeId']]['kind'] in ('unit', 'section') else chain.index(d['scopeId'])
                selection = d.get('selection')
                if (graph['scopes'][d['scopeId']]['kind'] == 'block' and selection and
                        selection['fileName'].casefold() == str(path).casefold() and
                        point(selection['start']) > point(position)):
                    continue
                result.append((graph, d, rank, 'lexical scope'))
            elif self.top_level(graph, d) and (d['section'] != 'implementation' or section == 'implementation'):
                result.append((graph, d, 100, 'unit scope'))
        return result

    def row(self, graph, decl, rank, reason):
        selection = decl.get('selection')
        if not selection:
            return None
        content = []
        try:
            for s in decl['spans']:
                value = self.text(s['fileName']).encode('utf-16-le')
                if s['endOffset'] * 2 > len(value):
                    return None
                content.append(value[s['startOffset'] * 2:s['endOffset'] * 2].decode('utf-16-le'))
        except (OSError, UnicodeError):
            return None
        candidate = dict(declarationId=decl['id'], scopeId=decl['scopeId'], reason=reason,
                         rank=rank, unitName=graph['unitName'], sourceOwner=graph['owner'],
                         configurationFingerprint=graph['configurationKey'], database=graph['database'], approximate=True)
        kind = decl['kind']
        if decl['memberScopeId'] >= 0 and graph['scopes'][decl['memberScopeId']]['kind'] == 'type' and kind not in ('class', 'interface', 'record'):
            kind = 'type'
        return dict(name=decl['name'], full_name=decl['qualifiedName'], type=kind,
                    file_path=selection['fileName'], start_line=selection['start']['line'] + 1,
                    content='\n'.join(content), parent_class='', is_declaration=not decl['isImplementation'],
                    source_spans=json.dumps(dict(kind='derived', segments=decl['spans'])),
                    selection_span=json.dumps(selection), owner_file_path=graph['owner'], scope_candidate=candidate)

    def candidates(self, name, path, position, text):
        receiver = qualifier(text, position)
        if receiver is None:
            return None  # Complex expression: do not apply unqualified lexical rules.
        contexts = []
        for database in self.indexes.databases('all'):
            try:
                owners = self.indexes.select(database,
                    'SELECT DISTINCT owner_file_path FROM scope_graph_files WHERE file_path = ? COLLATE NOCASE',
                    [str(path)])
            except sqlite3.Error:
                continue
            unique_owners = list({r['owner_file_path'] for r in owners})
            for start in range(0, len(unique_owners), 200):
                contexts.extend(self.load(database, owners=unique_owners[start:start + 200]))
        if not contexts:
            return None
        # Prefer the active project graph over another cache of the same owner.
        contexts = list({g['owner'].casefold(): g for g in reversed(contexts)}.values())
        output, seen, known_hidden, incomplete_imports = [], set(), False, False
        for graph in contexts:
            if not graph['complete']:
                continue
            active = [s['id'] for s in graph['scopes'] if any(contains(v, path, position) for v in s['spans'])]
            parents = {graph['scopes'][i]['parentId'] for i in active}
            leaves = [i for i in active if i not in parents]
            for scope in leaves:
                section = graph['scopes'][scope]['section']
                all_imported = [g for g in self.imported(graph, 'implementation')
                                if g['configurationKey'] in ('', graph['configurationKey'])]
                visible_names = {n.casefold() for n in self.imports(graph, section)}
                imported = [g for g in all_imported if g['unitName'].casefold() in visible_names]
                missing_imports = visible_names - {g['unitName'].casefold() for g in imported}
                incomplete_imports |= bool(missing_imports)
                graphs = [graph] + imported
                known_hidden |= any(d['name'].casefold() == name.casefold() for g in [graph] + all_imported for d in g['declarations'])
                chain = self.chain(graph, scope)
                owner_types = [graph['scopes'][i]['ownerTypeName'] for i in chain
                               if graph['scopes'][i]['ownerTypeName']]
                owner_types += [graph['scopes'][i]['name'] for i in chain if graph['scopes'][i]['kind'] == 'type']
                owner_targets = [t for owner in owner_types for t in self.named_types(graphs, owner)]
                strict_types = {(g['owner'].casefold(), d['id']) for g, d in owner_targets}
                matches = []
                if receiver:
                    unit_graphs = [g for g in graphs if base_type(g['unitName']) == receiver.casefold()]
                    matches.extend((g, d, 0, 'qualified unit import') for g in unit_graphs for d in g['declarations']
                        if self.top_level(g, d) and d['name'].casefold() == name.casefold() and
                        (g is graph or d['section'] == 'interface'))
                    types = self.named_types(graphs, receiver)
                    if receiver.casefold() == 'self':
                        types = [t for owner in owner_types for t in self.named_types(graphs, owner)]
                    else:
                        values = self.lexical(graph, scope, receiver, path, position)
                        if values:
                            best = min(v[2] for v in values)
                            types += [t for _, d, rank, _ in values if rank == best
                                      for t in self.named_types(graphs, d['typeName'])]
                    matches += self.members(graphs, types, name, graph['owner'], receiver.casefold() == 'self', strict_types=strict_types)
                else:
                    matches = self.lexical(graph, scope, name, path, position)
                    member_matches = self.members(graphs,
                        owner_targets, name, graph['owner'], True, strict_types=strict_types)
                    matches += [(g, d, 50 + rank, reason) for g, d, rank, reason in member_matches]
                    if not matches and not missing_imports:
                        matches = [(g, d, 200 + rank, 'direct unit import') for rank, g in enumerate(imported)
                                   for d in g['declarations'] if self.top_level(g, d) and
                                   d['section'] == 'interface' and d['name'].casefold() == name.casefold()]
                # Keep all imported ambiguities and overloads; nearest lexical declarations shadow outer names.
                if matches and not all(reason == 'direct unit import' for _, _, _, reason in matches):
                    best = min(v[2] for v in matches)
                    matches = [v for v in matches if v[2] == best]
                for g, d, rank, reason in sorted(matches, key=lambda v: (v[2], v[0]['owner'].casefold(), v[1]['id'])):
                    key = (g['database'], g['owner'].casefold(), d['id'])
                    if key not in seen:
                        row = self.row(g, d, rank, reason)
                        if row:
                            output.append(row); seen.add(key)
        # Missing imported/legacy graphs must not turn an unresolved name into a false negative.
        return output if output or (known_hidden and not incomplete_imports) else None
