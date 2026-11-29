# Parser memory and local profiling

The maintained DelphiAST parser uses a bounded pool per parsing run and releases
range-tracking scratch data when a tree is complete. Managed strings and public
source-range ownership stay compatible. Each indexing worker owns its own parser;
there is no process-global string cache or shared mutable target state.

See [DelphiAST memory ownership and profiling](../DelphiAST/MEMORY.md) for pool
limits, statistics, lifetime rules and the profiling command. The Windows probe
separates retained AST heap from transient parsing/concurrent peaks, allocator
reservations and clone costs. It also supports an anonymous generated corpus and
an explicit private source manifest with the selected IDE/project context.

For local source workloads, export a resolved context with
`Tools/write-index-context.py`, then pass it through `-IndexContext` with
`-SourceList` to `DelphiAST/Test/Memory/Run-Profile.ps1`. Keep project paths,
symbols, contexts, manifests, progress and results outside published documentation
and commits. The default report directory is outside the checkout. Retaining zero
trees per worker measures streaming disposal; larger values measure surviving ASTs.

Public regressions use synthetic sources. Memory-only changes preserve the
stored columns and MCP API 2.x. Current content format 11 invalidates older hashes
for parser, ownership and file-fallback corrections; memory optimizations alone do not require
another content rebuild. Rebuild/install the utilities to use the updated parser.
Native DelphiLSP remains a separate process whose compiler-model memory must be
measured independently.

The full hybrid CLI path (`--force`, including the default installed updater)
enumerates paths without preloading their text, then reads and releases one
source input at a time. Parser snapshots, includes, the current AST/chunk buffer
and SQLite caches still contribute to the peak; one large unit can exceed the
configured checkpoint size. Source reads that fail abort the run explicitly.

Symbol and FTS insert commands belong to the writer connection and reuse their
prepared statements. Variable JSON payloads use Unicode memo parameters; generated
IDs are obtained before scope-file writes. Checkpoints close their result sets
before the next transaction. This command reuse is independent of AST string pools.

Legacy indexing retains all source inputs. Incremental parallel parsing retains
the changed input set and worker trees; use the streaming full path for bulk
refreshes when input retention is the limiting factor.

### Full source inventory and phase counters

`--extensions pas,inc,dpr,dpk,lpr,pp` selects the supported Pascal source suffixes
for full and incremental scans; the default remains `pas`. Programs, libraries
and packages retain their module declarations and LSP symbol kinds. Standalone
include fragments and unsupported dialects retain full-text `file` records when
declarations cannot be recovered. This does not add FPC compiler semantics.
Keep the extension selection consistent between updates; force a rebuild after
changing selection policy. The curated updater accepts the same comma-separated
`--extensions` option and excludes hidden/dot entries, backup/build copies,
generated type-library/implementation copies and exact SHA-256 duplicates.
An ordinary full folder scan removes stale owners inside that folder, including
when selection becomes empty. Explicit file manifests remain partial refreshes:
unselected owners are preserved and complete folder totals are recalculated.
The curated updater separately prunes its authoritative complete selection before
publishing its copied database.

Use `--all-sources` with a separate test database to include normally excluded
backup/build directories, `.noindex` directories and generated `_TLB.pas` and
`_IMPL.pas` files. Exact copies remain distinct inputs. Explicit file manifests
still restrict the scan, and symbolic links/reparse points are never followed.
Default native scans also reject hidden/dot entries and backup filenames. Pass the same flag for subsequent
incremental updates of that database.

Add `--metrics-file <json>` to a single-folder streaming `--force` run to record
input/record counts, parse-mode totals, buffer size and high-resolution elapsed
times for scanning, source reading, parsing/extraction, buffer transfer, symbol/FTS
writes, and checkpoint/finalization. These counters do not contain source paths
or identifiers. `astChunks` excludes `fileFallbacks`; `recordsWritten` includes
both. They exclude the OS process startup and external validation or
fallback maintenance. Write time includes owner replacement and batch insert
calls; commit/hash/finalization time is reported separately. The remaining total
includes setup, filtering, progress output and optional embedding work.

Use an external process sampler to record working-set/commit peaks, sampled
private bytes and logical process I/O. Logical write bytes include SQLite WAL and
checkpoint writes and are not physical disk throughput. Compare the same frozen
input manifest, binary configuration and buffer size; report cache/background
load differences. Keep detailed manifests, databases, diagnostic logs and
per-input measurements in ignored local artifacts. Only aggregate, anonymized
results belong in shared reports.

Compiler-directive runs are scanned iteratively. Callback advancement is drained
by the outer lexer loop, preventing stack growth for generated link/resource and
conditional sequences while retaining active directive nodes and implementation
symbols. Force a refresh to replace earlier interface-only fallback snapshots.

Span and project-sort comparers have local interface owners, including for empty
and singleton lists. Repeated parser runs release these temporary objects after
each merge/sort instead of accumulating them across the corpus.

Chunk ownership transfers reverse each source list once and extract from its
tail, preserving destination order in linear time. Successful package parsing
returns its preferred complete snapshot immediately instead of repeating it for
alternate platform/recovery passes that cannot add package declarations.
The extraction wrapper releases decoded line/include snapshots and transient
declaration maps before SQL writing or reading the next input; returned chunks
retain their independent strings and serialized source metadata.
