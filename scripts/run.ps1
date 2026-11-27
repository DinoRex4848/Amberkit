# Starts Amberkit from the development environment. Extra arguments are passed on,
# for example: scripts\run.ps1 serve --token dev
Set-Location (Join-Path $PSScriptRoot "..")
& .\.venv\Scripts\amberkit.exe @args
exit $LASTEXITCODE
