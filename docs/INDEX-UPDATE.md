# Explicit shared-index updates

Run `Update-Index.ps1` from the installation directory with Python 3.12 or later:

```powershell
& 'C:\Tools\delphi-lookup\Update-Index.ps1'
```

The default is a full reparse, including changed includes and parser behavior.
Index content format 13 invalidates older cached hashes so parser, ownership,
same-line declaration, native file-fallback, fragment recovery, contextual type
and required-include corrections take effect in existing project databases.
`-Incremental` uses normal file/folder change detection. `-InventoryOnly` writes
the selection reports without running the indexer or replacing the database.
Use `-PythonPath` to select a Python executable.

Binding/implementation names such as `_tlb.pas` and `_impl.pas` are not sufficient
evidence of generated copies. Curated selection checks their headers and retains
handwritten units, then applies exact SHA-256 deduplication.
Inventory reports distinguish `selected_files`, actual `selected_pas` counts,
`selected_by_extension` and `selected_bytes` for the selected input files.

Source selection lives in the private `local-index\sources.json` beside the
installed tools. Installation preserves this file. Edit its `roots` array or
pass `-Config 'C:\Private\alternate-sources.json'`:

```json
{
  "schemaVersion": 1,
  "roots": [
    {"path": "C:\\RADStudio\\23.0\\source", "category": "stdlib"},
    {"path": "C:\\Libraries\\Example", "category": "third_party"},
    {"path": "C:\\Projects\\Example\\src", "category": "user"}
  ]
}
```

Paths must be absolute; environment variables are expanded. The configuration
is a complete source selection. Missing folders or invalid configuration abort
the update. Backup/build folders, nested roots and exact source copies are
excluded. When both supported DevExpress versions are selected, dxvcl23 takes
precedence for overlapping unit names regardless of configuration order.
Roots omitted from a later configuration are no longer refreshed; existing
records outside the refreshed roots are preserved.

The updater locks its job, copies `delphi_symbols.db` to `local-index\working.db`,
indexes that copy, checks selected-file coverage and SQLite/FTS5 integrity, then
publishes it. The previous database is retained as
`local-index\before-local-<timestamp>.db`. A failed parse may retain interface or
full-text file coverage; coverage alone does not certify a complete AST.

Do not run another writer against either database during an update. Read-only
searches can use the old snapshot while indexing runs. If an open reader blocks
the final Windows file replacement, close that connection and rerun the update;
the old live database remains available. Inspect `local-index\progress.json`,
`coverage.json` and per-root logs for completion and diagnostics.

Source lists, logs, databases and reports contain private paths and code. Keep
them outside version control. Context-bound project/worktree databases use the
separate [selected IDE/project workflow](INDEX-CONTEXT.md).

After grammar or source-range fixes in a parser upgrade, use a full refresh to
replace prior fallback records and stored ranges, even when source files did not change.

Partial incremental refreshes retain totals for the complete registered folder.
Hash checkpoints belong to the owning input, including when declarations come
from include files. Deletion-only updates finalize the remaining snapshot and
invalidate cached results even when no source needs parsing. Folder prefixes
are treated literally when calculating totals.

Incremental detection combines both supported hash tables. Current writer
checkpoints take precedence over older migrated values, so partial migrations
do not suppress edits or deletions. Folder totals deduplicate path casing
across hash records.
