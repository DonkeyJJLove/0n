#requires -Version 5.1
<#
.SYNOPSIS
Plans or applies 0!n Studio R8_1 from a complete, unpacked release folder.
.EXAMPLE
.\APPLY_R8_1.ps1
.EXAMPLE
.\APPLY_R8_1.ps1 -Apply
.EXAMPLE
.\APPLY_R8_1.ps1 -Target 'D:\Projects\0!n' -PythonExe 'D:\Python312\python.exe' -Apply
.NOTES
Close Studio and save PyCharm edits before applying. The plan is read-only for
project files. Application requires -Apply, checks conflicts, saves exact backups
and verifies all managed hashes. No administrator rights needed. The script never
changes the execution policy.
#>
[CmdletBinding()]
param(
    [string]$Target = (Join-Path ([Environment]::GetFolderPath([Environment+SpecialFolder]::UserProfile)) 'PycharmProjects\0!n'),
    [string]$PythonExe = '',
    [string]$LogRoot = (Join-Path ([IO.Path]::GetTempPath()) '0n-studio-upgrade-r8-1'),
    [switch]$Apply
)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$ResultCode = 1
$TranscriptStarted = $false
$OldPythonUtf8 = $env:PYTHONUTF8
$OldPythonEncoding = $env:PYTHONIOENCODING
$OldConsoleEncoding = [Console]::OutputEncoding
$RunDir = $null

function Find-StudioPython {
    $Candidates = @()
    if ($PythonExe) {
        $Candidates += [pscustomobject]@{Exe=$PythonExe; Prefix=@()}
    } else {
        $Venv = Join-Path $Target '.venv\Scripts\python.exe'
        if (Test-Path -LiteralPath $Venv -PathType Leaf) {
            $Candidates += [pscustomobject]@{Exe=$Venv; Prefix=@()}
        }
        foreach ($Name in @('py.exe', 'python.exe', 'python3.exe')) {
            $Command = Get-Command $Name -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
            if ($null -ne $Command) {
                $Prefix = @()
                if ($Name -eq 'py.exe') { $Prefix = @('-3') }
                $Candidates += [pscustomobject]@{Exe=$Command.Source; Prefix=$Prefix}
            }
        }
    }
    foreach ($Candidate in $Candidates) {
        $SavedPreference = $ErrorActionPreference
        try {
            $ErrorActionPreference = 'Continue'
            $ProbeArgs = @($Candidate.Prefix) + @('-B', '-c', 'import sys; print(sys.executable); sys.exit(0 if sys.version_info >= (3, 11) else 9)')
            $Probe = @(& $Candidate.Exe @ProbeArgs 2>$null)
            $ProbeExit = $LASTEXITCODE
            if ($ProbeExit -eq 0 -and $Probe.Count -gt 0) {
                $Resolved = ([string]$Probe[-1]).Trim()
                if (Test-Path -LiteralPath $Resolved -PathType Leaf) { return $Resolved }
            }
        } catch {
            # Continue to the next actual interpreter, ignoring broken aliases.
        } finally { $ErrorActionPreference = $SavedPreference }
    }
    throw 'Brak Python >= 3.11. Podaj -PythonExe ze sciezka do interpretera ustawionego w PyCharm.'
}

function Invoke-StudioInstaller {
    param([string[]]$Arguments, [string]$LogName)
    $SavedPreference = $ErrorActionPreference
    try {
        # Windows PowerShell 5.1 represents native stderr as error records.
        $ErrorActionPreference = 'Continue'
        $Captured = @(& $script:ResolvedPython @Arguments 2>&1)
        $NativeExit = $LASTEXITCODE
    } finally { $ErrorActionPreference = $SavedPreference }
    $Lines = @($Captured | ForEach-Object { $_.ToString() })
    $Lines | Set-Content -LiteralPath (Join-Path $script:RunDir $LogName) -Encoding UTF8
    foreach ($Line in $Lines) { Write-Host $Line }
    if ($NativeExit -ne 0) { throw "Etap $LogName zakonczyl sie kodem $NativeExit. Sprawdz logi; nie wymuszaj nadpisania konfliktow." }
    return ($Lines -join "`n")
}

