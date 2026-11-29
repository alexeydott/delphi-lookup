# Scope-aware indexed navigation

The hybrid LSP/MCP engine uses the optional
[DelphiAST scope/import graph](../DelphiAST/SCOPE-GRAPH.md) to narrow indexed
candidates at the original UTF-16 use site. Native DelphiLSP remains the primary
semantic backend. Compiler requests still run at the original use site, with
project-file-only candidate prefetching and the selected IDE/project context.

## Index storage and refresh

Index format **5** stores one `scope_graph` JSON snapshot on each unit record.
`scope_graph_files` maps physical sources/includes to parsing owners, so include
navigation can preserve multiple owner contexts. Owner updates replace these
mappings; deleting a unit removes them. Older databases migrate on indexing and
invalidate content hashes to rebuild the derived snapshots.

Graphs preserve declarations missing from flat chunks, such as parameters and
fields. Different declarations retain separate graph-local IDs even when a flat
index's name/line uniqueness would collapse them. Graph metadata is derived data;
no changes to project sources or parser binary format are required.

Each graph carries the indexing configuration fingerprint and hashes of decoded
source snapshots, including includes. The engine checks them against current
saved/unsaved text before applying graph rules. Partial, stale, malformed,
legacy or mismatched-context graphs are skipped. Reindex saved changes to restore
scope-aware candidates. Unsaved edits are still synchronized with native DelphiLSP.

## Candidate selection

The model handles lexical shadowing by parameters and locals, nested routines,
block lifetime, separate interface/implementation imports, explicit member
visibility, simple unit/type/value receivers and available alias/ancestor edges.
Overloads and imported ambiguities remain separate candidates. Uses order ranks
imported candidates without claiming to resolve their compiler binding.
Repeated include contexts retain each source owner rather than selecting one
arbitrarily. Unsupported expressions and unavailable graph dependencies retain
the existing approximate flat-index fallback.

Definition/declaration locations and hover results can include an additive
`scopeCandidate` object containing `declarationId`, `scopeId`, `reason`, `rank`,
`unitName`, `sourceOwner`, `configurationFingerprint`, `database` and
`approximate: true`. IDs belong to that snapshot. The ordinary MCP response still
reports `backend: index` and `approximate: true`. Global identifier search remains
an enumeration of index candidates; it is not filtered using an invented use site.

## Large projects and limits

Queries load the current owner's graph and direct imported-unit graphs rather
than parsing the whole project. A per-session LRU reuses decoded immutable
metadata by database revision, accounting at most 64 MiB of serialized graph
payload; decoded object overhead and per-query working data are additional.
Source buffers remain request-local. No process-global interning or AST cache
couples independent projects. An active project graph takes priority over another
cache of the same owner, and bound imports from another configuration are skipped.

This model does not supply semantic rename, complete reference resolution,
overload selection, generic inference, helper/`with` semantics or all access rules.
Available type-name and ancestor edges are candidates, and unsupported/legacy
fallbacks may be broader. References retain their existing lexical-candidate
behavior. The compiled standalone index LSP keeps its flat behavior; scope-aware
selection is provided by `--hybrid` and the shared MCP engine.
