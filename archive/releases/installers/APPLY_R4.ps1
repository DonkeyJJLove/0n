[CmdletBinding()]
param(
    [string]$Target = (Join-Path ([Environment]::GetFolderPath([Environment+SpecialFolder]::UserProfile)) 'PycharmProjects\0!n'),
    [switch]$Apply
)

$ErrorActionPreference = 'Stop'
$installer = Join-Path $PSScriptRoot 'install_upgrade.py'
$pythonExe = Join-Path $Target '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $pythonExe -PathType Leaf)) {
    $pythonExe = (Get-Command python -ErrorAction Stop).Source
}
if (-not (Test-Path -LiteralPath $installer -PathType Leaf)) {
    throw 'Brak install_upgrade.py obok skryptu. Rozpakuj kompletny pakiet R4.'
}

& $pythonExe $installer --target $Target
if ($LASTEXITCODE -ne 0) { throw 'Dry-run wykryl konflikt lub blad. Aktualizacja nie zostala wykonana.' }
if ($Apply) {
    & $pythonExe $installer --target $Target --apply
    if ($LASTEXITCODE -ne 0) { throw 'Instalator zakonczyl sie bledem. Sprawdz raport i dziennik kopii.' }
    Write-Host 'R4 zastosowane. Uruchom run_studio.py w dotychczasowym projekcie PyCharm.'
} else {
    Write-Host 'To byl dry-run. Aby zastosowac pokazany plan, uruchom ten skrypt z -Apply.'
}
