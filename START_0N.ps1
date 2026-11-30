$ErrorActionPreference = 'Stop'
$python = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python)) { throw 'Wybierz interpreter w PyCharm.' }
& $python (Join-Path $PSScriptRoot 'run_studio.py') @args
exit $LASTEXITCODE
