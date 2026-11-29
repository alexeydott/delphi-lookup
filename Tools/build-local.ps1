param(
    [string]$DelphiRoot = 'D:\Embarcadero RAD Studio\23.0',
    [string]$InstallDir = 'D:\Embarcadero RAD Studio\23.0\tools\delphi-lookup',
    [switch]$Install
)
$ErrorActionPreference = 'Stop'
$repo = Split-Path $PSScriptRoot
$output = Join-Path $repo 'Win64\Release'
New-Item -ItemType Directory -Force $output | Out-Null
Push-Location $repo
try {
    if (-not (Test-Path 'DelphiAST\Source\DelphiAST.pas')) {
        throw 'Initialize dependencies first: git submodule update --init --recursive'
    }
    foreach ($name in @('delphi-indexer', 'delphi-lookup', 'delphi-lsp-server', 'ASTCoverage')) {
        $source = if ($name -eq 'ASTCoverage') { 'Tests\ASTCoverage.dpr' } else { "$name.dpr" }
        $resource = $name.Replace('-', '_') + '.res'
        if (Test-Path "$name.res") { Copy-Item "$name.res" $resource -Force }
        $command = '"{0}\bin\rsvars.bat" && dcc64 -B -DRELEASE --codepage:65001 -NSSystem;System.Win;Winapi;Xml;Data;Datasnap;Web;Soap;Vcl -IDelphiAST\Source\SimpleParser -U.;DelphiAST\Source;DelphiAST\Source\SimpleParser;ParameterMAX;LSP "-E{1}" "-N0{1}" "{2}"' -f $DelphiRoot,$output,$source
        & cmd.exe /d /c $command *> "$output\$name-build.log"
        if ($LASTEXITCODE) { throw "Build failed: $output\$name-build.log" }
        $exe = if ($name -eq 'ASTCoverage') { 'Tests\ASTCoverage.exe' } else { "$name.exe" }
        Copy-Item "$output\$name.exe" $exe -Force
    }
    if ($Install) {
        New-Item -ItemType Directory -Force $InstallDir | Out-Null
        $backup = Join-Path $InstallDir ('backups\' + (Get-Date -Format 'yyyyMMdd-HHmmss'))
        New-Item -ItemType Directory -Force $backup | Out-Null
        foreach ($name in @('delphi-indexer.exe','delphi-lookup.exe','delphi-lsp-server.exe','sqlite3.dll','vec0.dll')) {
            $dest = Join-Path $InstallDir $name
            if (Test-Path $dest) { Copy-Item $dest $backup }
            $source = if ($name.EndsWith('.dll')) { Join-Path $repo "bin\$name" } else { Join-Path $repo $name }
            Copy-Item $source $dest -Force
            if ((Get-FileHash $source).Hash -ne (Get-FileHash $dest).Hash) { throw "Copy mismatch: $name" }
        }
        New-Item -ItemType Directory -Force "$InstallDir\Tools" | Out-Null
        Copy-Item "$PSScriptRoot\index-local-sources.py" "$InstallDir\Tools" -Force
        Copy-Item "$PSScriptRoot\Update-Index.ps1" $InstallDir -Force
        Copy-Item "$PSScriptRoot\write-index-context.py" "$InstallDir\Tools" -Force
        New-Item -ItemType Directory -Force "$InstallDir\LSP" | Out-Null
        Copy-Item "$repo\LSP\*.py" "$InstallDir\LSP" -Force
        Copy-Item "$repo\LSP\requirements-mcp.txt" "$InstallDir\LSP" -Force
        Copy-Item "$repo\AGENTS.md" $InstallDir -Force
        New-Item -ItemType Directory -Force "$InstallDir\docs" | Out-Null
        Copy-Item "$repo\docs\INDEX-CONTEXT.md" "$InstallDir\docs" -Force
        Copy-Item "$repo\docs\SOURCE-RANGES.md" "$InstallDir\docs" -Force
        Copy-Item "$repo\docs\SCOPE-GRAPH.md" "$InstallDir\docs" -Force
        Copy-Item "$repo\docs\MEMORY.md" "$InstallDir\docs" -Force
        Copy-Item "$repo\docs\INDEX-UPDATE.md" "$InstallDir\docs" -Force
        Copy-Item "$repo\docs\AST-COVERAGE.md" "$InstallDir\docs" -Force
        New-Item -ItemType Directory -Force "$InstallDir\DelphiAST" | Out-Null
        Copy-Item "$repo\DelphiAST\SOURCE-RANGES.md" "$InstallDir\DelphiAST" -Force
        Copy-Item "$repo\DelphiAST\SCOPE-GRAPH.md" "$InstallDir\DelphiAST" -Force
        Copy-Item "$repo\DelphiAST\MEMORY.md" "$InstallDir\DelphiAST" -Force
        Copy-Item "$repo\DelphiAST\LANGUAGE-FEATURES.md" "$InstallDir\DelphiAST" -Force
        Write-Output "Installed to $InstallDir; backup: $backup"
    }
} finally { Pop-Location }
