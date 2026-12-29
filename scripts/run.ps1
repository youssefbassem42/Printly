param(
    [string]$AppDir = (Split-Path -Parent $PSScriptRoot),
    [string]$DataDir = "C:\printshop\data",
    [string]$LogDir = "C:\printshop\logs",
    [string]$Listen = "127.0.0.1:8000",
    [switch]$NoBrowser
)

$ErrorActionPreference = "Stop"
Set-Location $AppDir
New-Item -ItemType Directory -Force -Path $DataDir, $LogDir | Out-Null

$envFile = Join-Path $AppDir ".env"
if (-not (Test-Path $envFile)) {
    if (-not $env:SHOP_DATA_DIR) { $env:SHOP_DATA_DIR = $DataDir }
    if (-not $env:SHOP_FILES_DIR) { $env:SHOP_FILES_DIR = $env:SHOP_DATA_DIR }
    if (-not $env:SHOP_LOG_DIR) { $env:SHOP_LOG_DIR = $LogDir }
}
if (-not $env:DJANGO_SETTINGS_MODULE) { $env:DJANGO_SETTINGS_MODULE = "config.settings.local" }

$waitress = Join-Path $AppDir ".venv\Scripts\waitress-serve.exe"
if (-not (Test-Path $waitress)) {
    throw "waitress is not installed. Run scripts\setup.ps1 first."
}

$stdoutLog = Join-Path $LogDir "app.out.log"
$stderrLog = Join-Path $LogDir "app.err.log"
$process = Start-Process -FilePath $waitress `
    -ArgumentList @("--listen=$Listen", "config.wsgi:application") `
    -WorkingDirectory $AppDir `
    -WindowStyle Hidden `
    -RedirectStandardOutput $stdoutLog `
    -RedirectStandardError $stderrLog `
    -PassThru

$url = "http://$Listen/"
$loginUrl = "${url}login/"
$ready = $false
for ($attempt = 0; $attempt -lt 60; $attempt++) {
    if ($process.HasExited) { break }
    try {
        $response = Invoke-WebRequest -Uri $loginUrl -UseBasicParsing -TimeoutSec 2
        if ($response.StatusCode -eq 200) {
            $ready = $true
            break
        }
    } catch {
        Start-Sleep -Milliseconds 500
    }
}

if ($ready -and -not $NoBrowser) {
    Start-Process $url
}

if ($process.HasExited) {
    exit $process.ExitCode
}
$process.WaitForExit()
exit $process.ExitCode
