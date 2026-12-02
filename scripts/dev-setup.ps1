# Sets up a development environment on Windows: Python env, frontend, build.
# Run from PowerShell:  powershell -ExecutionPolicy Bypass -File scripts\dev-setup.ps1
$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..")

# Always use this project's own .venv, even if UV_PROJECT_ENVIRONMENT is set globally.
$env:UV_PROJECT_ENVIRONMENT = Join-Path (Get-Location) ".venv"

function Need($cmd, $hint) {
    if (-not (Get-Command $cmd -ErrorAction SilentlyContinue)) {
        Write-Error "Amberkit needs $cmd. $hint"
    }
}
Need uv "Install it from https://docs.astral.sh/uv/getting-started/installation/"
Need npm "Install Node.js 20 or newer from https://nodejs.org/"

Write-Host "--- Python environment"
uv sync --extra desktop --extra runtime --extra convert --extra vsjetpack
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Write-Host "--- Frontend packages"
Push-Location frontend
npm ci
if ($LASTEXITCODE -ne 0) { Pop-Location; exit $LASTEXITCODE }

Write-Host "--- Building the interface"
npm run build
if ($LASTEXITCODE -ne 0) { Pop-Location; exit $LASTEXITCODE }
Pop-Location

Write-Host ""
Write-Host "Ready. Start Amberkit with: scripts\run.ps1"
