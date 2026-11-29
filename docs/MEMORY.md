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
stored columns and MCP API 2.x. Current content format 7 invalidates older hashes
for parser and ownership corrections; memory optimizations alone do not require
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

Compiler-directive runs are scanned iteratively. Callback advancement is drained
by the outer lexer loop, preventing stack growth for generated link/resource and
conditional sequences while retaining active directive nodes and implementation
symbols. Force a refresh to replace earlier interface-only fallback snapshots.

Span and project-sort comparers have local interface owners, including for empty
and singleton lists. Repeated parser runs release these temporary objects after
each merge/sort instead of accumulating them across the corpus.
