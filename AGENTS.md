# Agent instructions

## Installation and use across Delphi projects

Use delphi-lookup before editing any Delphi/Pascal project to locate declarations,
overloads and RTL/VCL/FMX APIs. Verify results in the current source file; the
index does not replace reading the checkout or compiling the actual project.
Also use `rg` for text searches and reference checks.

- Sources: `D:\tools\delphi-lookup`.
- Default IDE: `D:\Embarcadero RAD Studio\23.0` (RAD Studio 12).
- Win64 installation: `D:\Embarcadero RAD Studio\23.0\tools\delphi-lookup`.
- Shared database: `delphi_symbols.db` beside the installed executables. It
  contains Delphi libraries and selected externals (`third_party`). Use a separate
  context-bound database for the current project/worktree (`user`).
- Utilities: `delphi-lookup.exe`, `delphi-indexer.exe`, `delphi-lsp-server.exe`.
- `sqlite3.dll` and `vec0.dll` are beside the executables. FTS5 is the default;
  no external embedding service is required.
- The installation is on the user PATH. Existing terminals may need restarting;
  invoking executables by absolute path is more reliable.

### Find library APIs (PowerShell)

```powershell
$lookupHome = 'D:\Embarcadero RAD Studio\23.0\tools\delphi-lookup'
& "$lookupHome\delphi-lookup.exe" 'TStringList' --category stdlib -n 5
& "$lookupHome\delphi-lookup.exe" 'TControl' --category stdlib --framework VCL -n 5
& "$lookupHome\delphi-indexer.exe" --list-folders
```

### Work with the current project

Create a separate local database outside Git for each project/worktree. Do not
mix same-named symbols from different projects or checkouts into the shared
library database. Use the actual checkout root and a unique database path:

```powershell
$lookupHome = 'D:\Embarcadero RAD Studio\23.0\tools\delphi-lookup'
$projectRoot = 'D:\Projects\MyProject'
$projectDb = Join-Path $env:LOCALAPPDATA 'delphi-lookup\MyProject\symbols.db'
New-Item -ItemType Directory -Path (Split-Path $projectDb) -Force | Out-Null
& "$lookupHome\delphi-indexer.exe" $projectRoot --database $projectDb --category user
& "$lookupHome\delphi-lookup.exe" 'TMyClass' --database $projectDb -n 10
```

Refresh after substantial edits or branch changes. Normal runs are incremental;
use `--force` when a full rebuild is needed. Add third-party libraries to that
project database with `--category third_party`. Query Delphi APIs separately
against the shared database, without `--database $projectDb`.

For an explicit exhaustive test, `--all-sources` also includes normally excluded
backup/build/generated PAS and `.noindex` directories. It still respects the
file manifest and rejects links/reparse points. Use a separate test database and
keep the flag on incremental refreshes. A streaming `--force` run can write
anonymous phase counters with `--metrics-file <json>`; see `docs/MEMORY.md`.
Detailed source manifests, logs and profiling reports must stay local and ignored.

Use `--extensions pas,inc,dpr,dpk,lpr,pp` when standalone includes, programs,
packages or compatible FPC sources belong in a CLI index. Default scans select
only `.pas`. Use the same extensions for incremental updates; the curated Python
updater also accepts `--extensions`. Hidden/dot entries and backup filenames are
excluded by default. Unsupported inputs stay searchable as non-declaration
`file` records; they do not provide exact AST/compiler navigation.

### Update the shared RAD Studio index

```powershell
$lookupHome = 'D:\Embarcadero RAD Studio\23.0\tools\delphi-lookup'
& "$lookupHome\delphi-indexer.exe" 'D:\Embarcadero RAD Studio\23.0\source' --category stdlib
& "$lookupHome\delphi-lookup.exe" 'TStringList' --category stdlib --with-timing
```

Never run concurrent indexers against one database. If search is empty or stale,
check `--list-folders`, the database path and source freshness. The LSP server is
built and installed; client configuration is in `claude-code/SETUP.md`.

### Curated local libraries

For an explicit installed-index refresh, run `<installation>\Update-Index.ps1`.
Edit the private `<installation>\local-index\sources.json` to change directories
and categories, or pass `-Config` for another configuration. The default is a full
reparse; `-Incremental` uses normal change detection and `-InventoryOnly` previews
selection. The previous database is retained before publication. Installation
must preserve the private configuration. See docs/INDEX-UPDATE.md.

Global instructions: `C:\Users\atemu\.codex\AGENTS.md`.
Update selected folders with
`python D:\tools\delphi-lookup\Tools\index-local-sources.py`.
Add `--force` for a full rebuild or `--inventory-only` to inspect selection
without launching the indexer.

