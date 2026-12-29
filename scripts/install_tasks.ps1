param(
    [string]$AppDir = ""
)

$ErrorActionPreference = "Stop"
$utf8 = New-Object -TypeName System.Text.UTF8Encoding -ArgumentList $false
[Console]::OutputEncoding = $utf8
$OutputEncoding = $utf8
chcp.com 65001 | Out-Null

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
if (-not $AppDir) { $AppDir = Split-Path -Parent $scriptDir }

$powershell = Join-Path $env:SystemRoot "System32\WindowsPowerShell\v1.0\powershell.exe"
$schtasks = Join-Path $env:SystemRoot "System32\schtasks.exe"
$runScript = Join-Path $AppDir "scripts\run.ps1"
$backupScript = Join-Path $AppDir "scripts\backup.ps1"

$appCommand = "`"$powershell`" -NoProfile -NonInteractive -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$runScript`""
& $schtasks /Create /F /TN "PrintShop-App" /TR $appCommand /SC ONLOGON
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

$backupCommand = "`"$powershell`" -NoProfile -NonInteractive -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$backupScript`""
& $schtasks /Create /F /TN "PrintShop-Backup" /TR $backupCommand /SC DAILY /ST 23:30
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Write-Host "Scheduled tasks registered: PrintShop-App (at logon), PrintShop-Backup (daily 23:30)."