try {
    $env:PYTHONUTF8 = '1'
    $env:PYTHONIOENCODING = 'utf-8'
    [Console]::OutputEncoding = New-Object System.Text.UTF8Encoding($false)
    if (-not (Test-Path -LiteralPath $Target -PathType Container)) { throw "Brak projektu: $Target" }
    $Target = (Resolve-Path -LiteralPath $Target).ProviderPath
    if ($Apply) {
        $NormalizedTargetScript = ((Join-Path $Target 'run_studio.py').Replace('\', '/')).ToLowerInvariant()
        $ActiveStudio = @(Get-CimInstance Win32_Process -Filter "Name = 'python.exe' OR Name = 'pythonw.exe'" | Where-Object {
            $_.CommandLine -and ([string]$_.CommandLine).Replace('\', '/').ToLowerInvariant().Contains($NormalizedTargetScript)
        })
        if ($ActiveStudio.Count -gt 0) {
            $ActiveStudioIds = ($ActiveStudio | ForEach-Object { $_.ProcessId }) -join ', '
            throw "Studio nadal dziala dla tego projektu (PID: $ActiveStudioIds). Zatrzymaj jego Run w PyCharm przed aktualizacja."
        }
    }
    $Installer = Join-Path $PSScriptRoot 'install_upgrade.py'
    foreach ($Required in @($Installer, (Join-Path $PSScriptRoot 'UPGRADE_MANIFEST.json'), (Join-Path $PSScriptRoot 'run_studio.py'))) {
        if (-not (Test-Path -LiteralPath $Required -PathType Leaf)) { throw "Niekompletny pakiet R8_1: $Required" }
    }
    if ($Target.TrimEnd('\') -eq $PSScriptRoot.TrimEnd('\')) {
        throw 'Uruchom skrypt z rozpakowanego pakietu obok projektu. Nie rozpakowuj aktualizacji na istniejacy projekt.'
    }
    $ResolvedPython = Find-StudioPython
    $Stamp = (Get-Date -Format 'yyyyMMdd-HHmmss-fff') + '-' + ([guid]::NewGuid().ToString('N').Substring(0, 8))
    $RunDir = Join-Path ([IO.Path]::GetFullPath($LogRoot)) $Stamp
    if ($RunDir.StartsWith($Target.TrimEnd('\') + '\', [StringComparison]::OrdinalIgnoreCase)) {
        throw 'LogRoot musi byc poza aktualizowanym projektem.'
    }
    New-Item -ItemType Directory -Path $RunDir | Out-Null
    Start-Transcript -LiteralPath (Join-Path $RunDir 'transcript.log') | Out-Null
    $TranscriptStarted = $true
    Write-Host "0!n Studio R8_1 | Projekt: $Target"
    Write-Host "Python: $ResolvedPython"
    Write-Host "Logi: $RunDir"
    $PlanText = Invoke-StudioInstaller -Arguments @('-B', $Installer, '--target', $Target) -LogName '01-plan.json'
    $Plan = $PlanText | ConvertFrom-Json
    if (@($Plan.conflicts).Count -gt 0) { throw 'Konflikty plikow. Projekt nie zostal zmieniony.' }
    if ($Apply) {
        $null = Invoke-StudioInstaller -Arguments @('-B', $Installer, '--target', $Target, '--apply') -LogName '02-apply.log'
        $VerifyText = Invoke-StudioInstaller -Arguments @('-B', $Installer, '--target', $Target) -LogName '03-verify.json'
        $Verify = $VerifyText | ConvertFrom-Json
        if ($Verify.files_to_write -ne 0 -or @($Verify.conflicts).Count -gt 0) { throw 'Weryfikacja aktualizacji nie powiodla sie. Zachowaj logi i kopie zapasowe.' }
        Write-Host 'GOTOWE: wszystkie pliki zarzadzane sa zgodne z R8_1. Ponowny apply nie zmienia zgodnych plikow.'
        Write-Host "Kopie: $(Join-Path $Target '.lion-upgrade-backups')"
        Write-Host "W PyCharm uruchom: $(Join-Path $Target 'run_studio.py')"
        Write-Host 'Odswiez przegladarke przez Ctrl+F5.'
    } else {
        Write-Host "PLAN GOTOWY. Projekt bez zmian. Plikow do aktualizacji: $($Plan.files_to_write)."
        Write-Host 'Zastosowanie: .\APPLY_R8_1.ps1 -Apply (z tymi samymi opcjami -Target / -PythonExe, jesli ich uzyles).'
    }
    $ResultCode = 0
} catch {
    Write-Host "PRZERWANO: $($_.Exception.Message)" -ForegroundColor Red
    if ($RunDir) { Write-Host "Logi: $RunDir" }
} finally {
    if ($TranscriptStarted) { try { Stop-Transcript | Out-Null } catch { Write-Warning 'Nie udalo sie zamknac transkrypcji.' } }
    $env:PYTHONUTF8 = $OldPythonUtf8
    $env:PYTHONIOENCODING = $OldPythonEncoding
    [Console]::OutputEncoding = $OldConsoleEncoding
}
exit $ResultCode