The script excludes nested duplicate roots, backup/build directories, backup
files and exact SHA-256 copies. Prefer **dxvcl23** when DevExpress Pascal unit
names overlap; include only unique units from dxvcl25. Do not discard same-named
but different sources in other projects or treat class-name matches and overloads
as duplicate files.

State and reports: `<installation>\local-index\progress.json`, `inventory.json`,
`excluded.json`, `selected-files.txt`, and per-folder logs. Updates use a copied
database; the live database is replaced only after successful indexing and
validation. The previous database is retained. Do not run concurrent updates.

`DELPHI_LOOKUP_FILE_LIST` names a UTF-8 manifest of allowed absolute source paths,
one per line. The script sets it only for child indexers. Without this variable,
normal scanning behavior is preserved.

Files without extracted AST symbols are retained in full for text search as
`file` records, without fabricated declarations. See `coverage.json` under
`fallback_files`. Before publication, the script rebuilds FTS5 and verifies its
consistency with the symbols table.

AST indexing includes `resourcestring`, declarations in `implementation`, parser
compiler defines and include files. Empty units get `unit` records; standalone
SQL assignments get `reference` records, not declarations. If an implementation
is syntactically broken, the interface AST is retained. Class templates can be
parsed as individual declarations without editing sources; coordinates and
content still come from the original file. Unbound standalone indexes still need
`--force` after include/define changes. Context-bound project jobs track include
dependencies automatically; regenerate settings and reconnect after project
configuration changes. See `docs/INDEX-CONTEXT.md` and `--index-context` for CLI use.

### Build the fork

Primary remote: https://github.com/alexeydott/delphi-lookup.
DelphiAST is a pinned submodule of https://github.com/alexeydott/DelphiAST.
Run `git submodule update --init --recursive` before building.

Build all three utilities and ASTCoverage with Delphi 23.0 Win64 Release:
`powershell -ExecutionPolicy Bypass -File Tools\build-local.ps1`.
Add `-Install` to install with EXE/DLL backups. Override `-DelphiRoot` and
`-InstallDir` when needed. Installation does not replace symbol databases.
Check the installed tools with:
`python Tests\test-tools-smoke.py --bin-dir "D:\Embarcadero RAD Studio\23.0\tools\delphi-lookup"`.
`DELPHI_LOOKUP_HOME` selects another installation for index-local-sources.py.

### Hybrid navigation for agents

`delphi-lsp-server.exe --hybrid` combines a separate project index and shared
library database with native DelphiLSP from the selected IDE. The MCP adapter
`LSP/mcp_bridge.py` exposes the same backend to Codex, Claude Code and other MCP
clients. Register it with `Tools/install-agent-integrations.ps1`.

Start with `delphi_connect`, specifying an absolute workspace, the correct
`delphi_root`, and the matching project/IDE `.delphilsp.json`. Check
`delphi_status`. Use `delphi_search` with `project`, `index` or `all`, then
`delphi_navigation` at the original use site. Coordinates are zero-based UTF-16.
Check `backend` and `approximate`: the index does not resolve types or overloads.
Synchronize unsaved text with `delphi_open_document`. After external edits or a
branch switch, use `delphi_reindex`. Include dependencies are tracked on refresh.
If project defines, platform, paths or IDE settings change, regenerate the
selected `.delphilsp.json` and reconnect; inspect `contextValid` and
`requiresReconnect` in project status. Index-only sessions require the same
selected project context. Each job/worker uses that context without host/platform
substitution or parsing inactive conditional branches.
The native child receives its environment through the selected IDE's rsvars.bat.
Never substitute another installation's DelphiLSP, compiler DLL, DCUs, source or
browsing paths. Details and limits: README.md and claude-code/SETUP.md.

Native crash/hang recovery is bounded by `native_restart_attempts` (default 3),
`native_timeout` (20 seconds) and `native_health_interval` (30 seconds) on
`delphi_connect`; corresponding CLI flags use hyphens. Inspect restart counters
in `delphi_status`. Recovery preserves the selected IDE/configuration and replays
unsaved buffers. A zero attempt budget disables recovery; a zero health interval
disables idle heartbeat checks. Reconnect to reset the session budget.

Recovery processes the replayed buffers in the compiler model before reporting
the replacement as connected. Navigate at the original use site without client
warmup queries. Changed buffer versions are prepared once per native process;
the whole phase shares one `native_timeout` and the existing restart budget.

### Codex and ChatGPT Desktop setup

Use `powershell -ExecutionPolicy Bypass -File codex-chatgpt\install.ps1` to build,
install and register the standard stdio MCP adapter. For an existing matching
installation, add `-SkipBuild`. ChatGPT Desktop, Codex CLI and the IDE extension
share MCP configuration on the same Codex host. Restart the MCP connection and
check `/mcp` after registration. GUI-only setup uses `-ManualConfiguration` and
the generated connection-fields JSON. Instructions: `codex-chatgpt/SETUP.md`;
API 2.x contract: `codex-chatgpt/MCP-CONTRACT.md`.

