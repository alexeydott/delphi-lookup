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
symbols and both signs of each `$IFOPT` option. It does not run the probe. The compiler DLL selects Win32 or Win64; the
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
`$IFOPT` evaluates the selected compiler's measured switch states. `conditionalSwitches`
contains `R+` / `R-` for Boolean options and `A?` when neither sign is true; the
latter is distinct from an unknown state. Source Boolean directives, supported
ON/OFF aliases, inactive branches, lookahead and PUSH/POP preserve that state.
An unspecified option produces a diagnostic instead of silently choosing false.
Regenerate older exported snapshots to include the actual option states.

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

## Explicit source compiler profiles (standalone)

Standalone indexing and ASTCoverage also accept context schema 2. This is a
separate opt-in profile, not a replacement IDE or native DelphiLSP backend.
An export from the source build system supplies these fields:

- `schemaVersion: 2`, `compilerKind: "explicit"`, `sourceCompiler`: an existing
  absolute compiler path, and `inheritCompilerDefines: false`.
- Absolute `workspace` and `project`, the selected `platform`, exact `defines`,
  ordered absolute `includePaths`, `searchPaths` and `browsingPaths`.
- `compilerVersion` and `rtlVersion` retain their Delphi-model meaning; they do
  not represent another compiler's version macro. Supply verified integer
  preprocessor constants separately as `conditionalValues`, e.g. `["INPUT_LEVEL=12"]`.
- `conditionalSwitches` records measured `+`, `-` or `?` states. Test both signs
  with the actual compiler and the same language mode/target/options. A false
  positive-sign probe alone does not establish that the negative sign is true.
- `configurationFiles` must fingerprint `sourceCompiler` with SHA-256. Include
  configuration/build inputs and `includeDependencies` as in schema 1. The whole
  JSON snapshot contributes to the database fingerprint.

No host or Delphi version defines are added to an explicit profile. Numeric
constants are scalar conditional operands, not textual replacement macros and
not arbitrary layout or expression evaluators. Invalid/duplicate constants and
built-in-name overrides are rejected. Each job copies its arrays; workers and
lookahead do not share mutable option state.

Optional `externalDeclarations` maps identifiers to Boolean `DECLARED` facts.
By default use only facts proven valid throughout that input. Opt-in
`trackDeclarations: true` enables per-run parsed declaration-presence scopes;
local positive declarations then override measured initial negative facts.
Unknown names still delegate to the catalog and remain diagnostic when absent.
This does not resolve imports, inherited/qualified members, overloads or type layouts.
Specialized consumers can override the virtual context `ApplyTo` and install a
scope-aware declaration resolver. Keep the context alive while its builders run.

Select include files using the build's package/CPU/OS rules. Never choose an
arbitrary basename match from another platform. Missing generated dependencies,
compiler substitutions and unsupported preprocessing require their real producer
or explicit supported values; additional search paths cannot manufacture them. Library
compilation with FPC remains distinct from support for all FPC source grammar.

Use the same CLI `--index-context` option and a separate database. Schema 2 does
not configure the hybrid native child; DelphiLSP continues to use the selected IDE.
All actual profiles, paths, compiler evidence and per-input reports remain private.

## FPC source features

Optional `conditionalIntrinsics` entries supply verified results, for example
`["HIGH(TExternalLayout)=31", "LOW(TExternalLayout)=0", "SIZEOF(TExternalLayout)=8"]`.
Both context schemas, ASTCoverage, the indexer and the schema 1 memory profiler
consume this catalog. It is copied per job, validated, and included in the index
fingerprint. Only these three operations on identifiers are accepted; results are
Int64 and SIZEOF cannot be negative. Existing built-in size rules remain authoritative.

Measure with the actual source compiler, target, defines, packing and declaration
context. Keep facts valid throughout the input and include compiler/source evidence
in dependency fingerprints. Missing values remain diagnostic; local type layouts
and shadowing are not inferred. Boolean conditions short-circuit unknown operands,
while supported integer arithmetic and bitwise operations preserve numeric values
and diagnose overflow/division by zero.

Input-manifest deduplication does not define the compiler's include universe.
Required physical includes can be absent from the standalone input manifest;
resolve them through the owner's real include/search paths and fingerprint them.
Never substitute another target's same-named include solely to obtain a parse.

Schema 2 optionally accepts `fpcSyntax: true`, `sourceMode` (default `delphi`),
`includeValues` (`["FPCVERSION=3.3.1"]`), and `trackDeclarations` (default false).
These fields participate in the context fingerprint and reach both ASTCoverage
and all indexer paths. FPC syntax requires an explicit source compiler profile;
the default Delphi grammar and selected native DelphiLSP backend remain unchanged.

Object-like macros, bounded expansion, supported source modes and low-level
grammar extensions are described in [the parser contract](../DelphiAST/LANGUAGE-FEATURES.md).
Provide compiler-generated include strings explicitly; the parser never reads the
clock/environment to guess them. `%FILE%`, `%LINE%` and `%CURRENTROUTINE%` derive
from the source and cannot be overridden. Function-like macros, unavailable
generated includes and semantic type-bound expressions remain diagnostic.

Expanded tokens have no exact physical spelling. Their declaration selections
remain unknown and affected source ranges are partial; physical surrounding text
retains UTF-16 coordinates. CLI output falls back to the indexed name/type when
the physical signature lacks that name. Native compiler navigation remains the
authority for semantic targets. Content format 14 refreshes older cached hashes.
