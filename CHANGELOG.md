# Changelog

All notable changes to delphi-lookup will be documented in this file.

## 2026-11-30 — Conditional context and remaining-input repairs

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

## 2026-11-29 — FPC source syntax and macros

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

## 2026-11-29 — Source compiler context

- Fix `$IFOPT` always selecting false. Probe both signs with the selected compiler,
  distinguish non-Boolean options, and propagate switch state through source
  directives, includes, lookahead and PUSH/POP.
- Add explicit standalone source-compiler profiles without implicit Delphi/host
  symbols, verified integer conditional values and opt-in external declaration facts.
- Validate/fingerprint the explicit compiler and invalidate indexes after profile
  changes; content format 12 refreshes conditional AST extraction.
- Initial context-only check: 76 inputs, 11 complete ASTs, 53,921 AST records and 65 full-text
  fallbacks. All per-profile index counts and SQLite/FTS checks pass, along with
  32 valid identifier searches. Remaining dependencies/preprocessing/dialect/input
  cases are documented privately; only anonymous aggregates are published.

## 2026-11-29 — Fork updates

- Fix contextual `Reference` type aliases, predefined string aliases used as ordinary
  identifiers, object instance `var` sections and object `reintroduce` directives.
- Preserve inline ordinal variant-record discriminator types and name selections.
- Diagnose missing/invalid includes instead of silently omitting them; retain
  supported partial interfaces and full-text fallback when context is incomplete.
- Add selected-context AST diagnostics and distinct recovery-attempt errors so
  a fragment's missing include is visible even when its first error is a module header.
- Restore FPC-host compatibility with newer comparer signatures, avoid an inliner
  compiler failure and preserve UTF-8 source/binary metadata on Windows.
- Review 774 unresolved anonymous inputs: 14 now yield AST symbols (13 full parses,
  one interface recovery); the remaining 760 have explicit context/dialect/input
  classifications. Their isolated index contains 2,159 AST records and 760 file
  fallbacks, with matching owner counts, SQLite/FTS integrity and 30 verified searches.
- Repeat the 72,304-input, approximately 1.95 GB audit: 52,025 inputs yield AST
  symbols. Against the earlier permissive-include baseline, 15 gain extraction
  and 4,315 require unresolved includes rather than silently skipping them.
  Coverage includes partial recovery and does not imply semantic compatibility.

- Preserve full implementation coverage for contextual `sealed` names and typed
  empty record initializers without accepting empty untyped/grouped expressions.
- Index old-style object constants, nested types and class members, with distinct method/property
  AST nodes, declaration names and physical ranges for navigation.
- Expand anonymized validation to 72,304 unique Pascal inputs (approximately
  1.95 GB raw source); retain only aggregate evidence in published documentation.
- In the earlier phase, before strict include validation, increase inputs with
  indexable AST declarations/references from 55,065 to 56,325
  on the selected mixed corpus, preserving explicit diagnostics/full-text fallback
  for symbol-free fragments, unsupported syntax and missing context.
- Reduce parser/extraction memory in a separate anonymous 100,000-element typed
  constant: approximately 34% lower working set and 36% lower sampled private
  bytes, with comparable runtime. These are separate from SQL/native LSP metrics.
- Preserve writable string-type casts and empty immediate anonymous-method calls
  while tightening malformed identifier/expression diagnostics.
- Retain handwritten implementation/binding units during curated selection;
  generated-copy exclusion requires header evidence rather than a filename suffix.
- Report selected input totals, actual PAS counts, per-extension counts and raw
  bytes separately in multi-extension inventories.
- Parse compiler-supported exported class methods without losing their declarations
  or implementation bodies.
- Recover native declaration and statement fragments with original UTF-16 ranges,
  include provenance and the selected project context, without synthetic modules.
- Distinguish parsed fragments without indexable symbols from parser failures while
  retaining owner-tracked full-text coverage for both.
- Preserve native statement-fragment assignment references and physical UTF-16
  name selections without treating them as declarations or using synthetic ranges.
- Reject invalid identifiers and missing expression operands with syntax diagnostics
  instead of internal AST stack errors. Content format 12 refreshes older hashes.
- Diagnose malformed character-code prefixes, empty grouped expressions and
  invalid expression arity; release rejected temporary expression clones.
