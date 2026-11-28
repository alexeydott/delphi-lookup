param([string]$Indexer = (Join-Path $PSScriptRoot '..\delphi-indexer.exe'))
$ErrorActionPreference = 'Stop'
$sqlite = Join-Path $PSScriptRoot '..\bin\sqlite3.exe'
$fixture = Join-Path $env:TEMP ('delphi-lookup-filter-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $fixture | Out-Null
$db = Join-Path $fixture 'test.db'
$manifest = Join-Path $fixture 'selected.txt'
$keep = Join-Path $fixture 'Keep.pas'
$drop = Join-Path $fixture 'Drop.pas'
[IO.File]::WriteAllText($keep, 'unit Keep; interface type TFilterKeep = class end; implementation end.')
[IO.File]::WriteAllText($drop, 'unit Drop; interface type TFilterDrop = class end; implementation end.')
$previousManifest = $env:DELPHI_LOOKUP_FILE_LIST
try {
    # First build uses the hybrid scanner. The unselected source must be absent.
    [IO.File]::WriteAllText($manifest, $keep.ToUpperInvariant())
    $env:DELPHI_LOOKUP_FILE_LIST = $manifest
    & $Indexer $fixture --database $db --category user *> (Join-Path $fixture 'initial.log')
    if ($LASTEXITCODE -ne 0) { throw 'Initial indexing failed' }
    $names = & $sqlite $db "SELECT name FROM symbols WHERE name LIKE 'TFilter%' ORDER BY name;"
    if (($names -join ',') -ne 'TFilterKeep') { throw "Unexpected initial symbols: $names" }

    # Incremental indexing must add a newly selected file in a new subfolder.
    $subfolder = Join-Path $fixture 'Nested'
    New-Item -ItemType Directory -Path $subfolder | Out-Null
    $nested = Join-Path $subfolder 'Nested.pas'
    [IO.File]::WriteAllText($nested, 'unit Nested; interface type TFilterNested = class end; implementation end.')
    [IO.File]::WriteAllText($manifest, $keep + "`n" + $nested)
    & $Indexer $fixture --database $db --category user *> (Join-Path $fixture 'incremental.log')
    if ($LASTEXITCODE -ne 0) { throw 'Incremental indexing failed' }
    $names = & $sqlite $db "SELECT name FROM symbols WHERE name LIKE 'TFilter%' ORDER BY name;"
    if (($names -join ',') -ne 'TFilterKeep,TFilterNested') { throw "Unexpected incremental symbols: $names" }

    # Changing the manifest must remove previously indexed, now excluded sources.
    [IO.File]::WriteAllText($manifest, '')
    & $Indexer $fixture --database $db --category user *> (Join-Path $fixture 'excluded.log')
    if ($LASTEXITCODE -ne 0) { throw 'Excluded-file cleanup failed' }
    $count = & $sqlite $db 'SELECT COUNT(*) FROM symbols;'
    if ($count -ne '0') { throw "Excluded symbols remain: $count" }
    Write-Output "PASS: hybrid discovery, case-insensitive paths, incremental discovery and excluded-file cleanup ($fixture)"
} finally {
    $env:DELPHI_LOOKUP_FILE_LIST = $previousManifest
}
