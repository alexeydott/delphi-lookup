param(
    [string]$Config = (Join-Path $PSScriptRoot 'local-index\sources.json'),
    [string]$PythonPath = 'python.exe',
    [switch]$Incremental,
    [switch]$InventoryOnly
)
$ErrorActionPreference = 'Stop'
$updater = Join-Path $PSScriptRoot 'Tools\index-local-sources.py'
if (-not (Test-Path -LiteralPath $updater)) { throw "Updater not found: $updater" }
if (-not (Test-Path -LiteralPath $Config)) {
    throw "Source configuration not found: $Config. Create it as described in docs\INDEX-UPDATE.md."
}
$previousHome = $env:DELPHI_LOOKUP_HOME
try {
    $env:DELPHI_LOOKUP_HOME = $PSScriptRoot
    $arguments = @($updater, '--config', $Config)
    if ($InventoryOnly) { $arguments += '--inventory-only' }
    elseif (-not $Incremental) { $arguments += '--force' }
    & $PythonPath @arguments
    if ($LASTEXITCODE) { throw "Index update failed (exit $LASTEXITCODE). Inspect local-index\progress.json; existing backups are retained." }
} finally {
    if ($null -eq $previousHome) { Remove-Item Env:\DELPHI_LOOKUP_HOME -ErrorAction SilentlyContinue }
    else { $env:DELPHI_LOOKUP_HOME = $previousHome }
}
