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

Public regressions use synthetic sources. Storage changes preserve index format
5 and MCP API 2.x; existing indexed source data does not need rebuilding solely
for the memory optimizations. Rebuild/install the utilities to use the updated
parser. Native DelphiLSP remains a separate process whose compiler-model memory
must be measured independently.
