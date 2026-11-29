# MCP tool contract, API 2.x

Transport: standard MCP over local stdio, implemented with the official MCP
Python SDK. The MCP adapter calls the same engine as the LSP frontend directly.
`delphi_status` and `delphi_connect` expose `apiVersion: "2.0"`. Native subprocess
communication uses standard LSP; no agent-client internals are accessed.

Tool names and existing field meanings remain stable within API 2.x. Optional
arguments and result fields can be added. Inputs are described by MCP JSON
schemas, and results use the SDK's structured content. Unsupported operations
and invalid arguments produce explicit tool errors.

| Tool | Main arguments | Result |
| --- | --- | --- |
| `delphi_connect` | Absolute `workspace`, optional `delphi_root`, `settings_file`, `native_lsp`, `index_only`, restart/timeout settings | Session status |
| `delphi_search` | `query`, `scope` (`project`, `index`, `all`), `limit` (1..1000) | Index results plus provenance and status |
| `delphi_navigation` | Absolute `file`, `operation`, zero-based `line` / UTF-16 `character`, optional `include_declaration` | Native/index provenance and operation result |
| `delphi_open_document` | Absolute `file`, optional unsaved `text` | URI, version, `diskWritten: false`, optional native error |
| `delphi_status` | None | IDE, native capabilities, index and recovery status |
| `delphi_reindex` | Optional `force` | Current status; refresh continues asynchronously |

Navigation operations: `definition`, `declaration`, `implementation`,
`typeDefinition`, `hover`, `references`, `documentSymbol`, `completion`,
`signatureHelp`. Results retain the standard LSP JSON shape for that operation
(for example a Location, Location array or LocationLink array for definition).
Native capabilities depend on the selected IDE. Unsupported semantic operations
return an error rather than a fabricated indexed approximation.

## Provenance

Navigation returns:

```json
{
  "backend": "native",
  "approximate": false,
  "result": []
}
```

For an indexed fallback, `backend` is `index` and `approximate` is `true`.
An empty/null operation result still needs to be interpreted with session/index
status. `delphi_search` always returns `backend: "index"`,
`approximate: true`, a `results` array of LSP SymbolInformation records, and the
current `status`. It does not assert compiler binding.

Indexed symbol records may include additive `sourceSpans`, `sourceRangeKind`
and `sourceOwner` fields. Physical segments carry half-open UTF-16 offsets and
zero-based positions; locations select the identifier name. Document symbols use
a complete single-file range when available. Segments crossing includes remain
separate. Missing legacy metadata falls back to line-only positions. See
[source ranges](../docs/SOURCE-RANGES.md). These fields do not change API 2.x
or the approximate nature of indexed navigation.

Indexed navigation/hover may additionally include `scopeCandidate`: graph-local
`declarationId` and `scopeId`, candidate `reason`/`rank`, `unitName`, `sourceOwner`,
`configurationFingerprint`, `database` and `approximate: true`. This optional
metadata describes the fresh AST scope/import snapshot used to narrow candidates;
it does not assert binding or change API 2.x. Ambiguities and overloads remain
separate. See [scope-aware navigation](../docs/SCOPE-GRAPH.md).

## Status and session boundaries

Status includes `apiVersion`, the selected IDE/native executable/compiler DLL,
native capabilities, project snapshot states, the shared database path and index
errors. Native `restart` status includes `maxAttempts`, `attemptsUsed`,
`attemptsRemaining`, `state`, `lastReason`, response timeout and health interval.

Project status also exposes optional `target`, `contextFingerprint`,
`contextValid` and `requiresReconnect` fields. Indexing uses the same selected
IDE/project configuration as native navigation, including `index_only` sessions.
An explicit `settings_file` is required when automatic selection is missing or
ambiguous. Include dependencies are refreshed automatically; a changed project
configuration requires regenerated IDE settings and reconnection. After that
change is detected, project search hides the previous index and navigation
returns an explicit reconnection error. Details: [index context](../docs/INDEX-CONTEXT.md).
Additional diagnostic fields may be added without changing existing meanings.

A recovered native process is marked connected after its open-buffer compiler
models have been prepared. No client declaration-module query is required before
navigation. Preparation has one `native_timeout` for the whole document batch;
failures share the existing restart budget. The adapter's navigation deadline is
`max(60, (native_timeout * 3 + 10) * (native_restart_attempts + 1) + 15)` seconds
(295 seconds at defaults), allowing initialization, buffer preparation, the
navigation request, process shutdown and backoff. Configure the MCP client's
tool deadline above that bound.

`delphi_connect` selects one compiler project model. Calling it again closes the
previous session; concurrent calls belonging to the retired session fail rather
than mixing results from two worktrees. Separate MCP sessions can index the same
workspace using a per-workspace writer lock, with read-only shared library access.

Search and navigation do not write project source files. Document synchronization
is in memory. Connect/refresh can write isolated cache databases outside Git and
start owned compiler/indexer processes. Session shutdown closes those processes.
