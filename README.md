# delphi-lookup - Fast Pascal Code Search for AI Agents

[![License: MIT + Commons Clause](https://img.shields.io/badge/License-MIT%20%2B%20Commons%20Clause-yellow.svg)](LICENSE)
[![Platform: Windows x64](https://img.shields.io/badge/Platform-Windows%20x64-blue.svg)]()
[![Delphi: 12+](https://img.shields.io/badge/Delphi-12%2B-red.svg)]()

High-performance source code search and navigation system for Pascal codebases, designed for AI coding agents like Claude Code.

Includes a **hybrid LSP server** for Delphi code navigation and identifier search, plus an **MCP adapter for Codex, Claude Code and other agents**. Native DelphiLSP resolves compiler semantics; delphi-lookup supplies project and shared-library index candidates.


Optional [AST scope/import graphs](docs/SCOPE-GRAPH.md) preserve declaration identity, lexical scopes,
sections, visibility and available type/ancestor edges. The hybrid LSP/MCP engine
uses fresh graph snapshots to narrow and explain indexed candidates at the use site.

Incremental indexing retains complete folder totals, tracks include declarations through their owning input, and finalizes deletion-only updates with cache invalidation.

An explicit `--all-sources` scan includes normally excluded PAS inputs while
retaining manifest and link boundaries. Streaming full passes can export
anonymous phase counters with `--metrics-file`; see [local profiling](docs/MEMORY.md#full-source-inventory-and-phase-counters).

Select additional Pascal inputs with `--extensions pas,inc,dpr,dpk,lpr,pp`.
Programs, libraries and packages have module declarations and matching LSP kinds;
unsupported dialects and include fragments remain searchable through explicit
full-text fallbacks. Hidden, backup and generated copies are excluded by default.
Curated selection requires generation evidence in a binding/implementation header;
handwritten `_impl.pas` and `_tlb.pas` files are retained and SHA-256 deduplicated.

Native fragment recovery extracts standalone interface/implementation declarations
and statements without synthetic module names or shifted UTF-16 source ranges.
Selected project defines and include paths remain in effect. Diagnostics distinguish
successfully parsed fragments without indexable symbols from parsing failures;
both retain full-text coverage. Invalid identifier tokens and missing operands
produce syntax diagnostics rather than internal AST stack failures.
Early module-header validation avoids building and discarding large fragment ASTs
before recovery. Legal empty control-flow bodies remain supported.
Strict checks also preserve writable string-type casts, namespace-qualified
types and empty immediate anonymous-method calls.
Old-style `object` types retain nested constants/types, class members and distinct
method/property nodes, including declaration names and physical ranges for indexed navigation.
Contextual `sealed` identifiers retain implementation coverage. Empty typed record
initializers have distinct AST nodes; empty grouped expressions remain invalid.
The compiler remains responsible for declared-type compatibility.

Type declarations support aliases that shadow predefined string names, including routine-local declarations.

Long runs of compiler directives are scanned iteratively, preserving full implementation parsing in generated units. Temporary sort comparers have explicit local ownership to prevent accumulation across repeated parses.

[Parser memory ownership and profiling](docs/MEMORY.md) cover bounded per-run string reuse,
released range-tracking scratch data and independent AST/clone lifetimes.

## Features

- **Hybrid LSP + MCP** - Native DelphiLSP navigation, background project indexing, shared-library lookup, unsaved document synchronization, and explicit result provenance
- **Fast CLI Search** - ~75ms end-to-end for identifier lookups (short-circuit on exact match), ~75ms cached
- **Smart Search** - 3-phase cascade: exact NOCASE → prefix → substring, then FTS5 + fuzzy
- **Declaration Priority** - Declarations rank above implementations with `[Decl]` badges
- **Smart Caching** - Content-hash based cache that survives reindexing
- **Incremental Indexing** - Merkle-style change detection; no-change verification in <10ms
- **Parallel Processing** - Multi-threaded AST parsing and folder scanning
- **Category Filtering** - Separate user code, stdlib, third-party
- **Framework Detection** - Multi-tier VCL/FMX/RTL classification (packages, uses clause, path)
- **Scalable** - Streaming source reads and prepared symbol/FTS writes; see the [anonymized validation scale](#performance-and-validation-scale-anonymized)

## CHANGELOG

Implemented parser integrations and their provenance are listed in [UPSTREAM.md](UPSTREAM.md).

### 2026-11-30 — Conditional context and remaining-input repairs

- Add copied, validated HIGH/LOW/SIZEOF result catalogs from the actual source
  compiler; context changes invalidate cached extraction. No layouts are guessed.
- Preserve FPC Int64 arithmetic/bitwise values and Boolean short circuiting; diagnose
  overflow and division by zero. Preserve SETC Boolean types, definition state,
  UNDEF/ClearDefines boundaries and UNDEFINED guards.
- Parse typed-constant linkage, specialized expressions, interleaved routine and
  bracket directives, and MacPas contextual parameter names, ellipses and cblock types.
- Repeat 36 unresolved/partial inputs: 7 full parses, 8 interface recoveries,
  21 explicit fallbacks; 87,623 aggregate AST records, 36 isolated SQLite/FTS checks
  and 45 successful searches. Across the earlier 65 inputs: 36 full, 8 partial,
  21 fallback, 99,382 aggregate records, with no lost earlier full positives.
- Pass 212 headless checks on Delphi Win32/Win64 and Windows FPC. Required
  dependency/private layout context and invalid/foreign/legacy inputs remain
  explicit limits; detailed source data and compiler evidence stay local.
- Refresh older hashes through content format 14; profiler contexts also accept
  verified intrinsic results. The run is focused, not a new full-corpus benchmark.

### 2026-11-29 — FPC source syntax and macros

- Add opt-in source modes, bounded object-like replacement macros and explicit
  compiler include values in standalone schema 2 profiles. Preserve physical
  UTF-16 provenance and invalid selections for generated names.
- Parse generic/specialized and bitpacked types, constref, symbolic operators,
  legacy imports, routine/ABI qualifiers, variable linkage/sections, segmented
  memory syntax, enum values and assembler clobber lists.
- Support mode-aware nested comments, shift expressions and MacPas conditionals;
  repair finalization-only Delphi units.
- Add optional per-run declaration-presence tracking with resolver fallback and
  cleanup of local/parameter/prototype scopes. Unknown semantics remain explicit.
- Keep macro-generated names visible in CLI results even when physical signature
  text lacks the expanded name. No source signature or exact selection is invented.
- Repeat **65** unresolved inputs: **41** now yield **41,403** AST records
  (**29** full parses, **12** interface recoveries); **24** retain full-text fallback.
  All **65** isolated indexes pass SQLite/FTS checks and **118** searches pass.
  **201** headless checks pass on Delphi Win32/Win64 and Windows FPC. Previous
  positive context cases retain their records; default-mode checks lose no positives.
  This focused repeat is not a new full-corpus or performance measurement.
- Content format **13** refreshes older extraction hashes. See
  [profile configuration and limits](docs/INDEX-CONTEXT.md#fpc-source-features).

### 2026-11-29 — Source compiler context

- Preserve exact source compiler defines without adding host or Delphi symbols.
  Standalone schema 2 profiles fingerprint the selected compiler and include paths.
- Evaluate `$IFOPT` using measured positive/negative/non-Boolean states, source
  Boolean switches and PUSH/POP; preserve state through includes and lookahead.
- Supply verified integer conditional constants and explicit external declaration
  facts without treating them as replacement macros or a semantic symbol table.
- Initial context-only check of **76** inputs with individual profiles: **11**
  produce complete ASTs containing **53,921** records. All **76** isolated indexes
  match parser counts and pass SQLite/FTS checks; **32** identifier searches pass.
  At that stage the other **65** were classified by target/include dependencies, compiler
  preprocessing, dialect syntax or invalid input. Private details stay local.
- Content format **12** refreshes conditional extraction. Regenerate older context
  snapshots to obtain measured compiler switches. See [context configuration](docs/INDEX-CONTEXT.md).

### 2026-11-29 — Fork updates


- Repair contextual `Reference` type aliases, ordinary `AnsiString`/`UnicodeString`
  identifier names, object instance `var` sections and `reintroduce` directives.
  Inline ordinal variant-record tags retain their type subtree and name selection.
- Report missing or invalid include names as source diagnostics. Missing includes
  no longer silently disappear from an apparently complete AST; supported interface
  recovery and full-text fallback remain available.
- Add `--index-context` to local AST diagnostics and retain distinct errors from
  recovery attempts, exposing missing fragment/include context without replacing
  the original full-parse diagnostic.
- Keep FPC-host builds compatible with newer comparer signatures, avoid an FPC
  inliner failure, and preserve UTF-8 source/binary metadata on Windows. Compiling
  the library with FPC does not make it a complete FPC-language parser.


- Recover native declaration and statement fragments with physical UTF-16 ranges
  and project context; distinguish parsed fragments without indexable symbols.
- Parse exported class methods and validate identifiers/missing operands while
  preserving legal empty statements and lookahead progress.
- Traverse scope graphs and symbol extraction iteratively for long expression
  chains, preserving lexical order and include provenance.
- Reject absent module headers before building fragment trees; release completed
  source markers and transfer typed constant subtrees without temporary deep copies.
- Refresh older index hashes through content format 12. See [coverage diagnostics](docs/AST-COVERAGE.md).

#### Performance and validation scale (anonymized)

- The expanded **2026-11-29** parser/extraction audit covers **72,304 unique inputs**,
  **1,948,960,099 raw bytes (approximately 1.95 GB)** across `.pas`, `.inc`, `.dpr`,
  `.dpk`, `.lpr` and `.pp`. Selection excludes hidden entries, backups, confirmed
  generated copies and exact SHA-256 duplicates, while retaining distinct library
  versions and platform subtrees. Handwritten binding/implementation filenames
  alone do not trigger exclusion. Reached include contents can add parsing work.
  The selected count includes **35,156 `.pas` files** after deduplication.
  The complete audit has no process crashes, audit timeouts or internal
  stack/assertion diagnostics. This mixed corpus includes unsupported dialects,
  context-dependent fragments and invalid fixtures; see [coverage interpretation](docs/AST-COVERAGE.md).
  The preceding full-corpus audit yielded indexable AST declarations/references for **52,025**
  inputs. The previous, more permissive include policy yielded **56,325**:
  **15** inputs now gain symbols, while **4,315** lose apparently complete or
  recovered extraction because required includes cannot be resolved. This is an
  explicit context diagnostic, not a claim that those files are invalid. Full-text
  fallback retains them; complete extraction requires the real include context.
  Of a separately reviewed **774** unresolved inputs, **14** now yield AST symbols
  (**13** full parses and **1** interface recovery). The other **760** are classified
  as dialect syntax, required context, negative fixtures or incomplete/foreign input.
  Their isolated index retains **2,159** AST records and **760** full-text fallbacks;
  database/FTS integrity and **30** identifier searches were verified. These are
  extraction counts, not complete compiler or semantic compatibility claims.
- An independent anonymous **100,000-element typed-constant** example reduced
  parser/extraction peak working set from approximately **135 MB to 89 MB (34%)**
  and sampled private bytes from **128 MB to 83 MB (36%)**, with comparable run
  time. Builds alternate in fresh processes, with one warm-up per build and
  medians of three measured runs, sampled every 10 ms. Completed source markers
  and temporary typed-constant copies account for the removed allocations.
- The earlier PAS-only inventory used for the staged measurements below contains
  **38,076 regular `.pas` files (approximately 1.6 GB)** before filtering,
  without following symbolic links or directory junctions. The timed full and
  unchanged incremental passes used a **filtered subset of 23,742 `.pas` files
  (approximately 1.0 GB)** after backup/build exclusions, generated-file filtering,
  exact-content deduplication and library-version selection. Both sizes describe
  raw `.pas` bytes and exclude separate include files. The measurements below
  refer to the selected subset, using Windows x64 Release and FTS5 without
  embeddings; the input count includes unsupported dialects and invalid fixtures.
- In a staged full-run comparison, the maximum OS working-set peak decreased by
  approximately **54%**, the maximum sampled private-byte peak by **62%**, total
  measured indexer run time by **18%**, and logical process write volume by **16%**. This
  comparison also increased the buffer from 500 to 5,000 records; cache state and
  overlapping background work differed. These figures describe the combined
  setup. Validation and post-run fallback maintenance are outside the timed phase.
- A separate writer-only benchmark on **20,000 identical anonymous records**
  reduced CPU time by approximately **87% (about 7.6 times)** after prepared
  command reuse and direct row-ID retrieval. Output records and FTS consistency were checked. Repeated-parser
  checks also confirmed that temporary comparer allocations no longer accumulate.
- These measurements cover DelphiAST and the indexer. Native DelphiLSP has a
  separate compiler model and memory budget. Corpus paths, identifiers, configurations
  and per-codebase reports remain private and excluded from version control.

#### Added

- Exhaustive opt-in source scanning and anonymous full-pass phase counters for
  profiling parser, buffer transfer, SQL writes and checkpoint costs separately.
- Configurable Pascal source suffixes for full/incremental CLI indexing and the
  curated updater, with program/library/package declarations and LSP kinds.
- Bounded per-run parser string reuse and local memory profiling, with independent
  AST/clone ownership and released range-tracking scratch allocations.
- Optional portable AST scope/import graphs and scope-aware hybrid LSP/MCP
  candidate selection, with explicit ambiguity, configuration and source provenance.
- Physical AST source spans and name selections, including ordered include-file
  segments and UTF-16 positions. Index and LSP results retain exact ranges and
  the source owner of declarations produced by includes. See
  [source-range metadata](docs/SOURCE-RANGES.md) for storage and navigation behavior.
- Hybrid LSP navigation combining project and shared-library index candidates
  with the selected IDE's native DelphiLSP. Compiler navigation runs at the
  original use site, and results identify their backend and approximation status.
- A standard stdio MCP adapter built with the official Python SDK and a versioned
  API contract. Agents can connect to a project, search identifiers, navigate,
  synchronize unsaved documents, inspect status and refresh the project index.
- One immutable IDE/project context throughout background indexing, including
  compiler-derived defines, target platform and ordered include/search/browsing
  paths. Context and include changes invalidate derived index data.
- Separate project/worktree indexes with background updates, a read-only shared
  library database, writer locking and atomic publication of completed snapshots.
- Configurable DelphiLSP recovery after process exits, transport failures,
  request timeouts and idle hangs. Recovery preserves the selected IDE and project
  configuration, replays the latest unsaved buffers and observes a total session
  attempt budget. Concurrent failures share one replacement process.

#### Changed

- Linear-time, order-preserving chunk transfers for large units and incremental
  merges. Unparsed and empty inputs retain owner-tracked, non-declaration `file`
  records for full-text search, including incremental replacement and deletion.
- Stop reparsing successfully parsed packages for alternate platform/recovery
  passes. Default source selection rejects hidden/dot entries and backup files.
- Release extraction scratch snapshots before SQL writes and the next source
  read, while returned chunks retain independent content and range metadata.
- Full folder refreshes remove stale owners within literal folder boundaries,
  including empty selections. Manifest refreshes preserve unselected owners and
  complete folder statistics.
- Source writes preserve trailing whitespace and empty text. Legacy FTS5-only
  indexing keeps parsed input objects through filtering, releases source owners
  on exit and avoids embedding requests when no endpoint is configured.
- Expanded AST indexing to include implementation declarations, resource strings,
  include files and compiler defines. Interface declarations remain available
  when implementation parsing fails; sources without extracted AST symbols retain
  full-text search coverage. Declaration fragments can be recovered from templates.
- Replaced the bundled DelphiAST tree with a pinned submodule of the maintained
  [DelphiAST fork](https://github.com/alexeydott/DelphiAST). Incorporated parser
  fixes for directives, numeric literals and diagnostics, and preserved source
  filenames when parsing streams and include directives at the start of a file.
- Updated DelphiAST with explicit target compiler/RTL context, strong-alias
  metadata, parsing through implementation uses, lexer/AST extension hooks and
  portable project dependency indexing. See the parser's
  [community integration notes](https://github.com/alexeydott/DelphiAST/blob/master/UPSTREAM.md#additional-community-integrations)
  for source attribution and compatibility details.
- Improved source selection and index maintenance with explicit file manifests,
  backup/build exclusions, nested-root and exact-content deduplication, library
  version precedence and removal of stale records from refreshed source sets.
- Added build and installation scripts with executable/library backups, agent
  integration installers and setup guides for Claude Code and Codex/ChatGPT
  Desktop on a local Codex host. Updated the README, English agent instructions
  and MCP contract documentation.

#### Fixed

- Legacy database migration maps source ranges, include owners and scope graphs
  by column name, preserving existing rows and IDs.
- Forced refreshes replace previous file snapshots, removing stale declarations.
  Include records owned by other sources survive a physical-file refresh.
- Same-line overloads, implementations and local declarations retain separate
  rows and source selections instead of overwriting each other.
- Reused AST batch processors clear attempt-local references without freeing
  their state before the processor is destroyed.
- Full hybrid indexing reads and releases one source file at a time, avoiding
  workspace-wide decoded-text retention and repeated path-to-object searches.
- Symbol and FTS writes reuse prepared commands per writer connection. Generated
  IDs are obtained before dependent writes, and checkpoint result sets are closed.
- Manifest-backed scans prune unselected directories and skip directory links.
  Source roots are loaded from private configuration instead of bundled paths.
- Conditional `SizeOf` expressions use built-in type sizes for the selected
  target. Recursive includes are bounded, and recovery without conditionals
  rejects repeated includes that would multiply guarded declarations.
- Include-derived records are refreshed by their owning source module. Shared
  includes retain separate owners, and cross-file declarations retain physical
  segments instead of combining coordinates from different files.
- Rapid source edits are detected using subsecond timestamps and file sizes
  before incremental content checks. Context-bound databases reject unbound
  writers and invalidate derived data after target, define, path or include changes.
- Cross-unit navigation to unsaved declarations after a native restart. Replayed
  buffers are processed by the compiler model before the replacement is reported
  connected, so clients do not need extra requests to the declaration module.
- Compiler-model preparation for changed buffers is cached per native process
  and document version, shared by concurrent requests and bounded by one timeout
  for the whole batch. Closing and reopening a document invalidates preparation,
  and equivalent document URIs share native state.
- LSP framing, UTF-8 payload handling, UTF-16 position reporting, request IDs,
  malformed-request handling and session shutdown. Unsupported semantic operations
  are reported explicitly, and indexed fallbacks remain distinguishable from
  native compiler results.

## Hybrid LSP server and agent tools

The fork combines two navigation paths:

1. **Find candidate files in the index.** Search the current project/worktree first,
   then the shared RTL/VCL/FMX and library database. Results are bounded and favor
   declarations. `workspace/symbol` accepts an empty query for enumeration.
2. **Resolve the original use site with DelphiLSP.** The server opens candidate
   documents explicitly included in the IDE project, then asks the selected IDE's native DelphiLSP about the
   original file and UTF-16 cursor position. An indexed name match alone never
   establishes which overload or identically named declaration is actually used.
3. **Use an explicit fallback when needed.** If native navigation is unavailable
   or returns no answer, definition/hover/document symbols can use the index.
   MCP navigation labels each result `native` or `index` and includes an
   `approximate` flag. Native errors and background index progress remain visible.

### Select the matching IDE and project

```powershell
$lookupHome = 'D:\Embarcadero RAD Studio\23.0\tools\delphi-lookup'
& "$lookupHome\delphi-lsp-server.exe" --hybrid `
  --delphi-root 'D:\Embarcadero RAD Studio\23.0' `
  --settings 'D:\Projects\MyApp\MyApp.delphilsp.json' `
  --database "$lookupHome\delphi_symbols.db"
```

The last command is an **LSP stdio endpoint**, not an interactive console. The
client supplies `rootUri`/`workspaceFolders` during initialization. With exactly
one `.delphilsp.json` at the workspace root, `--settings` can be omitted. Missing
or ambiguous settings disable native navigation with an explicit diagnostic;
indexed search continues. `--index-only` deliberately disables native navigation.
The executable without `--hybrid` retains its standalone indexed LSP mode.
Hybrid mode requires Windows and Python 3.11+; set `DELPHI_LOOKUP_PYTHON` to an
absolute Python executable to avoid relying on PATH.

Use the `.delphilsp.json` generated by the **selected IDE for the actual project,
platform and configuration**. Keep its `dllname`, `dccOptions`, defines, unit/DCU
and include paths, `projectFiles` and `browsingPaths`. The server validates the
native executable and compiler DLL against `--delphi-root`, runs that IDE's
`bin\rsvars.bat` in a child environment, and never changes the application's or
system's PATH. Project browsing paths are preserved; the workspace and the
selected IDE's RTL/VCL/FMX source directories are added for browsing. Foreign IDE
source/DCU paths are rejected rather than silently mixed with the selected IDE.
`--native-lsp` (or MCP `native_lsp`) can select another executable **inside that
same installation**. A large Win64 model can use its `bin64\DelphiLSP.exe` with
a matching compiler DLL; executable/DLL architecture and target DCU paths are
validated before starting the native process.

Run separate sessions for different IDE projects or compiler installations. A
native session has one compiler project model; indexing several workspace folders
is supported, but native navigation requires a single project workspace. The
server does not choose an arbitrary DelphiLSP.exe found on PATH.

### Native crash and hang recovery

Native DelphiLSP is supervised independently of index search. A process exit,
transport failure, request timeout or failed idle health check can restart it.
Recovery reuses the **same validated IDE executable, rsvars environment and
project configuration** and replays open documents, including unsaved text and
changes received during recovery. Concurrent failures share one replacement
process. Cancelling a query does not cancel backend recovery.

After replay, the server also waits for DelphiLSP to process each open buffer
before reporting the replacement as connected. This keeps the first cross-unit
navigation request usable even for declarations that exist only in unsaved text.
The same preparation runs for changed buffer versions before navigation; it is
shared by concurrent requests and cached per native process and document version.
The entire preparation phase is bounded by `native_timeout`, and a timeout uses
the same restart budget. Clients do not need extra declaration-module requests.

| Setting | CLI option | Default |
| --- | --- | --- |
| Total restart attempts per session | `--native-restart-attempts` | `3` |
| Native response/health timeout in seconds | `--native-timeout` | `20` |
| Idle health-check interval in seconds | `--native-health-interval` | `30` |

A failed native startup handshake is retried in the background after frontend
initialization. Additional native capabilities are negotiated during initial
LSP initialization; reconnect if a late recovery needs to expose additional
editor features.

The attempt budget is total for the session; successful requests do not reset
it. Use `0` attempts to disable restarts, or a health interval of `0` to disable
idle heartbeat checks while retaining crash/request-timeout recovery. A hang
means no response within the configured timeout; use a longer timeout for a
compiler model that legitimately takes longer to answer. Restarts use bounded
backoff. When the budget is exhausted, indexed navigation remains available;
`delphi_status` / `delphi/indexStatus` reports attempts used, remaining attempts,
state and the last failure. Reconnect to reset the session budget. Invalid IDE
or project configuration is reported rather than repeatedly retried.

MCP `delphi_connect` accepts `native_restart_attempts`, `native_timeout` and
`native_health_interval` with the same defaults. The Claude LSP installer exposes
`-NativeRestartAttempts`, `-NativeTimeout` and `-NativeHealthInterval`. The Codex
installer sets a 300-second tool timeout for this MCP entry to allow default
recovery; increase the client's timeout if configuring a larger recovery budget.

### Large projects and index lifetime

Each workspace gets a stable, separate database outside Git:
`%LOCALAPPDATA%\delphi-lookup\lsp-<workspace-hash>\symbols.db`. The shared database
is read-only to the LSP. Project indexing runs in a debounced background worker on
initialization, saves and watched-file notifications. Queries use the previous
published snapshot while a new snapshot is being built. A per-workspace writer
lock prevents concurrent index updates; successful snapshots pass SQLite and
FTS5 integrity checks before publication. Build/backup directories are excluded.

Use `delphi_reindex` (MCP) or `delphi/reindex` (LSP) after external edits, generated
files, include changes or a branch switch. Regenerate IDE settings and reconnect
after changing project defines, target platform or search paths.
Clients that do not send watched-file notifications need this explicit refresh.
`--no-index-project` disables automatic project indexing; `--state-home` relocates
project index state outside the checkout. `delphi_status` reports readiness/errors.

### Codex, ChatGPT Desktop and Claude Code through MCP

For Codex and ChatGPT Desktop on the same local Codex host:

```powershell
powershell -ExecutionPolicy Bypass -File codex-chatgpt\install.ps1
```

This builds/installs the tools and registers a standard stdio MCP server.
See [Codex / ChatGPT Desktop setup](codex-chatgpt/SETUP.md) for automatic and
manual installation, activation in each client, and the
[stable MCP tool contract](codex-chatgpt/MCP-CONTRACT.md).
The official MCP Python SDK handles discovery, schemas, structured results and
cancellation. The MCP tools call the shared engine directly; native DelphiLSP
runs behind that engine. There is no local LSP launcher roundtrip in the MCP path.
The status API is versioned (`apiVersion: "2.0"`).

To register the same MCP tools with Claude Code:

```powershell
powershell -ExecutionPolicy Bypass -File Tools\install-agent-integrations.ps1 -ClaudeMcp
```

The installer creates an isolated `.venv-mcp` in the installation, installs the
[MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk), backs up
existing client configuration, and uses `codex mcp add` / `claude mcp add`.
Restart the client after registration. Codex supports this stdio MCP configuration
in both its CLI and desktop app; see [OpenAI's MCP setup](https://developers.openai.com/codex/mcp/).
Other MCP clients can launch `.venv-mcp\Scripts\python.exe` with
`LSP\mcp_bridge.py --lookup-home <installation>`.

| MCP tool | Purpose |
| --- | --- |
| `delphi_connect` | Select `workspace`, `delphi_root`, and optional `settings_file`; return actual native/index status |
| `delphi_search` | Find identifiers in `scope: project`, `index`, or `all`; choose a result `limit` |
| `delphi_navigation` | Definition, declaration, implementation, type definition, hover, references, document symbols, completion or signature help; return backend/provenance |
| `delphi_open_document` | Synchronize disk source or an explicit unsaved buffer without writing a source file |
| `delphi_status` | Inspect the selected IDE, native capabilities and background index progress |
| `delphi_reindex` | Refresh isolated project indexes and include dependencies; optional `force` rebuild |

Recommended agent sequence: call `delphi_connect` with the correct IDE/project
settings, check `delphi_status`, search with `delphi_search`, synchronize any
unsaved text, and request navigation at the **original reference location**.
MCP and LSP positions are zero-based UTF-16 offsets, not byte offsets.

Project indexing, including `index_only`, requires the selected IDE/project
settings (explicitly or as the sole `.delphilsp.json` in the workspace). Every
parser receives one immutable target context. Include changes invalidate the
index on refresh; configuration changes require regenerated settings and a
reconnection so indexing and native navigation switch together. See
[selected IDE/project context](docs/INDEX-CONTEXT.md) for status fields,
invalidation behavior and standalone `--index-context` export.

### Claude Code LSP plugin and other LSP clients

Claude Code can use the native LSP tool interface instead of, or alongside, MCP:

```powershell
powershell -ExecutionPolicy Bypass -File claude-code\install-lsp-plugin.ps1 `
  -ServerPath 'D:\Embarcadero RAD Studio\23.0\tools\delphi-lookup\delphi-lsp-server.exe' `
  -DatabasePath 'D:\Embarcadero RAD Studio\23.0\tools\delphi-lookup\delphi_symbols.db' `
  -DelphiRoot 'D:\Embarcadero RAD Studio\23.0'
```

The generated plugin starts `--hybrid` through a Windows command wrapper;
Unicode paths and installation paths containing spaces are passed through
environment variables rather than embedded shell commands. Add `-SettingsFile` when several project
configurations are present and `-Python` to select an absolute Python executable.
See [Claude Code setup](claude-code/SETUP.md). The MCP path is useful when a
client's LSP tool does not expose the workspace search query or custom methods.
Avoid enabling duplicate integrations unnecessarily in a large project: each
session starts its own native compiler model, although project index writers
coordinate through a shared lock for each workspace/context database.

Any LSP stdio client can launch the executable with `--hybrid`. Standard methods
include definition, hover, document symbols, references and workspace symbols;
additional native navigation/completion capabilities are exposed only when the
selected DelphiLSP advertises them. Extension methods `delphi/searchIdentifiers`
(`query`, `scope`, `limit`), `delphi/indexStatus`, `delphi/reindex` and
`delphi/navigation` are available to clients that support custom requests.
Equivalent execute commands are `delphi.lookup.search`, `delphi.lookup.status`
and `delphi.lookup.reindex`.

### Limits of indexed navigation

- The index stores declarations and source fragments, not the compiler's type and
  scope model. Same-name matches can include unrelated symbols; overload, generic,
  inheritance and conditional-compilation resolution needs native DelphiLSP.
  Project indexing uses the selected IDE/project conditional context. Syntax
  recovery remains within that context; it does not enable inactive branches or
  substitute another platform. Compiler-switch conditions (`$IFOPT`) and semantic
  declaration visibility still have parser limitations. Native navigation is
  attempted when candidate search returns nothing.
- Saved project files are indexed asynchronously. Until a refresh completes,
  locations and signatures can be stale. Unsaved source is synchronized to native
  DelphiLSP, but new unsaved declarations are not added to the persisted index.
- When the native server lacks references support, fallback references are
  **lexical Pascal identifier occurrences**, excluding strings/comments. They do
  not prove semantic binding. Candidate files and returned results are bounded;
  this is not an exhaustive project-wide semantic reference analysis.
- Native completion, signature help, implementation and type-definition support
  depend on the selected DelphiLSP's advertised capabilities. Unsupported methods
  return an explicit error; a protocol handshake alone does not prove readiness.
- Browsing source paths supplement the compiler model; they do not repair wrong
  project defines, search paths or missing dependencies. Regenerate the IDE's
  project configuration after changing platform or build settings.

### Build and verification

```powershell
git clone --recurse-submodules https://github.com/alexeydott/delphi-lookup.git
cd delphi-lookup
powershell -ExecutionPolicy Bypass -File Tools\build-local.ps1
python Tests\test-tools-smoke.py
python Tests\test-lsp-contract.py
python Tests\test-lsp-transport.py
python Tests\test-lsp-restart.py
python Tests\test-lsp-model-sync.py
# Run the MCP test with the interpreter containing the MCP SDK:
& 'D:\Embarcadero RAD Studio\23.0\tools\delphi-lookup\.venv-mcp\Scripts\python.exe' Tests\test-lsp-mcp.py
```

`Tools\build-local.ps1` builds all three Win64 Release utilities and the AST audit
helper with Delphi 23.0 by default. Override `-DelphiRoot` / `-InstallDir` as needed;
`-Install` backs up installed binaries and does not replace any symbol database.
DelphiAST is a pinned submodule of
[alexeydott/DelphiAST](https://github.com/alexeydott/DelphiAST).

## Quick Start

### Installation

1. Download the latest release or build from source
2. Ensure `sqlite3.dll` is in the `bin/` folder (included)

### Basic Usage

```bash
# 1. Build index from your Pascal source
delphi-indexer.exe "C:\Projects\MyDelphiApp\src" --category user

# 2. Search code
delphi-lookup.exe "TStringList" -n 5

# 3. List indexed folders
delphi-indexer.exe --list-folders
```

## Documentation

**For using the tools:**
- **[USER-GUIDE.md](USER-GUIDE.md)** - Complete usage guide, all options, examples
- **[AGENTS.md](AGENTS.md)** - AI agent reference (configuration, architecture, code patterns)

**For maintaining/extending:**
- **[TECHNICAL-GUIDE.md](TECHNICAL-GUIDE.md)** - Architecture, troubleshooting, extending
- **[DATABASE-SCHEMA.md](DATABASE-SCHEMA.md)** - Database schema reference
- **[QUERY-ANALYTICS.md](QUERY-ANALYTICS.md)** - SQL queries for usage analysis
- **[TESTS.md](TESTS.md)** - Testing guide and test suite
- **[CHANGELOG.md](CHANGELOG.md)** - Version history

## Architecture

```
Pascal Source Files → delphi-indexer → SQLite Database (FTS5)
                                                 ↓
                                    ┌─── delphi-lookup ──→ CLI Results
                                    └─── delphi-lsp-server ──→ Claude Code LSP
```

**Components:**
- **delphi-indexer** - Indexes Pascal code with AST parsing (parallel, incremental)
- **delphi-lookup** - Fast identifier lookup with short-circuit + hybrid search (fuzzy + FTS5) with caching
- **delphi-lsp-server** - Language Server Protocol server for Claude Code (definition, hover, references, symbols)
- **Database** - SQLite with WAL mode, FTS5 full-text search, optional vector embeddings

## System Requirements

**Platform**: Windows x64

**Runtime Dependencies:**
- `sqlite3.dll` (FTS5-enabled, included)
- `vec0.dll` (sqlite-vec extension, included)

> **Note:** Vector embedding support (via Ollama) is included but not recommended for AI agent workflows. FTS5-only is the default and recommended mode — agents iterate fast and achieve similar quality with multiple searches while being 17x faster. See CLAUDE.md / AGENTS.md for details.

**Compilation Dependencies** (Delphi):
- mORMot 2
- FireDAC (included with RAD Studio)
- DelphiAST (included)

## Performance

End-to-end wall-clock time (exe startup + DB connection + search + formatting):

| Operation | End-to-end | Internal search | Details |
|-----------|-----------|----------------|---------|
| **Identifier lookup (cold)** | ~75ms | ~12ms | Exact name match with short-circuit |
| **Identifier lookup (cached)** | ~75ms | ~10ms | From query_cache |
| **Full search (cold)** | ~1.0-1.7s | ~950-1700ms | FTS5 + fuzzy (no short-circuit) |
| **No-change reindex** | ~10ms | — | Merkle-style detection |
| **Indexing** | ~43 chunks/sec | — | Parallel AST parsing |

> Exe startup overhead is ~65ms (process creation + DB connection + FTS5 detection). 83% of production queries are single-word Pascal identifiers that hit the short-circuit path.

**Scalability**: Tested with 672K+ symbols, 3.2GB database

## Examples

```bash
# Basic usage
delphi-lookup.exe "TStringList" -n 5

# Search user code only
delphi-lookup.exe "TCustomForm" --category user

# Boost user code in results
delphi-lookup.exe "TForm" --prefer user -n 10

# Filter by framework
delphi-lookup.exe "TButton" --framework VCL -n 5

# Full-text search
delphi-lookup.exe "JSON serialization" -n 5

# Find constants
delphi-lookup.exe "MAX_BUFFER" --symbol const

# Indexing
delphi-indexer.exe "C:\Projects\MyLib" --category user
delphi-indexer.exe "C:\Projects\MyLib" --force        # Full reindex
delphi-indexer.exe --list-folders                      # Show indexed folders
```

## Output Format

Compact format optimized for AI agent context windows (2-3 lines per result):

```
// Context for query: "CrearQuery"

Found 5 result(s) for "CrearQuery":

1. [Decl] function CrearQuery(const pSQL:string='';const pPrepare:boolean=false):TQueryMAX; overload;
   → TableMax.Query.pas [unit: TableMax.Query] (user, RTL)

2. [Decl] function CrearQuery(const pQuery:string): TDataset; virtual; abstract;
   → gmcSincronizarSQL.Tipos.Origen.pas [unit: gmcSincronizarSQL.Tipos.Origen] (user, RTL)

// Search completed in 12 ms
```

Declarations are tagged with `[Decl]`. Use `--full` for verbose output with code snippets.

## Configuration

### Explicit shared-index refresh

Run `Update-Index.ps1` in the installation directory to rebuild and validate a
working copy of the database. Publication retains the previous database as a
backup. Source directories and categories are editable in private
`local-index/sources.json`; use `-Config` for another list, `-InventoryOnly` to
inspect selection or `-Incremental` for normal change detection. Installation
preserves the source list and database. See [index updates](docs/INDEX-UPDATE.md).

delphi-lookup can be configured via JSON file, environment variables, or command-line parameters.

### Configuration File (recommended)

Copy `delphi-lookup.example.json` to `delphi-lookup.json` and customize:

```json
{
  "database": "delphi_symbols.db",
  "category": "user",
  "num_results": 5
}
```

**Key settings:**
- `database`: SQLite database file path
- `category`: Default source category for indexing
- `num_results`: Default number of search results
- Command-line parameters override config file settings

See CLAUDE.md / AGENTS.md for full configuration reference.

## AI Tool Integration

- **Claude Code** — LSP plugin + skill. See **[claude-code/SETUP.md](claude-code/SETUP.md)**
- **Gemini CLI** — One-shot configuration prompt. See **[gemini/GEMINI_SETUP.md](gemini/GEMINI_SETUP.md)**

## Contributing

Contributions are welcome! See [CONTRIBUTING.md](CONTRIBUTING.md) for guidelines.

## Security

For security considerations and vulnerability reporting, see [SECURITY.md](SECURITY.md).

## Support

**For AI Coding Agents:**
- See [USER-GUIDE.md](USER-GUIDE.md) for complete usage instructions
- See [TECHNICAL-GUIDE.md](TECHNICAL-GUIDE.md) for troubleshooting

**For developers:**
- Check [TESTS.md](TESTS.md) for test suite
- See [DATABASE-SCHEMA.md](DATABASE-SCHEMA.md) for schema details

## License

This project is licensed under the MIT License - see [LICENSE](LICENSE) for details.

Third-party licenses are documented in [THIRD-PARTY-LICENSES.md](THIRD-PARTY-LICENSES.md).

---

**Version**: 1.5.0 (2026-03-13)
**Target**: AI Coding Agents (Claude Code, Cursor, etc.)
**Platform**: Windows x64
