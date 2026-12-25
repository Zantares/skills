# READ-ONLY: find app data roots (Cursor, Grok Build, other VS Code forks) and list
# their workspaceStorage ids + folder URIs. No fixed product name: a data root is any
# dir under %APPDATA% / %LOCALAPPDATA% containing User\globalStorage\state.vscdb.
# Usage: powershell -ExecutionPolicy Bypass -File .\discover-cursor-workspaces.ps1 [-DataRoot <dir>] [-PathFilter 'teng.lu']

param(
  [string]$DataRoot = '',
  [string]$PathFilter = ''
)

$ErrorActionPreference = 'Continue'

function Get-CandidateRoots {
  foreach ($base in @($env:APPDATA, $env:LOCALAPPDATA)) {
    if (-not $base -or -not (Test-Path $base)) { continue }
    Get-ChildItem $base -Directory -ErrorAction SilentlyContinue |
      Where-Object { Test-Path (Join-Path $_.FullName 'User\globalStorage\state.vscdb') } |
      ForEach-Object { $_.FullName }
  }
}

$roots = if ($DataRoot) { @($DataRoot) } else { @(Get-CandidateRoots) }
if ($roots.Count -eq 0) {
  Write-Host 'No data root found under %APPDATA% / %LOCALAPPDATA%. Locate <root>\User\globalStorage\state.vscdb manually and pass -DataRoot.'
}

foreach ($root in $roots) {
  $globalDb = Join-Path $root 'User\globalStorage\state.vscdb'
  $wsRoot = Join-Path $root 'User\workspaceStorage'
  $storageJson = Join-Path $root 'User\globalStorage\storage.json'

  Write-Host ''
  Write-Host "######## DataRoot=$root"
  if (-not (Test-Path $globalDb)) { Write-Host '  globalDb missing'; continue }
  $gi = Get-Item $globalDb
  Write-Host ("  globalDb size={0:N0} mtime={1}" -f $gi.Length, $gi.LastWriteTime)

  Write-Host '  === workspaces ==='
  Get-ChildItem $wsRoot -Directory -ErrorAction SilentlyContinue | ForEach-Object {
    $wj = Join-Path $_.FullName 'workspace.json'
    $db = Join-Path $_.FullName 'state.vscdb'
    if (-not (Test-Path $wj)) { return }
    $json = (Get-Content $wj -Raw).Trim()
    if ($PathFilter -and ($json -notlike "*$PathFilter*")) { return }
    $dbSize = if (Test-Path $db) { (Get-Item $db).Length } else { 0 }
    $mtime = if (Test-Path $db) { (Get-Item $db).LastWriteTime } else { $_.LastWriteTime }
    Write-Host ("  id={0}  db={1:N0}  mtime={2}" -f $_.Name, $dbSize, $mtime)
    Write-Host ("    {0}" -f $json)
  }

  if (Test-Path $storageJson) {
    Write-Host '  === storage.json profileAssociations.workspaces (subset) ==='
    try {
      $sj = Get-Content $storageJson -Raw | ConvertFrom-Json
      $sj.profileAssociations.workspaces.PSObject.Properties | ForEach-Object {
        if (-not $PathFilter -or $_.Name -like "*$PathFilter*") {
          Write-Host ("    {0} => {1}" -f $_.Name, $_.Value)
        }
      }
    } catch {
      Write-Host "    (parse failed: $_)"
    }
  }
}

Write-Host ''
Write-Host 'Pick the DataRoot of the app whose History is broken (plain VS Code roots have no chat data).'
Write-Host 'Pair OLD/NEW inside that root by same ssh-remote host + old/new path, then run:'
Write-Host '  fix-composerheaders-table-workspace.ps1 -OldId <OLD> -NewId <NEW> [-DataRoot <root>]'
