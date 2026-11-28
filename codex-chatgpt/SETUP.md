# Codex and ChatGPT Desktop installation

This integration uses the official MCP Python SDK and the standard local stdio
transport. The six typed MCP tools call the shared navigation/index engine
directly. Native DelphiLSP is a supervised child of that engine; MCP requests do
not pass through a console-command parser or a local LSP launcher process.

Codex CLI, the IDE extension and ChatGPT Desktop on the same Codex host share
MCP configuration. See the [official MCP configuration guide](https://learn.chatgpt.com/docs/extend/mcp).
The installation below targets the Windows host that has RAD Studio and the
project sources. Hosted ChatGPT web chats use plugin/remote tool connections and
require a separate local-executor deployment.

## Automatic installation

Prerequisites: Windows, Python 3.11+, RAD Studio (23.0 by default), and Codex CLI
for automatic MCP registration. Clone the fork with its pinned parser dependency:

```powershell
git clone --recurse-submodules https://github.com/alexeydott/delphi-lookup.git
cd delphi-lookup
powershell -ExecutionPolicy Bypass -File codex-chatgpt\install.ps1
```

The installer builds and installs all three utilities, creates an isolated MCP
virtual environment, registers `delphi-lookup` with `codex mcp add`, and sets this
server's documented `tool_timeout_sec` to 300. Existing client configuration is
backed up. The timeout update uses a comment-preserving TOML parser; other
servers/settings are preserved. `CODEX_HOME` is respected when set.

For a different installation:

```powershell
powershell -ExecutionPolicy Bypass -File codex-chatgpt\install.ps1 `
  -DelphiRoot 'D:\Embarcadero RAD Studio\23.0' `
  -InstallDir 'D:\Embarcadero RAD Studio\23.0\tools\delphi-lookup'
```

Use `-SkipBuild` to register an already installed, matching tool version. The
selected Delphi compiler for each navigation session is supplied separately to
`delphi_connect`; it is not guessed from PATH.

## Activate in Codex

1. Restart the Codex client or its MCP connection.
2. Run `/mcp` and confirm `delphi-lookup` is enabled.
3. Check registration from a terminal with `codex mcp get delphi-lookup --json`.
4. Start a project session with `delphi_connect` as shown below.

CLI configuration is the documented `[mcp_servers.delphi-lookup]` table in
`%USERPROFILE%\.codex\config.toml` (or the selected `CODEX_HOME`). The installer
uses supported configuration formats and commands, not client-private APIs.

## Activate in ChatGPT Desktop

On the same Codex host, reuse the registered MCP entry. In the desktop app:

1. Open **Settings > MCP servers**.
2. Confirm `delphi-lookup` is enabled and select **Restart** for the connection.
3. Start a local desktop chat/session on the Windows host with the IDE and sources.
4. Use `/mcp` to inspect connected servers and call `delphi_connect`.

For a desktop installation without Codex CLI, prepare the runtime without
registering a CLI entry:

```powershell
powershell -ExecutionPolicy Bypass -File codex-chatgpt\install.ps1 -ManualConfiguration
```

Then choose **Add server > STDIO** in Settings and copy the connection fields from
`<installation>\codex-chatgpt-mcp.json`: `name`, `command`, `args` and `env`.
This JSON is a reference for the supported settings fields. It is not an import
format. For the default recovery budget, set `tool_timeout_sec = 300` in the
existing documented server table if configuring timeouts through config.toml. Save and restart the connection. The executable is the isolated Python
interpreter; its first argument is the installed `LSP\mcp_bridge.py`.

## Select the project and matching IDE

Call `delphi_connect` with absolute paths:

```json
{
  "workspace": "D:\\Projects\\MyApp",
  "delphi_root": "D:\\Embarcadero RAD Studio\\23.0",
  "settings_file": "D:\\Projects\\MyApp\\MyApp.delphilsp.json",
  "native_restart_attempts": 3,
  "native_timeout": 20,
  "native_health_interval": 30
}
```

Generate `.delphilsp.json` using that IDE for the actual project, platform and
build configuration. The server validates its executable, compiler DLL, target
DCU paths and IDE paths. It calls the selected IDE's `rsvars.bat`, preserves the
project's compiler options and browsing paths, and adds that IDE's source paths.
Separate sessions are required for different IDE projects or installations.
For a large Win64 compiler model, optional `native_lsp` can select that IDE's
`bin64\DelphiLSP.exe` when the matching compiler DLL exists there. The server
checks executable/DLL architecture and selected IDE target DCU paths.

Check `delphi_status` before relying on a result: native startup and project
indexing can have different readiness states. Use `index_only: true` for an
explicitly indexed session without native semantic navigation.

## Agent workflow and stable tool contract

1. `delphi_connect`: bind the workspace and IDE.
2. `delphi_status`: inspect native availability, index progress and restart budget.
3. `delphi_search`: locate candidate identifiers with `scope: project`, `index`
   (shared libraries), or `all`.
4. `delphi_open_document`: synchronize any unsaved source text without a disk write.
5. `delphi_navigation`: ask about the **original use site**, using zero-based UTF-16
   coordinates. Check `backend` and `approximate` in the response.
6. `delphi_reindex`: refresh isolated project snapshots after external edits or a
   branch switch. Include dependencies are tracked on refresh. After changing
   project defines, platform or paths, regenerate the IDE settings and reconnect;
   check `contextValid` and `requiresReconnect`. The same context is required in
   `index_only` mode. See [index context](../docs/INDEX-CONTEXT.md).

Tool names and result fields are documented in [MCP-CONTRACT.md](MCP-CONTRACT.md).
Additive fields are allowed within API version 2.x; existing tool names and field
meanings are retained. The implementation uses the official SDK's discovery,
schema validation, structured results and cancellation.

## Recovery and limits

The native backend restarts within the configured total session budget. Its
selected IDE/configuration and unsaved buffers are replayed. The watchdog also
detects a backend that does not answer a health request within the configured
timeout. Use longer timeouts for compiler models that legitimately need them.
Once the budget is exhausted, indexed fallback remains available. Reconnect to
reset the budget. Invalid IDE/project configuration is reported directly.

The index does not resolve overloads or scopes. New unsaved declarations are not
persisted in the index; fallback references are lexical token matches. Inspect
provenance and read current source before edits. Full limits are in the
[README](../README.md#limits-of-indexed-navigation).

## Verification

```powershell
python Tests\test-lsp-contract.py
python Tests\test-lsp-transport.py
python Tests\test-lsp-restart.py
& 'D:\Embarcadero RAD Studio\23.0\tools\delphi-lookup\.venv-mcp\Scripts\python.exe' Tests\test-lsp-mcp.py
```

The MCP tests use an actual SDK client, real project indexing and real DelphiLSP
navigation. The LSP contract tests cover Win32/Win64 compiler selection, crashes,
an intentionally suspended backend, replay of unsaved buffers, and Unicode paths.
