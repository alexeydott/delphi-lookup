param(
    [string]$InstallDir = 'D:\Embarcadero RAD Studio\23.0\tools\delphi-lookup',
    [string]$Python = 'python.exe',
    [switch]$Codex,
    [switch]$ClaudeMcp
)
$ErrorActionPreference = 'Stop'
$requirements = Join-Path (Split-Path $PSScriptRoot) 'LSP\requirements-mcp.txt'
if (-not (Test-Path (Join-Path $InstallDir 'LSP\mcp_bridge.py'))) { throw 'Run Tools\build-local.ps1 -Install first' }
$venv = Join-Path $InstallDir '.venv-mcp'
if (-not (Test-Path "$venv\Scripts\python.exe")) {
    & $Python -m venv $venv
    if ($LASTEXITCODE) { throw 'Cannot create MCP virtual environment' }
}
$runtime = Join-Path $venv 'Scripts\python.exe'
& $runtime -m pip install -r $requirements --disable-pip-version-check
if ($LASTEXITCODE) { throw 'MCP dependency installation failed' }
$entry = Join-Path $InstallDir 'LSP\mcp_bridge.py'
$backup = Join-Path $InstallDir ('backups\agents-' + (Get-Date -Format 'yyyyMMdd-HHmmss'))
New-Item -ItemType Directory -Force $backup | Out-Null
if ($Codex) {
    $codexRoot = if ($env:CODEX_HOME) { $env:CODEX_HOME } else { Join-Path $env:USERPROFILE '.codex' }
    $config = Join-Path $codexRoot 'config.toml'
    if (Test-Path $config) { Copy-Item -LiteralPath $config -Destination "$backup\codex-config.toml" }
    & codex mcp add delphi-lookup -- $runtime $entry --lookup-home $InstallDir
    if ($LASTEXITCODE) { throw 'Codex MCP registration failed' }
    # Allow a bounded native restart/replay cycle without changing other servers.
    & $runtime "$PSScriptRoot\configure-codex.py" $config --timeout 300
    if ($LASTEXITCODE) { throw 'Codex MCP timeout configuration failed' }
}
if ($ClaudeMcp) {
    $config = Join-Path $env:USERPROFILE '.claude.json'
    if (Test-Path $config) { Copy-Item -LiteralPath $config -Destination "$backup\claude-config.json" }
    & claude mcp get delphi-lookup *> $null
    if ($LASTEXITCODE -eq 0) {
        & claude mcp remove --scope user delphi-lookup
        if ($LASTEXITCODE) { throw 'Cannot update the existing Claude MCP registration' }
    }
    & claude mcp add --scope user delphi-lookup -- $runtime $entry --lookup-home $InstallDir
    if ($LASTEXITCODE) { throw 'Claude MCP registration failed; inspect the existing delphi-lookup entry before replacing it' }
}
Write-Output "MCP runtime: $runtime"
Write-Output 'Restart the client to load newly registered tools. Call delphi_connect with the workspace and matching IDE configuration.'
