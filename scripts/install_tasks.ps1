param(
    [string]$AppDir = (Split-Path -Parent $PSScriptRoot)
)

$ErrorActionPreference = "Stop"
$powershell = Join-Path $env:SystemRoot "System32\WindowsPowerShell\v1.0\powershell.exe"
$runScript = Join-Path $AppDir "scripts\run.ps1"
$backupScript = Join-Path $AppDir "scripts\backup.ps1"

$appAction = New-ScheduledTaskAction `
    -Execute $powershell `
    -Argument "-NoProfile -NonInteractive -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$runScript`""
$appTrigger = New-ScheduledTaskTrigger -AtLogOn
$appSettings = New-ScheduledTaskSettingsSet `
    -Hidden `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries `
    -StartWhenAvailable `
    -RestartCount 999 `
    -RestartInterval (New-TimeSpan -Minutes 1) `
    -ExecutionTimeLimit ([TimeSpan]::Zero)
Register-ScheduledTask `
    -TaskName "PrintShop-App" `
    -Action $appAction `
    -Trigger $appTrigger `
    -Settings $appSettings `
    -Description "Printly shop app on loopback 127.0.0.1:8000" `
    -Force | Out-Null

$backupAction = New-ScheduledTaskAction `
    -Execute $powershell `
    -Argument "-NoProfile -NonInteractive -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$backupScript`""
$backupTrigger = New-ScheduledTaskTrigger -Daily -At 23:30
$backupSettings = New-ScheduledTaskSettingsSet `
    -Hidden `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries `
    -StartWhenAvailable `
    -RestartCount 3 `
    -RestartInterval (New-TimeSpan -Minutes 5)
Register-ScheduledTask `
    -TaskName "PrintShop-Backup" `
    -Action $backupAction `
    -Trigger $backupTrigger `
    -Settings $backupSettings `
    -Description "Printly nightly SQLite snapshot and off-machine copy" `
    -Force | Out-Null

Write-Host "Scheduled tasks registered: PrintShop-App (at logon), PrintShop-Backup (daily 23:30)."
