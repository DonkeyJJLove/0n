<#
.SYNOPSIS
Plans or applies LION Polyhedral Studio R6 to the existing PyCharm project.
.EXAMPLE
.\APPLY_R6.ps1
.EXAMPLE
.\APPLY_R6.ps1 -Apply
.EXAMPLE
.\APPLY_R6.ps1 -Target 'D:\LION\LION_POLYHEDRAL_ARTIFACT_R1' -Apply
.NOTES
Run from the unpacked release folder. PowerShell requires the .\ prefix for
scripts in the current directory. Close the Studio process before applying.
#>
[CmdletBinding()]
param(
    [string]$Target = (Join-Path ([Environment]::GetFolderPath([Environment+SpecialFolder]::UserProfile)) 'PycharmProjects\0!n'),
    [switch]$Apply
)

$ErrorActionPreference = 'Stop'
$installer = Join-Path $PSScriptRoot 'install_upgrade.py'
$pythonExe = Join-Path $Target '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $installer -PathType Leaf)) {
    throw 'Brak install_upgrade.py obok skryptu. Rozpakuj kompletny pakiet R6.'
}
if (-not (Test-Path -LiteralPath $pythonExe -PathType Leaf)) {
    $pythonExe = (Get-Command python -ErrorAction Stop).Source
}

Write-Host 'LION Studio R6: odczyt i weryfikacja planu aktualizacji.'
& $pythonExe $installer --target $Target
if ($LASTEXITCODE -ne 0) {
    throw 'Dry-run wykryl konflikt lub blad. Niczego nie zastosowano. Zachowaj lokalne wersje wskazanych plikow i scal zmiany przed ponowieniem.'
}
if ($Apply) {
    & $pythonExe $installer --target $Target --apply
    if ($LASTEXITCODE -ne 0) {
        throw 'Instalator zakonczyl sie bledem. Sprawdz raport i dziennik kopii przed ponowieniem.'
    }
    Write-Host ('R6 zastosowane. W PyCharm uruchom: ' + (Join-Path $Target 'run_studio.py'))
    Write-Host 'W przegladarce odswiez Studio przez Ctrl+F5, aby wczytac nowy interfejs.'
} else {
    Write-Host 'To byl tylko dry-run. Zastosowanie planu: .\APPLY_R6.ps1 -Apply'
}