- Add compact per-file AST diagnostics and explicit context probes to the local
  coverage utility; detailed source diagnostics are opt-in local artifacts.
- Avoid building full fragment trees only to reject their missing module headers;
  preserve valid empty control-flow statements during strict expression checks.
- Release completed parser source markers and transfer large typed-constant
  subtrees without temporary deep copies; retain progress in silent lookahead.
- Traverse scope graphs and index extraction iteratively so long valid expression
  chains cannot exhaust their recursive call stacks. Preserve lexical order,
  declaration identity, scope context and include-file provenance.
- Support selectable `.pas`, `.inc`, `.dpr`, `.dpk`, `.lpr` and `.pp` inputs in
  full/incremental CLI scans and curated updates; default to `.pas`.
- Index program/library/package declarations with matching LSP symbol kinds and
  avoid redundant recovery passes after a successful package parse.
- Exclude hidden/dot entries and backup filenames from default source selection.
- Prune stale owners during complete folder refreshes, including empty results;
  preserve other owners and complete totals during explicit manifest refreshes.
- Add opt-in exhaustive PAS scanning and anonymous full-pass phase counters,
  preserving explicit file manifests and link/reparse boundaries.
- Transfer chunk batches in linear time without changing record order or ownership.
- Release extraction line/include snapshots and temporary declaration maps before
  writing records or reading the next source file.
- Keep unparsed and empty inputs as owner-tracked full-text `file` records across
  full, incremental and legacy indexing. Content format 8 refreshes older hashes.
- Preserve trailing source whitespace and empty text in database writes.
- Fix legacy pre-filtering losing parsed input objects, source-owner cleanup on
  exit, and unnecessary embedding requests in FTS5-only mode.
- Merge hash metadata across schema upgrades so partial tables do not hide modified or deleted sources.
- Keep complete folder statistics after partial updates, track includes through their owning source, and invalidate caches for deletion-only changes.
- Parse local type aliases that shadow predefined string names, preserving implementation extraction in compatibility units.
- Release source-span and project-sort comparers during repeated parsing, including empty and singleton lists.
- Prevent parser stack exhaustion on long compiler-directive runs and retain full implementation extraction.

### Performance and validation scale (anonymized)

- A **2026-11-29** inventory of the source trees used for validation contains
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

### Added

- An installed `Update-Index.ps1` entry point with editable private source lists,
  inventory-only and incremental modes, validated working snapshots and retained
  database backups.
- Bounded exact token/name string reuse per parsing run, with opt-out and admission
  statistics. Managed AST strings remain valid independently of the pool.
- A Windows profiling command for retained AST heap, concurrent parsing peaks,
  clone cost and string payloads, using anonymous or explicitly configured local inputs.
- Optional portable AST scope/import snapshots with declaration identity, lexical
  nesting, visibility, ordered imports and available type/ancestor edges.
- Scope-aware hybrid LSP/MCP candidates with shadowing, import/member filtering,
  ambiguity explanations, configuration provenance and source-freshness checks.
- Physical AST source spans and name selections, including ordered include-file
  segments and UTF-16 positions. Index and LSP results retain exact ranges and
  the source owner of declarations produced by includes.
- One immutable IDE/project context throughout background indexing, including
  compiler-derived defines, target platform and ordered include/search/browsing
  paths. Context and include changes invalidate derived index data.
- Hybrid LSP navigation combining project and shared-library index candidates
  with the selected IDE's native DelphiLSP. Compiler navigation runs at the
  original use site, and results identify their backend and approximation status.
- A standard stdio MCP adapter built with the official Python SDK and a versioned
  API contract. Agents can connect to a project, search identifiers, navigate,
  synchronize unsaved documents, inspect status and refresh the project index.
- Separate project/worktree indexes with background updates, a read-only shared
  library database, writer locking and atomic publication of completed snapshots.
- Configurable DelphiLSP recovery after process exits, transport failures,
  request timeouts and idle hangs. Recovery preserves the selected IDE and project
  configuration, replays the latest unsaved buffers and observes a total session
  attempt budget. Concurrent failures share one replacement process.

### Changed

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

### Fixed

- Legacy schema migration preserves physical ranges, include owners, scope
  snapshots and row IDs through explicit column mapping.
- Conditional `SizeOf` expressions use selected-target built-in type sizes.
- Include nesting is bounded. Recovery with conditional guards disabled rejects
  repeated includes instead of multiplying declarations and scope payloads.
