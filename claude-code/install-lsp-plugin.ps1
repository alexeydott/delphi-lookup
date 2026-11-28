param(
    [Parameter(Mandatory=$true)][string]$ServerPath,
    [Parameter(Mandatory=$true)][string]$DatabasePath,
    [string]$DelphiRoot = 'D:\Embarcadero RAD Studio\23.0',
    [string]$SettingsFile,
    [string]$Python,
    [string]$StateHome,
    [ValidateRange(0,20)][int]$NativeRestartAttempts = 3,
    [ValidateRange(1,300)][int]$NativeTimeout = 20,
    [ValidateRange(0,3600)][int]$NativeHealthInterval = 30,
    [string]$PluginDir = (Join-Path $env:USERPROFILE '.claude\skills\delphi-lsp')
)
$ErrorActionPreference = 'Stop'
if (-not [IO.Path]::IsPathRooted($ServerPath) -or -not (Test-Path -LiteralPath $ServerPath)) {
    throw 'ServerPath must be an existing absolute executable path'
}
if (-not [IO.Path]::IsPathRooted($DatabasePath)) { throw 'DatabasePath must be absolute' }
$pluginRoot = Join-Path $PluginDir 'plugins\delphi-lsp'
$manifestDir = Join-Path $pluginRoot '.claude-plugin'
New-Item -ItemType Directory -Force $manifestDir | Out-Null
New-Item -ItemType Directory -Force (Join-Path $PluginDir '.claude-plugin') | Out-Null
Copy-Item "$PSScriptRoot\plugin\marketplace.json" (Join-Path $PluginDir '.claude-plugin\marketplace.json') -Force
# Claude rejects whitespace in an LSP command. Keep paths in Unicode environment
# variables and use an ASCII batch wrapper, without reconstructing shell paths.
$launcher = Join-Path $pluginRoot 'launch.cmd'
$line = '"%DELPHI_LOOKUP_SERVER%" --hybrid --database "%DELPHI_LOOKUP_DATABASE%" --delphi-root "%DELPHI_LOOKUP_IDE%"'
$line += " --native-restart-attempts $NativeRestartAttempts --native-timeout $NativeTimeout --native-health-interval $NativeHealthInterval"
if ($SettingsFile) {
    if (-not [IO.Path]::IsPathRooted($SettingsFile) -or -not (Test-Path -LiteralPath $SettingsFile)) {
        throw 'SettingsFile must be an existing absolute project configuration path'
    }
    $line += ' --settings "%DELPHI_LOOKUP_SETTINGS%"'
}
if ($StateHome) { $line += ' --state-home "%DELPHI_LOOKUP_STATE%"' }
[IO.File]::WriteAllText($launcher, "@echo off`r`nsetlocal DisableDelayedExpansion`r`n$line`r`nexit /b %errorlevel%`r`n", [Text.Encoding]::ASCII)
$serverEnv = @{
    DELPHI_LOOKUP_SERVER=$ServerPath
    DELPHI_LOOKUP_DATABASE=$DatabasePath
    DELPHI_LOOKUP_IDE=$DelphiRoot
}
if ($SettingsFile) { $serverEnv.DELPHI_LOOKUP_SETTINGS = $SettingsFile }
if ($Python) { $serverEnv.DELPHI_LOOKUP_PYTHON = $Python }
if ($StateHome) { $serverEnv.DELPHI_LOOKUP_STATE = $StateHome }
$config = [ordered]@{
    name = 'delphi-lsp'; version = '2.0.0'; author = @{name='delphi-lookup'}
    description = 'Native DelphiLSP navigation with project and shared index search'
    lspServers = @{delphi = [ordered]@{
        command = (Join-Path $env:SystemRoot 'System32\cmd.exe'); args = @('/d', '/c', $launcher)
        env = $serverEnv
        extensionToLanguage = @{'.pas'='pascal'; '.dpr'='pascal'; '.dpk'='pascal'; '.inc'='pascal'}
        startupTimeout = 45000
    }}
}
$manifest = Join-Path $manifestDir 'plugin.json'
if (Test-Path $manifest) { Copy-Item $manifest "$manifest.bak" -Force }
$json = $config | ConvertTo-Json -Depth 20
[IO.File]::WriteAllText($manifest, $json, [Text.UTF8Encoding]::new($false))
Write-Output "Generated plugin: $pluginRoot"
Write-Output 'Validate with: claude plugin validate <plugin directory>'
Write-Output "Register this local marketplace with: claude plugin marketplace add $PluginDir"
Write-Output 'Enable delphi-lsp@delphi-lsp-marketplace and restart Claude Code.'
