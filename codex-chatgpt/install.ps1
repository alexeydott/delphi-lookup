param(
    [string]$DelphiRoot = 'D:\Embarcadero RAD Studio\23.0',
    [string]$InstallDir = 'D:\Embarcadero RAD Studio\23.0\tools\delphi-lookup',
    [string]$Python = 'python.exe',
    [switch]$SkipBuild,
    [switch]$ManualConfiguration
)
$ErrorActionPreference = 'Stop'
$repo = Split-Path $PSScriptRoot
if (-not $SkipBuild) {
    & "$repo\Tools\build-local.ps1" -DelphiRoot $DelphiRoot -InstallDir $InstallDir -Install
}
if ($ManualConfiguration) {
    & "$repo\Tools\install-agent-integrations.ps1" -InstallDir $InstallDir -Python $Python
} else {
    & "$repo\Tools\install-agent-integrations.ps1" -InstallDir $InstallDir -Python $Python -Codex
}
$runtime = Join-Path $InstallDir '.venv-mcp\Scripts\python.exe'
$entry = Join-Path $InstallDir 'LSP\mcp_bridge.py'
$settings = [ordered]@{
    name = 'delphi-lookup'; transport = 'stdio'; command = $runtime
    args = @($entry, '--lookup-home', $InstallDir)
    env = @{}
    tool_timeout_sec = 300
}
$reference = Join-Path $InstallDir 'codex-chatgpt-mcp.json'
[IO.File]::WriteAllText($reference, ($settings | ConvertTo-Json -Depth 10), [Text.UTF8Encoding]::new($false))
Write-Output "MCP connection fields: $reference"
Write-Output 'Codex and ChatGPT Desktop on this Codex host share the MCP configuration.'
Write-Output 'Restart the client/server connection, check /mcp, then call delphi_connect with the workspace and matching IDE settings.'