The adapter uses the official MCP SDK and calls the common engine directly.
Existing tool names/field meanings stay stable within API 2.x; new optional
fields may be added. Treat `apiVersion`, selected workspace/IDE, provenance,
index readiness and restart counters as explicit session state. Use a separate
connection for another project or switch deliberately with `delphi_connect`.

### AST source ranges

AST `SourceSpans` and `SelectionSpan` use half-open decoded UTF-16 offsets and
zero-based UTF-16 positions. Preserve original line endings when supplying source
or includes. Nodes crossing includes contain ordered physical segments; never
combine their endpoints into a single-file range. Clone and binary serialization
preserve this metadata; legacy caches can have unknown ranges.

Index format 4 records physical ranges and the parsing owner separately. Refresh
older indexes to populate ranges. Updating an owner also removes its include-derived
records. Navigation uses name selections; document symbols use complete single-file
ranges when available. Indexed navigation remains approximate. See
[the source-range contract](docs/SOURCE-RANGES.md).

### Scope-aware index candidates

Index format 5 adds optional AST scope/import snapshots. Hybrid/MCP definition,
declaration and hover requests can return `scopeCandidate` with the lexical/import
reason, graph-local declaration ID, source owner and configuration fingerprint.
Use the original UTF-16 use site. Overloads and ambiguous imports stay separate;
these remain approximate index results. Graph rules require matching saved/unsaved
source snapshots and context. Reindex saved changes to refresh the graph.
Unsupported or unavailable graph dependencies use the existing flat fallback;
native DelphiLSP remains the semantic authority. See docs/SCOPE-GRAPH.md.

Index content format 14 invalidates older hashes for target-size conditionals,
bounded recovery, complete owner replacement, distinct same-line declarations,
owner-tracked full-text fallback files, strict native fragment recovery, repaired
contextual type grammar and explicit missing-include validation.
Names and line numbers are not declaration identities. Refresh existing databases
after installing the updated indexer.

Native fragments preserve physical UTF-16 ranges without synthetic module names.
Parsed `-empty` diagnostic modes contain no indexable symbols and retain full-text
file coverage. Distinguish these from `failed` parsing and from unsupported source
languages or missing project context. Keep per-file diagnostics private; see
docs/AST-COVERAGE.md. Assignment references remain references, not declarations.

### Parser memory profiling

Use a separate builder per concurrent job. Short strings are reused in a bounded
pool for one `Run`; `Builder.Lexer.StringPoolBudget := 0` disables reuse.
Returned ASTs/clones retain managed ownership after parser/pool destruction.
The profiler separates retained AST heap, builder state and sampled parse peaks.
Use explicit source manifests with the selected IDE/project context for local
workloads. Keep source paths, symbols, manifests, contexts and profiling results
in private ignored artifacts or outside Git. See docs/MEMORY.md.

Local AST diagnostics accept `--index-context` with the same resolved context
snapshot as indexing. Inspect `originalError` and `attemptErrors`: recovery can
reveal missing includes after the module-header error. Missing includes now fail
that parse attempt explicitly; supported partial interfaces and full-text file
fallbacks remain available. Keep detailed diagnostic reports ignored/local.
A source compiler's replacement macros, modes and target symbols are not supplied
by selecting the FPC host compiler used to build DelphiAST.

Selected context snapshots now include measured `conditionalSwitches`; regenerate
older exports after this update. IFOPT distinguishes on/off/non-Boolean/unknown
states. Standalone schema 2 supports an explicitly fingerprinted source compiler
without Delphi/host defines; it does not change the hybrid native IDE. Use verified
numeric `conditionalValues` and only scope-invariant `externalDeclarations` facts.
Keep actual compiler profiles and detailed results local. See docs/INDEX-CONTEXT.md.

Standalone schema 2 can opt into `fpcSyntax`, `sourceMode`, explicit `includeValues`
and per-run `trackDeclarations`. Use measured compiler facts; unknown external
declarations and unsupported semantic expressions remain diagnostic. Expanded
names have unknown physical selections and partial ranges. Content format 14
refreshes cached extraction. See DelphiAST/LANGUAGE-FEATURES.md for supported syntax.

Optional `conditionalIntrinsics` supplies verified HIGH/LOW/SIZEOF results from the
actual compiler/target/type context. Keep facts input-invariant and evidence private;
unknown layouts remain diagnostic. Input deduplication must not hide required
physical include dependencies. See docs/INDEX-CONTEXT.md for the contract.
