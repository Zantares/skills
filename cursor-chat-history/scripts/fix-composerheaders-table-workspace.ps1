# Windows PowerShell 5.1+. Read-only unless -Apply is explicitly supplied.
param(
  [Parameter(Mandatory=$true)][string]$OldId,
  [Parameter(Mandatory=$true)][string]$NewId,
  [string]$DataRoot = '',
  [string]$OldFolderUri = '',
  [switch]$Apply
)
$ErrorActionPreference = 'Stop'
$python = Join-Path $env:LOCALAPPDATA 'Programs\Python\Python312\python.exe'
if (!(Test-Path -LiteralPath $python)) {
  $python = (Get-Command python.exe -ErrorAction Stop).Source
}
if (!$DataRoot) {
  $roots = @(Get-ChildItem -Path $env:APPDATA,$env:LOCALAPPDATA -Directory | Where-Object {
    (Test-Path -LiteralPath (Join-Path $_.FullName 'User\globalStorage\state.vscdb')) -and
    (Test-Path -LiteralPath (Join-Path $_.FullName "User\workspaceStorage\$NewId\workspace.json"))
  })
  if ($roots.Count -ne 1) { throw 'Specify a unique -DataRoot.' }
  $DataRoot = $roots[0].FullName
}
$options = @('-B',(Join-Path $PSScriptRoot 'repair_workspace.py'),'--root',$DataRoot,'--old',$OldId,'--new',$NewId)
if ($OldFolderUri) { $options += @('--old-folder',$OldFolderUri) }
if ($Apply) { $options += '--apply' }
& $python @options
exit $LASTEXITCODE
