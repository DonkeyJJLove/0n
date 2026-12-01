#requires -Version 5.1
<#
.SYNOPSIS
Plans or applies 0!n Studio R9.1 from a complete, unpacked release folder.
.EXAMPLE
.\APPLY_R9_1.ps1
.EXAMPLE
.\APPLY_R9_1.ps1 -Apply
.EXAMPLE
.\APPLY_R9_1.ps1 -PythonExe (Join-Path (Join-Path ([Environment]::GetFolderPath([Environment+SpecialFolder]::UserProfile)) 'PycharmProjects\0!n') '.venv\Scripts\python.exe') -Apply
.NOTES
Close Studio, its separate LION Broker window, and save PyCharm edits before applying. The plan is read-only for
project files. Application requires -Apply, checks conflicts, saves exact backups
and verifies all managed hashes. The pinned browser copy and runtime profile are
prepared only in the verified Windows owner session; services are not started.
The prepared runtime profile targets PycharmProjects\0!n under the bound user profile;
other -Target locations may be inspected by a read-only file plan.
No administrator rights needed. The script never
changes the execution policy.
#>
[CmdletBinding()]
param(
    [string]$Target = (Join-Path ([Environment]::GetFolderPath([Environment+SpecialFolder]::UserProfile)) 'PycharmProjects\0!n'),
    [string]$PythonExe = '',
    [string]$LogRoot = (Join-Path ([IO.Path]::GetTempPath()) '0n-studio-upgrade-r9-1'),
    [switch]$Apply
)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$ResultCode = 1
$TranscriptStarted = $false
$OldPythonUtf8 = $env:PYTHONUTF8
$OldPythonEncoding = $env:PYTHONIOENCODING
$OldPythonPath = $env:PYTHONPATH
$FilesApplied = $false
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
        $BindingsPath = $env:LION_STUDIO_BINDINGS_FILE
        if ([string]::IsNullOrWhiteSpace($BindingsPath)) {
            $BindingsPath = Join-Path $Target 'configs\deployment-bindings.local.json'
        } elseif ([string]::IsNullOrEmpty([IO.Path]::GetPathRoot($BindingsPath)) -or [IO.Path]::GetPathRoot($BindingsPath).Length -lt 3) {
            throw 'LION_STUDIO_BINDINGS_FILE musi zawierac pelna sciezke Windows.'
        }
        $BindingsJson = Get-Content -LiteralPath $BindingsPath -Encoding UTF8 -Raw -ErrorAction Stop
        if ($BindingsJson.TrimStart() -notmatch '^\{') { throw 'Plik powiazan musi zawierac obiekt JSON.' }
        $Bindings = ConvertFrom-Json -InputObject $BindingsJson -ErrorAction Stop
        $ExpectedOwnerSid = $Bindings.owner_sid
        $ExpectedHostname = $Bindings.windows_hostname
        if ($ExpectedOwnerSid -isnot [string] -or $ExpectedOwnerSid -cnotmatch '\AS-1-5-21-(?:[0-9]+-){3}[0-9]+\z' -or
            $ExpectedHostname -isnot [string] -or [string]::IsNullOrWhiteSpace($ExpectedHostname)) {
            throw 'Brak prawidlowego owner_sid lub windows_hostname w prywatnym pliku powiazan.'
        }
        if (($env:LION_STUDIO_OWNER_SID -and $env:LION_STUDIO_OWNER_SID -cne $ExpectedOwnerSid) -or
            ($env:LION_STUDIO_WINDOWS_HOSTNAME -and $env:LION_STUDIO_WINDOWS_HOSTNAME -ine $ExpectedHostname)) {
            throw 'Ustawienia srodowiska nie zgadzaja sie z prywatnym plikiem powiazan.'
        }
        $ActualIdentity = [Security.Principal.WindowsIdentity]::GetCurrent()
        try { $ActualOwnerSid = $ActualIdentity.User.Value } finally { $ActualIdentity.Dispose() }
        if ($ActualOwnerSid -cne $ExpectedOwnerSid -or [Environment]::MachineName -ine $ExpectedHostname) {
            throw 'Uruchom Apply w przypisanej sesji wlasciciela na przypisanym komputerze.'
        }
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
        if (-not (Test-Path -LiteralPath $Required -PathType Leaf)) { throw "Niekompletny pakiet R9.1: $Required" }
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
    Write-Host "0!n Studio R9.1 | Projekt: $Target"
    Write-Host 'Przed Apply zamknij osobne okno LION Broker (LION > Zakoncz albo X). Nie zamykaj innych przegladarek.'
    Write-Host "Python: $ResolvedPython"
    Write-Host "Logi: $RunDir"
    $PlanText = Invoke-StudioInstaller -Arguments @('-B', $Installer, '--target', $Target) -LogName '01-plan.json'
    $Plan = $PlanText | ConvertFrom-Json
    if (@($Plan.conflicts).Count -gt 0) { throw 'Konflikty plikow. Projekt nie zostal zmieniony.' }
    if ($Apply) {
        # The browser-copy plan is read-only and runs before any managed-file writes.
        $PackageBrowserBuilder = Join-Path $PSScriptRoot 'tools\browser_bridge\build_scoped_browser.py'
        if (-not (Test-Path -LiteralPath $PackageBrowserBuilder -PathType Leaf)) { throw 'Brak kompletnego narzedzia przygotowania brokera przegladarki R9.1.' }
        $StudioWorkspace = Join-Path $Target 'workspace'
        $env:PYTHONPATH = Join-Path $PSScriptRoot 'src'
        $BrowserPlanText = Invoke-StudioInstaller -Arguments @('-B', $PackageBrowserBuilder, '--workspace', $StudioWorkspace) -LogName '02-browser-preflight.json'
        $BrowserPlan = $BrowserPlanText | ConvertFrom-Json
        if (@('PLANNED', 'ALREADY_PREPARED', 'UPDATE_PREPARED_FROM_R8_2') -notcontains [string]$BrowserPlan.status) { throw 'Plan brokera przegladarki nie potwierdzil gotowosci. Pliki projektu pozostaly bez zmian.' }
        $PackageRuntimeProfile = Join-Path $PSScriptRoot 'configs\runtime-services.moon-r9.json'
        if (-not (Test-Path -LiteralPath $PackageRuntimeProfile -PathType Leaf)) { throw 'Brak zatwierdzonego profilu runtime R9.1.' }
        $RuntimePlanText = Invoke-StudioInstaller -Arguments @('-B', '-m', 'lion_studio.runtime_bootstrap', 'plan', '--workspace', $StudioWorkspace, '--source-root', $PSScriptRoot, '--profile', $PackageRuntimeProfile, '--upgrade-known') -LogName '03-runtime-preflight.json'
        $RuntimePlan = $RuntimePlanText | ConvertFrom-Json
        if (@('PLANNED', 'ALREADY_CONFIGURED', 'UPGRADE_KNOWN_PLANNED') -notcontains [string]$RuntimePlan.status) { throw 'Plan konfiguracji runtime nie potwierdzil gotowosci. Pliki projektu pozostaly bez zmian.' }
        # R9 prepared the browser but could omit its backend configuration file.
        # Validate this repair before code writes; an operator profile is never replaced.
        $PackageBridgeConfig = Join-Path $PSScriptRoot 'tools\configure_browser_bridge.py'
        if (-not (Test-Path -LiteralPath $PackageBridgeConfig -PathType Leaf)) { throw 'Brak narzedzia konfiguracji backendu mostu przegladarki R9.1.' }
        $BridgePlanText = Invoke-StudioInstaller -Arguments @('-B', $PackageBridgeConfig, '--workspace', $StudioWorkspace) -LogName '04-bridge-configuration-preflight.json'
        $BridgePlan = $BridgePlanText | ConvertFrom-Json
        if (@('PLANNED', 'ALREADY_CONFIGURED') -notcontains [string]$BridgePlan.status) { throw 'Plan backendu mostu nie potwierdzil gotowosci. Pliki projektu pozostaly bez zmian.' }
        $null = Invoke-StudioInstaller -Arguments @('-B', $Installer, '--target', $Target, '--apply') -LogName '05-apply.log'
        $FilesApplied = $true
        $VerifyText = Invoke-StudioInstaller -Arguments @('-B', $Installer, '--target', $Target) -LogName '06-verify.json'
        $Verify = $VerifyText | ConvertFrom-Json
        if ($Verify.files_to_write -ne 0 -or @($Verify.conflicts).Count -gt 0) { throw 'Weryfikacja aktualizacji nie powiodla sie. Zachowaj logi i kopie zapasowe.' }
        # Configuration is owner-bound and idempotent. These commands do not start services.
        $env:PYTHONPATH = Join-Path $Target 'src'
        $TargetBrowserBuilder = Join-Path $Target 'tools\browser_bridge\build_scoped_browser.py'
        $BrowserCopyText = Invoke-StudioInstaller -Arguments @('-B', $TargetBrowserBuilder, '--workspace', $StudioWorkspace, '--apply') -LogName '07-browser-copy.json'
        $BrowserCopy = $BrowserCopyText | ConvertFrom-Json
        if (@('PREPARED', 'ALREADY_PREPARED', 'UPDATED_PREPARED_FROM_R8_2') -notcontains [string]$BrowserCopy.status) { throw 'Nie potwierdzono przypietej kopii brokera przegladarki. Sprawdz logi konfiguracji.' }
        $TargetBridgeConfig = Join-Path $Target 'tools\configure_browser_bridge.py'
        $BridgeConfigText = Invoke-StudioInstaller -Arguments @('-B', $TargetBridgeConfig, '--workspace', $StudioWorkspace, '--apply') -LogName '08-bridge-configuration.json'
        $BridgeConfig = $BridgeConfigText | ConvertFrom-Json
        if (@('CONFIGURED', 'ALREADY_CONFIGURED') -notcontains [string]$BridgeConfig.status) { throw 'Nie potwierdzono konfiguracji backendu mostu przegladarki. Sprawdz logi; wlasne profile pozostaly zachowane.' }
        $RuntimeProfile = Join-Path $Target 'configs\runtime-services.moon-r9.json'
        if (-not (Test-Path -LiteralPath $RuntimeProfile -PathType Leaf)) { throw 'Brak zatwierdzonego profilu runtime R9.1.' }
        $RuntimeText = Invoke-StudioInstaller -Arguments @('-B', '-m', 'lion_studio.runtime_bootstrap', 'configure', '--workspace', $StudioWorkspace, '--source-root', $Target, '--profile', $RuntimeProfile, '--upgrade-known') -LogName '09-runtime-configuration.json'
        $RuntimeResult = $RuntimeText | ConvertFrom-Json
        if (@('CONFIGURED', 'ALREADY_CONFIGURED', 'UPGRADED_KNOWN_PROFILE') -notcontains [string]$RuntimeResult.status) { throw 'Nie potwierdzono konfiguracji runtime. Istniejace profile pozostaly zachowane.' }
        Write-Host 'GOTOWE: kod R9.1 zweryfikowany; kopia brokera i konfiguracja runtime przygotowane. Uslugi nie byly uruchamiane przez Apply.'
        Write-Host "Kopie: $(Join-Path $Target '.lion-upgrade-backups')"
        Write-Host "W PyCharm uruchom: $(Join-Path $Target 'run_studio.py')"
        Write-Host 'Start uslug nastapi w oddzielnym procesie po uruchomieniu Studio jako wlasciciel profilu. Sprawdz wynik w panelu Uslugi.'
        Write-Host 'Odswiez przegladarke przez Ctrl+F5.'
    } else {
        Write-Host "PLAN GOTOWY. Projekt bez zmian. Plikow do aktualizacji: $($Plan.files_to_write)."
        Write-Host 'Zastosowanie: .\APPLY_R9_1.ps1 -Apply (z tymi samymi opcjami -Target / -PythonExe, jesli ich uzyles).'
    }
    $ResultCode = 0
} catch {
    Write-Host "PRZERWANO: $($_.Exception.Message)" -ForegroundColor Red
    if ($FilesApplied) { Write-Host 'Pliki kodu zostaly zastosowane. Etap konfiguracji albo weryfikacji nie zostal ukonczony; zachowaj logi. Istniejace profile nie sa wymuszanie nadpisywane. Ponowny Apply sprawdzi plan przed wznowieniem.' }
    if ($RunDir) { Write-Host "Logi: $RunDir" }
} finally {
    if ($TranscriptStarted) { try { Stop-Transcript | Out-Null } catch { Write-Warning 'Nie udalo sie zamknac transkrypcji.' } }
    $env:PYTHONUTF8 = $OldPythonUtf8
    $env:PYTHONIOENCODING = $OldPythonEncoding
    $env:PYTHONPATH = $OldPythonPath
    [Console]::OutputEncoding = $OldConsoleEncoding
}
exit $ResultCode