- Nested source roots are collapsed independently of configuration order.
- Forced refreshes remove previous file snapshots, including renamed or removed
  symbols, while preserving include records owned by other sources.
- Manifest scans prune unselected folders and skip directory junctions/links.
- Standalone routine snippets retain implementation records and original lines.
- Reused AST batch processors retain their owned state until destruction and
  clear declaration references between parse attempts.
- Full hybrid indexing enumerates paths and streams source reads, releasing
  each parsed input after its chunks are buffered. Failed selected-source reads
  abort the update instead of silently indexing an incomplete scan.
- Atomic progress/report publication retries brief Windows reader sharing
  conflicts within a bounded delay while preserving the previous snapshot.
- Removed lossy name/line uniqueness so same-line overloads, implementations and
  locals retain separate row identities and source selections. Format 7 refreshes
  older content; both binary and case-insensitive name lookups remain indexed.
- Reused prepared symbol/FTS commands and driver-generated row IDs, with stable
  Unicode parameter types. WAL checkpoint result sets are explicitly closed so
  consecutive batches can commit without intervening metadata queries.
- Reused parser instances clear comments before processing the next source.
- Released parser range/marker scratch storage after completion or failure,
  streamed ordered source segments, removed Delphi UTF-16 identity offset maps
  and shared private immutable source spans when cloning or assigning positions.
- Repeated include basenames in different directories no longer collide with
  cached unit paths during project dependency discovery.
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

## [1.5.0] - 2026-03-13

