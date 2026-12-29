param(
    [string]$AppDir = "",
    [string]$DataDir = "C:\printshop\data",
    [string]$LogDir = "C:\printshop\logs"
)

$ErrorActionPreference = "Stop"
$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
if (-not $AppDir) { $AppDir = Split-Path -Parent $scriptDir }
Set-Location $AppDir
New-Item -ItemType Directory -Force -Path $DataDir, $LogDir | Out-Null

$venvPython = Join-Path $AppDir ".venv\Scripts\python.exe"
if (-not (Test-Path $venvPython)) {
    python -m venv .venv
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}

$envFile = Join-Path $AppDir ".env"
if (-not (Test-Path $envFile)) {
    $secretBytes = 1..48 | ForEach-Object { [byte](Get-Random -Minimum 0 -Maximum 256) }
    $secret = [Convert]::ToBase64String($secretBytes)
    @(
        "DJANGO_SECRET_KEY=$secret"
        "DJANGO_DEBUG=False"
        "DJANGO_ALLOWED_HOSTS=127.0.0.1,localhost"
        "DJANGO_CSRF_TRUSTED_ORIGINS="
        "SHOP_DATA_DIR=$DataDir"
        "SHOP_FILES_DIR=$DataDir"
        "SHOP_LOG_DIR=$LogDir"
        "SHOP_DEMO_BANNER=False"
        "DESIGN_UPLOAD_ENABLED=False"
        "SHOP_OFFSITE_DIR="
    ) | Set-Content -Path $envFile -Encoding ASCII
}

$env:SHOP_DATA_DIR = $DataDir
$env:SHOP_FILES_DIR = $DataDir
$env:SHOP_LOG_DIR = $LogDir

& $venvPython -m pip install -r requirements.txt
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

& $venvPython manage.py migrate --noinput
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

& $venvPython manage.py seed_demo
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

& $venvPython manage.py create_operator
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

$identity = [Security.Principal.WindowsIdentity]::GetCurrent()
$principal = New-Object Security.Principal.WindowsPrincipal($identity)
if ($principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    & (Join-Path $scriptDir "install_tasks.ps1") -AppDir $AppDir
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
} else {
    Write-Warning "Run scripts\install_tasks.ps1 from an elevated PowerShell to register PrintShop-App and PrintShop-Backup."
}

Write-Host "Setup complete. Start the shop app with scripts\run.ps1."
