# Agent setup: Codex, Claude Code and other clients

Use the same hybrid LSP backend for every client. See the
[README](../README.md#hybrid-lsp-server-and-agent-tools) for IDE selection,
index lifetime, supported methods and accuracy limits.

## Build and install

```powershell
git submodule update --init --recursive
powershell -ExecutionPolicy Bypass -File Tools\build-local.ps1 -Install
```

Defaults: Delphi at `D:\Embarcadero RAD Studio\23.0`, installed tools in its
`tools\delphi-lookup` directory. Hybrid mode needs Python 3.11+. The standalone
indexed LSP does not need Python. The MCP adapter additionally needs the MCP SDK;
the agent installer creates an isolated virtual environment for it.

## Codex and Claude Code: MCP

```powershell
powershell -ExecutionPolicy Bypass -File Tools\install-agent-integrations.ps1 -Codex -ClaudeMcp
```

This registers the `delphi-lookup` MCP server with both clients, using their CLI
configuration commands. Omit either switch to configure only that client. It
backs up existing configuration before registration; it does not remove unrelated
MCP servers. Restart the client after registration.

For another MCP client, configure stdio with:

```json
{
  "command": "D:\\Embarcadero RAD Studio\\23.0\\tools\\delphi-lookup\\.venv-mcp\\Scripts\\python.exe",
  "args": ["D:\\Embarcadero RAD Studio\\23.0\\tools\\delphi-lookup\\LSP\\mcp_bridge.py"]
}
```

Start each project session with `delphi_connect`:

```json
{
  "workspace": "D:\\Projects\\MyApp",
  "delphi_root": "D:\\Embarcadero RAD Studio\\23.0",
  "settings_file": "D:\\Projects\\MyApp\\MyApp.delphilsp.json"
}
```

The settings must come from that IDE's actual project/platform/configuration.
Do not substitute another installation's executable, compiler DLL, DCUs, source
or browsing paths. The backend calls the selected IDE's `rsvars.bat` for its child
process environment. If native setup is missing or invalid, inspect
`delphi_status`; index search remains usable, but it is not semantic navigation.

Use `delphi_search` with `scope` set to `project`, `index` or `all`, then
`delphi_navigation` at the original use site. Check its `backend` and
`approximate` fields. Coordinates are zero-based UTF-16. `delphi_open_document`
synchronizes an unsaved buffer without writing the source file. After external
changes or a branch switch, call `delphi_reindex`; context-bound jobs track include
changes. Regenerate settings and reconnect after changing project defines,
platform or paths; this also applies to `index_only`. See
[index context](../docs/INDEX-CONTEXT.md). Indexing is asynchronous, so inspect `delphi_status` before treating an
empty project search as authoritative.

## Claude Code: LSP plugin

For the built-in LSP tool interface instead of MCP:

```powershell
powershell -ExecutionPolicy Bypass -File claude-code\install-lsp-plugin.ps1 `
  -ServerPath 'D:\Embarcadero RAD Studio\23.0\tools\delphi-lookup\delphi-lsp-server.exe' `
  -DatabasePath 'D:\Embarcadero RAD Studio\23.0\tools\delphi-lookup\delphi_symbols.db' `
  -DelphiRoot 'D:\Embarcadero RAD Studio\23.0'
```

The script generates a local marketplace under
`%USERPROFILE%\.claude\skills\delphi-lsp`. Optional arguments:

- `-SettingsFile`: select the exact IDE-generated project configuration. Without
  it, the backend requires exactly one `.delphilsp.json` at the workspace root.
- `-Python`: absolute Python executable for hybrid mode.
- `-PluginDir`: another local marketplace destination.
- `-StateHome`: relocate project index caches outside the checkout.

The installer uses an ASCII command wrapper with Unicode environment variables
for executable/database/IDE paths. This supports installation paths containing
spaces without placing whitespace in Claude Code's LSP `command` field.

Register and enable the generated plugin:

```powershell
claude plugin validate "$env:USERPROFILE\.claude\skills\delphi-lsp\plugins\delphi-lsp" --strict
claude plugin marketplace add "$env:USERPROFILE\.claude\skills\delphi-lsp"
claude plugin install delphi-lsp@delphi-lsp-marketplace
```

The `.bat` installer delegates to the PowerShell installer. The existing shell
installer uses the standalone indexed LSP compatibility mode; prefer the PowerShell
installer for explicit IDE/project selection on Windows. The generated LSP entry
starts `delphi-lsp-server.exe --hybrid` with a 45-second startup allowance.

`goToDefinition`, `hover`, `documentSymbol`, `findReferences` and `workspaceSymbol`
use standard LSP methods. Native navigation features are advertised only when the
selected DelphiLSP supports them. Empty workspace queries enumerate a bounded
set; they no longer fail. If a client's LSP tool cannot supply a search query,
use the MCP `delphi_search` tool or `delphi-lookup.exe` with the appropriate DB.

Avoid starting duplicate MCP and LSP sessions in large projects unless both tool
interfaces are needed: each session has a native compiler model. Project index
writers coordinate, and project indexes remain separate from the shared index.

## Recovery settings

Native DelphiLSP is automatically restarted after a crash or an unresponsive
request/health check, using the same selected IDE and project configuration.
Open unsaved buffers are replayed, including edits made during recovery. The
session has a finite total restart budget; exhaustion leaves index search active.

MCP `delphi_connect` options: `native_restart_attempts` (default 3),
`native_timeout` (20 seconds) and `native_health_interval` (30 seconds). The LSP
CLI equivalents are `--native-restart-attempts`, `--native-timeout` and
`--native-health-interval`. The PowerShell plugin installer accepts
`-NativeRestartAttempts`, `-NativeTimeout` and `-NativeHealthInterval`.
Use zero attempts to disable restarts, or a zero health interval to disable only
idle heartbeats. Successful queries do not reset the budget; reconnect to reset
it. Inspect counters and the failure reason through `delphi_status`.
The Codex installer sets this MCP server's tool timeout to 300 seconds; adjust
client timeouts if increasing the native response timeout/retry budget.

## Other LSP clients

Launch `delphi-lsp-server.exe --hybrid --delphi-root <IDE> --settings <config>`
with stdio transport and send the project root in `initialize`. The wire format
is JSON-RPC with byte-counted UTF-8 Content-Length frames and UTF-16 positions.
The server waits for `exit` after `shutdown` and supports cancellation. It sends
no console text on the protocol stream.

Custom requests are documented in the README. Full client-native DelphiLSP
compatibility is limited to the capabilities actually negotiated; the broker is
not a replacement for every IDE extension or compiler build check.

## Verification

```powershell
python Tests\test-tools-smoke.py
python Tests\test-lsp-contract.py
python Tests\test-lsp-transport.py
python Tests\test-lsp-restart.py
& 'D:\Embarcadero RAD Studio\23.0\tools\delphi-lookup\.venv-mcp\Scripts\python.exe' Tests\test-lsp-mcp.py
```

The contract tests exercise the real Win64 indexed server and real DelphiLSP from
RAD Studio 23.0, including a cross-unit definition and hover. The MCP test uses
an actual MCP SDK client and the shared navigation/index engine. Configuration
validation alone is not a navigation test.
