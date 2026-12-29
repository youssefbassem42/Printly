param(
    [string]$AppDir = "",
    [string]$LogDir = "C:\printshop\logs",
    [string]$SnapshotDir = "",
    [string]$OffsiteDir = ""
)

$ErrorActionPreference = "Stop"
$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
if (-not $AppDir) { $AppDir = Split-Path -Parent $scriptDir }
$effectiveLogDir = if ($env:SHOP_LOG_DIR) { $env:SHOP_LOG_DIR } else { $LogDir }
New-Item -ItemType Directory -Force -Path $effectiveLogDir | Out-Null

$python = Join-Path $AppDir ".venv\Scripts\python.exe"
if (-not (Test-Path $python)) {
    throw "Python environment not found. Run scripts\setup.ps1 first."
}

$backupScript = Join-Path $scriptDir "backup.py"
$logFile = Join-Path $effectiveLogDir "backup.log"
$arguments = @()
if ($SnapshotDir) { $arguments += @("--snapshot-dir", $SnapshotDir) }
if ($OffsiteDir) { $arguments += @("--offsite-dir", $OffsiteDir) }

& $python $backupScript @arguments *>> $logFile
exit $LASTEXITCODE
