# Selected IDE and project context

Project indexing and native DelphiLSP use the same selected IDE and resolved
`.delphilsp.json` configuration. Supply `settings_file` to `delphi_connect`, or
leave it unset only when the workspace contains exactly one matching settings
file. This also applies to `index_only`: disabling native navigation does not
select a different parsing environment. One session indexes one project.

The IDE-generated `dccOptions` are the resolved project/platform configuration;
the adapter does not approximate MSBuild condition evaluation from a `.dproj`.
Regenerate the IDE settings after changing the build configuration. Environment
variables and `$(BDS)`/`$(PROJECTDIR)` references are expanded from the selected
IDE's `rsvars.bat` child environment before both consumers receive them.
Unresolved variables, ambiguous settings, mixed IDE paths and contradictory
target platforms produce explicit errors. Response-file options must be expanded
in the settings before connection.

## Immutable snapshot

The adapter reads the compiler version from the selected compiler and compiles a
temporary declaration-only probe to obtain its standard and project conditional
symbols. It does not run the probe. The compiler DLL selects Win32 or Win64; the
indexer executable's own build platform does not select the target.
The probe disables default compiler configuration files and preserves explicit
conditional-option order. The queried standard symbols follow the
[Delphi predefined conditionals](https://docwiki.embarcadero.com/RADStudio/Athens/en/Conditional_compilation_(Delphi)).

Each job receives compiler/RTL values, defines, platform, ordered `-I` include
paths, `-U` unit paths, browsing paths, unit-scope names and compiler-option
identity. The snapshot is copied into each parser; parallel workers own separate
builders. Include lookup checks the including file's directory, include paths,
then unit/browsing paths. Include processing and lookahead preserve the selected
conditional context. Search paths make sources available for includes and
dependency lookup; they do not automatically index every library directory.

Parser recovery may retain a valid interface, but a context-bound job does not
retry another platform, disable conditional processing or recover declarations
from arbitrary inactive source fragments. Failed AST extraction never justifies
fabricating declarations from inactive branches. The index is still approximate: it does not
resolve overloads, types or declaration visibility as the native compiler does.
The existing `$IFOPT` limitation remains; recording compiler options does not
implement compiler-switch expression evaluation.

## Index identity and refresh

Different IDE/project configurations use separate state/database locations
outside the checkout. The resolved context has a SHA-256 fingerprint stored in
the database. A changed fingerprint in a dedicated project database invalidates
derived symbols, source hashes and query caches before rebuilding. A writer
without a context cannot update a context-bound database. Another workspace or
project requires a separate database, and an existing unbound library database
cannot be adopted as a project database.

Normal refreshes record nested include dependencies, including references in
inactive branches. Changed include contents, missing includes that appear, or
include-path precedence changes invalidate the snapshot even when `.pas` files
are unchanged. Background updates retain the previous published database until
the new snapshot passes integrity and context-fingerprint checks.

Changes to the settings file, the selected project's `.dproj`, or the selected
compiler invalidate the session configuration. Regenerate the IDE settings and
reconnect so native navigation and indexing switch together. After detection,
project search hides the previous snapshot and navigation requests require
reconnection. Ordinary source/include changes need only `delphi_reindex` or a
file-change notification. `force` remains available for an explicit full rebuild.

`delphi_status.projects[]` exposes `target`, `contextFingerprint`, `contextValid`
and `requiresReconnect`. Initial status describes the selected configuration;
after publication, the fingerprint also covers include dependency contents.
These are optional API 2.x status fields. They do not change tool names or
navigation result provenance.

## Standalone indexer

Export a private context snapshot outside Git, then pass it explicitly:

```powershell
$lookupHome = 'C:\Tools\delphi-lookup'
$workspace = 'C:\Projects\Example'
$state = Join-Path $env:LOCALAPPDATA 'delphi-lookup\Example-Win32'
$context = Join-Path $state 'index-context.json'
python "$lookupHome\Tools\write-index-context.py" `
  --workspace $workspace --delphi-root 'C:\RADStudio\23.0' `
  --settings "$workspace\Example.delphilsp.json" --output $context
& "$lookupHome\delphi-indexer.exe" $workspace --no-config `
  --database (Join-Path $state 'symbols.db') --index-context $context
```

Use the actual selected installation and project settings. Regenerate the export
after changing configuration or include dependencies; the indexer rejects a stale
export. The MCP/LSP background path performs this export for each refresh.
`--index-context` applies to normal source indexing, including full, legacy and
incremental parsing; use a dedicated database. Standalone indexing without a
context retains legacy behavior for unbound databases.

Context files and state contain absolute paths and project-specific defines.
Keep them outside Git or in local ignored artifacts; do not publish them.
