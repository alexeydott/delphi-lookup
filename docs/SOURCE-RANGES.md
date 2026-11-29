# Source ranges in indexes and navigation

The maintained DelphiAST parser supplies ordered physical source segments with
zero-based UTF-16 positions and half-open offsets. The parser contract, including
include handling, cloning and binary compatibility, is documented in
[DelphiAST source ranges](../DelphiAST/SOURCE-RANGES.md).

The indexer preserves decoded source snapshots and mixed line endings instead of
reconstructing files from line lists. Single-source excerpts use exact AST
extents. A multi-source excerpt assembles its physical segments with line breaks;
the segment metadata remains authoritative for each original file. Recovery
fragments without a reliable original-source mapping retain legacy locations
instead of claiming exact offsets.

## Stored provenance

Index format **4** stores `source_spans`, `selection_span` and `owner_file_path`.
The source metadata contains range kind, UTF-16 offsets/positions, physical
filenames and include-occurrence ordering. A declaration's `file_path` identifies
its physical source; its owner identifies the `.pas` file whose parsing produced
it. Shared include declarations can therefore retain separate owners. Updating
or deleting one owner removes its derived include records without deleting the
other owner's records.

Older schemas acquire the new columns and owner-aware uniqueness. Old
context-bound project caches whose include ownership is unknown rebuild their
derived data. Other older records remain readable with line-only locations
until their source sets are refreshed; missing metadata does not establish an
exact range. The shared library database remains a separate reference index.

## LSP and MCP

Indexed definition/declaration locations and workspace-symbol locations use the
name selection when available. Document symbols use a complete range when it is
contained in one physical file. A declaration crossing files uses its selection
as the protocol's single-file range and retains the complete segment list as
metadata. It never assigns another file's end coordinates to the current URI.

The hybrid server returns `DocumentSymbol` when the client advertises
`hierarchicalDocumentSymbolSupport`; flat symbol responses remain available.
Index results can include additive `sourceSpans`, `sourceRangeKind` and
`sourceOwner` fields. The MCP tool names and API 2.x position convention are
unchanged. Old or malformed optional cache metadata falls back to legacy
locations. Both compiled and hybrid index navigation use the new UTF-16 ranges.

Precise source ranges do not turn index matches into compiler bindings. Indexed
navigation remains approximate; native DelphiLSP resolves semantic navigation
under the selected IDE/project context.