### Added
- **LSP Server** (`delphi-lsp-server.exe`): Language Server Protocol server for Claude Code
  integration, providing native IDE-like features on `.pas` files:
  - `textDocument/definition` — Go to symbol definition using the indexed database
  - `textDocument/references` — Find all references to a symbol (FTS5 search on content)
  - `textDocument/hover` — Formatted markdown preview of class/function declarations with comments
  - `textDocument/documentSymbol` — Structured symbol outline of a file (classes, methods, properties)
  - `workspace/symbol` — Hybrid search by name (standard LSP clients; see Known Issues for Claude Code)
  - Read-only database mode (`PRAGMA query_only`) for concurrent sessions
  - WSL path auto-detection and bidirectional conversion (`/mnt/w/` ↔ `W:\`)
  - Win64 only (sqlite-vec compatibility)

- **Claude Code LSP Plugin**: Installable plugin with automated setup scripts
  - `install-lsp-plugin.bat` for Windows native
  - `install-lsp-plugin.sh` for WSL/Linux
  - Plugin template files with configurable paths
  - See `claude-code/SETUP.md` for installation instructions

### Known Issues
- **`workspace/symbol` in Claude Code**: Claude Code sends `{"query":""}` instead of
  extracting the identifier from the cursor position ([#17149](https://github.com/anthropics/claude-code/issues/17149)).
  The server returns an error message guiding the user to `delphi-lookup.exe` as a workaround.
  This is a Claude Code client limitation, not a server bug.

## [1.4.0] - 2026-02-26

### Changed
- **COLLATE NOCASE indexes replace UPPER() scans**: All identifier queries now use
  case-insensitive indexes instead of `UPPER(name) = UPPER(:q)` full table scans.
  - `idx_symbols_name` (BINARY) → `idx_symbols_name_nocase` (COLLATE NOCASE)
  - New `idx_symbols_parent_nocase` and `idx_symbols_fullname_nocase`
  - Exact match: 249ms → 1ms (249x), prefix: 260ms → 3ms (87x), substring: 295ms → 117ms (3x)
- **FTS5 MATCH for content search**: `PerformFullTextSearch` and `FindSymbolReferences`
  now use FTS5 MATCH with BM25 ranking instead of LIKE full table scans. Falls back to
  LIKE when FTS5 returns 0 results (compound identifiers like "ControlStock").
  - Auto-detects FTS5 availability at initialization (`FFTS5Available`)
  - `SanitizeFTS5Query` helper escapes FTS5 operators (AND, OR, NOT, NEAR)
- **Short-circuit on exact name match**: `PerformHybridSearch` skips fuzzy and FTS
  searches when an exact name match is found. Production query_log analysis (203 queries)
  showed 83% are single-word Pascal identifiers where the exact match is the desired result.
  - Before: all search methods always run → avg 4,645ms end-to-end
  - After: identifier lookups exit after exact match → ~75ms end-to-end (~12ms search + ~65ms exe overhead)
- **`FetchAllExactMatches`**: Short-circuit returns all symbols with the matching name
  (overloads, declaration + implementation) up to `-n` limit, instead of just the first match.
  Still uses NOCASE index (~1ms for any count).
- **3-phase cascading search in `PerformExactSearch`**: exact NOCASE → prefix NOCASE → substring LIKE,
  each progressively less selective. First two phases use index SEARCH; only substring requires SCAN.

### Performance (672K symbols, 3.2GB database)

End-to-end = exe startup (~65ms) + search. Exe overhead is constant.

| Query type | Before (end-to-end) | After (end-to-end) | Speedup |
|---|---|---|---|
| Identifier lookup (cold) | ~4,645ms | ~75ms | **62x** |
| Identifier lookup (cached) | ~100ms | ~75ms | **1.3x** |
| Full search / FTS content | ~3,400ms | ~1.0-1.7s | **2-3x** |

## [1.3.0] - 2026-02-19

### Added
- **Compact output format (v2)**: New default output showing 2-3 lines per result instead of 20+
  - Line 1: Full symbol signature with `[Decl]` badge for declarations
  - Line 2: `→ filename [unit: UnitName] (category, framework)`
  - Reduces context consumption by 50-80% for AI agent workflows
  - Previous verbose format available via `--full` flag
- **`--full` flag**: Restores the previous verbose output with code snippets and full metadata
- **`signature` field in JSON output**: Each result now includes the extracted symbol signature
- **`is_declaration` field in JSON output**: Boolean indicating declaration vs implementation

### Fixed
- **Cache loader missing fields**: `framework`, `is_declaration`, `start_line`, `end_line` were not loaded from cache, causing empty framework badges and missing `[Decl]` markers on cache hits
- **`ExtractMethodSignature` regex truncation**: Changed from `.*?[;:]` to `[^;]+;` to prevent truncating signatures at `:` in parameter type annotations (e.g., `pSQL:string`)

## [1.2.0] - 2026-02-18

### Added
- **`--json` output flag**: Machine-readable JSON output for tool integration
  - New `FormatResultsAsJSON` method in `TResultFormatter` using `System.JSON`
  - Suppresses all informational WriteLn output in JSON mode (clean stdout)
  - Schema: `found`, `query`, `result_count`, `duration_ms`, `cache_hit`, `results[]`
  - Each result: `name`, `type`, `file`, `unit`, `line`, `category`, `framework`, `score`, `match_type`
  - Used by delphi-compiler.exe to reliably parse lookup results (replaces fragile regex parsing)

## [1.1.1] - 2026-02-13

### Fixed
- **Access Violation crash in delphi-lookup**: The `finally` block accessed `SearchResults.Count`
  unconditionally, but `SearchResults` is nil when an exception occurs during the search phase.
  This caused an AV at address 0x10 that also masked the real error message.
- **"no such column: is_declaration" error on pre-v1.1.0 databases**: The exact search query
  used `ORDER BY is_declaration DESC` unconditionally, but the column only exists in databases
  created or migrated since v1.1.0. Now detects column existence at initialization and
  conditionally includes it in the query.

## [1.1.0] - 2026-02-10

### Added
- **Declaration Priority in Search Results**: Declarations now rank above implementations
  - New `is_declaration` column in `symbols` table (auto-migrated for existing databases)
  - Persisted from AST processor through all insert paths (single, chunk, batch)
  - `SortByRelevance` ranks declarations above implementations at same score
  - `PerformExactSearch` uses `ORDER BY is_declaration DESC` to prefer declarations
  - Result formatter shows `[Declaration]` or `[Impl]` badge in output header
  - Re-index with `--force` required to populate the column for existing data

### Added
- **Parallel Processing for Indexing**: Major performance improvements for delphi-indexer
  - `TParallelFolderScanner`: 8x speedup on folder scanning using `TParallel.For`
  - `TParallelASTProcessor`: Worker pool with one parser per thread (3x+ speedup)
  - Configurable worker count (default: CPU cores)
- **Merkle-style Change Detection**: Fast detection of modified/deleted files
  - `indexed_files` table tracking individual file hashes and timestamps
  - Folder-level hash comparison to skip unchanged subtrees
  - Automatic detection and cleanup of deleted files/folders
  - No-change verification in <10ms for large codebases (was 17s)
- Performance documentation: `docs/INCREMENTAL-INDEXING.md`, `docs/PARALLEL-PROCESSING.md`, `docs/PERFORMANCE.md`
- Performance test suite: `Tests/Performance/PerformanceTests.dpr`

### Changed
- **Indexer Performance**: Dramatically faster incremental updates
  - No changes: 10ms (was 17s) - 1700x faster
  - Single file change: 5.8s (was 17s) - 2.9x faster
  - `--force` flag preserved for full reindex when needed

### Added
- **Unit name in search results**: Each result now shows `// Unit: UnitName` directly below the file path
  - Eliminates need for AI agents to read source files just to determine the unit name for `uses` clauses
  - Rationale: In Delphi, unit name = filename without `.pas` extension (compiler-enforced)
  - AI agents were reading files unnecessarily to "verify" the unit name; explicit output prevents this
- **Gemini CLI Setup Guide**: One-shot configuration prompt for Gemini CLI users (`gemini/GEMINI_SETUP.md`)
- **Smart Cache Revalidation System**: Content-hash based cache validation that survives index updates
  - `content_hash` field in `symbols` table (MD5 of symbol content)
  - `query_cache` table replacing query_log for caching (one row per unique query)
  - Cache hits validate that referenced symbols still exist and content hasn't changed
  - Cache entries invalidated only when their specific symbols change (not on every reindex)
  - Support for caching "0 results" queries
- `--revalidate-cache [N]` command in delphi-indexer:
  - Revalidates invalidated queries with N+ hits (default: 3)
  - Purges obsolete cache entries (0 results >30 days, low hits >30 days)
  - Can be interrupted with Ctrl+C safely
  - Shows detailed progress and summary statistics
- `--stats` flag in delphi-lookup to show usage statistics (total queries, failure rate, avg duration)
- `--clear-cache` flag in delphi-lookup to delete all cached queries
- Cache preservation when no changes: `FinalizeFolder` no longer invalidates cache if no files were modified
- Realistic search examples documentation (`docs/HELP-SEARCH-EXAMPLES.md`)

### Changed
- **Vector Search Recommendations**: Tool is now AI-agent-only; FTS5 is the recommended mode
  - AI agents iterate fast, achieving similar quality with multiple searches while being 17x faster
  - Embedding infrastructure remains functional but not recommended for agent workflows
  - Added `BENCHMARK-embedding-quality.md` with detailed quality comparison
  - Updated CLAUDE.md with simplified recommendations
- Cache format now uses `id:hash` pairs in `result_ids` for robust validation
- `query_cache` table tracks hit counts, first/last seen timestamps, and average duration
- `InvalidateQueryCache` now invalidates both `query_cache` and `query_log` tables
- `ShowStats` displays both query_log and query_cache statistics
- `ClearCache` clears both tables
- `FinalizeFolder` now requires `AFilesModified` parameter to decide whether to invalidate cache

### Technical
- Automatic schema migration for existing databases (adds `content_hash`, creates `query_cache`)
- One-time migration from `query_log` to `query_cache` on first use
- Backwards-compatible: still reads from `query_log` as fallback

## [1.0.0] - 2025-12-15

### Added
- **delphi-indexer.exe**: Pascal source code indexer with support for:
  - Incremental indexing (only modified files)
  - Automatic framework detection (VCL/FMX/RTL)
  - Source categories (user, stdlib, third_party)
  - FTS5 full-text search
  - Optional vector embeddings (Ollama)

- **delphi-lookup.exe**: Hybrid search tool with:
  - Exact name matching
  - Fuzzy matching (Levenshtein distance)
  - FTS5 full-text search
  - Optional semantic search (vectors)
  - Query caching
  - Filters by framework, category, symbol type

- **CheckFTS5.exe**: Diagnostic tool to verify FTS5 support

- CHM documentation indexing support (partially implemented)
- Multi-tier framework detection system (comment tags, mapping files, packages, uses clause)
- Query logging for analytics (`query_log` table)

### Technical
- SQLite database with WAL mode
- FTS5 for full-text search
- sqlite-vec for vector search (optional)
- DelphiAST for Pascal code parsing
