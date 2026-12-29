param(
    [string]$AppDir = (Split-Path -Parent $PSScriptRoot),
    [string]$LogDir = "C:\printshop\logs",
    [string]$SnapshotDir = "",
    [string]$OffsiteDir = ""
)

$ErrorActionPreference = "Stop"
$effectiveLogDir = if ($env:SHOP_LOG_DIR) { $env:SHOP_LOG_DIR } else { $LogDir }
New-Item -ItemType Directory -Force -Path $effectiveLogDir | Out-Null

$python = Join-Path $AppDir ".venv\Scripts\python.exe"
if (-not (Test-Path $python)) {
    throw "Python environment not found. Run scripts\setup.ps1 first."
}

$backupScript = Join-Path $PSScriptRoot "backup.py"
$logFile = Join-Path $effectiveLogDir "backup.log"
$arguments = @()
if ($SnapshotDir) { $arguments += @("--snapshot-dir", $SnapshotDir) }
if ($OffsiteDir) { $arguments += @("--offsite-dir", $OffsiteDir) }

& $python $backupScript @arguments *>> $logFile
exit $LASTEXITCODE
