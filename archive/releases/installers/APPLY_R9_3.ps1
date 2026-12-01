#requires -Version 5.1
<#
.SYNOPSIS
Plans or applies 0!n Studio R9.3 from a complete, unpacked release folder.
.EXAMPLE
.\APPLY_R9_3.ps1
.EXAMPLE
.\APPLY_R9_3.ps1 -Apply
.EXAMPLE
.\APPLY_R9_3.ps1 -PythonExe (Join-Path (Join-Path ([Environment]::GetFolderPath([Environment+SpecialFolder]::UserProfile)) 'PycharmProjects\0!n') '.venv\Scripts\python.exe') -Apply
.NOTES
Close Studio, its separate LION Broker window, and save PyCharm edits before applying. The plan is read-only for
project files. Application requires -Apply, checks conflicts, saves exact backups
and verifies all managed hashes. The pinned browser copy and runtime profile are
prepared only in the verified Windows owner session; services are not started.
After all preflights, Apply may stop only the exact revalidated project gateway
before replacing its code. Process owner, image, full argv and creation time are
checked; another listener is a conflict. New startup remains the operator's Run.
The prepared runtime profile targets PycharmProjects\0!n under the bound user profile;
other -Target locations may be inspected by a read-only file plan.
No administrator rights needed. The script never
changes the execution policy.
#>
[CmdletBinding()]
param(
    [string]$Target = (Join-Path ([Environment]::GetFolderPath([Environment+SpecialFolder]::UserProfile)) 'PycharmProjects\0!n'),
    [string]$PythonExe = '',
    [string]$LogRoot = (Join-Path ([IO.Path]::GetTempPath()) '0n-studio-upgrade-r9-3'),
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
$GatewayStopped = $false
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

function Initialize-GatewayProcessGuard {
    if ('LionStudioR92GatewayProcessGuard' -as [type]) { return }
    # Hold one native process handle across image/creation checks and termination.
    # A PID reused after the CIM observation can never select a new process.
    Add-Type -TypeDefinition @'
using System;
using System.ComponentModel;
using System.Runtime.InteropServices;
using System.Text;
public static class LionStudioR92GatewayProcessGuard {
    [DllImport("shell32.dll", SetLastError=true)]
    static extern IntPtr CommandLineToArgvW([MarshalAs(UnmanagedType.LPWStr)] string line, out int count);
    [DllImport("kernel32.dll")] static extern IntPtr LocalFree(IntPtr memory);
    [DllImport("kernel32.dll", SetLastError=true)] static extern IntPtr OpenProcess(uint access, bool inherit, uint pid);
    [DllImport("kernel32.dll", SetLastError=true)] static extern bool GetProcessTimes(IntPtr handle, out long created, out long exited, out long kernel, out long user);
    [DllImport("kernel32.dll", CharSet=CharSet.Unicode, SetLastError=true)]
    static extern bool QueryFullProcessImageName(IntPtr handle, uint flags, StringBuilder name, ref uint size);
    [DllImport("kernel32.dll", SetLastError=true)] static extern bool TerminateProcess(IntPtr handle, uint code);
    [DllImport("kernel32.dll", SetLastError=true)] static extern uint WaitForSingleObject(IntPtr handle, uint milliseconds);
    [DllImport("kernel32.dll")] static extern bool CloseHandle(IntPtr handle);

    public static string[] Parse(string line) {
        int count;
        IntPtr memory = CommandLineToArgvW(line, out count);
        if (memory == IntPtr.Zero) throw new Win32Exception(Marshal.GetLastWin32Error());
        try {
            var result = new string[count];
            for (int i=0; i<count; i++) result[i] = Marshal.PtrToStringUni(Marshal.ReadIntPtr(memory, i * IntPtr.Size));
            return result;
        } finally { LocalFree(memory); }
    }

    public static void StopExact(uint pid, long observedCreation, string expectedImage) {
        IntPtr handle = OpenProcess(0x00100000 | 0x00001000 | 0x00000001, false, pid);
        if (handle == IntPtr.Zero) throw new Win32Exception(Marshal.GetLastWin32Error());
        try {
            long created, exited, kernel, user;
            if (!GetProcessTimes(handle, out created, out exited, out kernel, out user)) throw new Win32Exception(Marshal.GetLastWin32Error());
            // CIM timestamps have microsecond precision; native FILETIME has 100ns.
            if (Math.Abs(created - observedCreation) > 10) throw new InvalidOperationException("GATEWAY_CREATION_CHANGED");
            uint length = 32768;
            var image = new StringBuilder((int)length);
            if (!QueryFullProcessImageName(handle, 0, image, ref length)) throw new Win32Exception(Marshal.GetLastWin32Error());
            if (!String.Equals(image.ToString(), expectedImage, StringComparison.OrdinalIgnoreCase)) throw new InvalidOperationException("GATEWAY_IMAGE_CHANGED");
            if (!TerminateProcess(handle, 0)) throw new Win32Exception(Marshal.GetLastWin32Error());
            if (WaitForSingleObject(handle, 5000) != 0) throw new InvalidOperationException("GATEWAY_EXIT_NOT_CONFIRMED");
        } finally { CloseHandle(handle); }
    }
}
'@
}

function Assert-GatewayRedirectorBinding {
    param([string]$ExpectedImage)
    # This is the observed owner-bound uv environment, not an arbitrary Python
    # descendant. Bind both the launch alias and its exact canonical junction.
    $Config = Join-Path (Join-Path ([Environment]::GetFolderPath([Environment+SpecialFolder]::UserProfile)) 'PycharmProjects\0!n') '.venv\pyvenv.cfg'
    $BaseHome = Join-Path ([Environment]::GetFolderPath([Environment+SpecialFolder]::ApplicationData)) 'uv\python\cpython-3.13-windows-x86_64-none'
    $CanonicalHome = Join-Path ([Environment]::GetFolderPath([Environment+SpecialFolder]::ApplicationData)) 'uv\python\cpython-3.13.13-windows-x86_64-none'
    $BaseImage = Join-Path $BaseHome 'python.exe'
    $NativeImage = Join-Path $CanonicalHome 'python.exe'
    $Pins = @(
        @{path=$Config; sha='ab3ed4824860a8a87ca8745475b3947ca0c7b2864ec41712c586f84c92d4daca'},
        @{path=$ExpectedImage; sha='92e75b5d26e1f7ca34051dc390bb6e3984e9d0950010f5cb813e5fdb3cc55797'},
        @{path=$BaseImage; sha='8b4c0adb8d4f51d5dc8709f34543f78014ee142ae3c25ae480f34046aa5f986b'},
        @{path=$NativeImage; sha='8b4c0adb8d4f51d5dc8709f34543f78014ee142ae3c25ae480f34046aa5f986b'}
    )
    foreach ($Pin in $Pins) {
        $File = Get-Item -LiteralPath $Pin.path
        if ($File.PSIsContainer -or ($File.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0 -or (Get-FileHash -LiteralPath $Pin.path -Algorithm SHA256).Hash.ToLowerInvariant() -ne $Pin.sha) {
            throw 'Nieznane bajty lub rodzaj pliku powiazania interpretera uv; niczego nie zatrzymano.'
        }
        $OwnerName = (Get-Acl -LiteralPath $Pin.path).Owner
        $FileOwnerSid = ([Security.Principal.NTAccount]$OwnerName).Translate([Security.Principal.SecurityIdentifier]).Value
        if ($FileOwnerSid -ne $script:ExpectedOwnerSid) { throw 'Inny wlasciciel powiazania interpretera uv; niczego nie zatrzymano.' }
    }
    $Declared = Get-Content -LiteralPath $Config -Raw -Encoding UTF8
    $HomeMatches = [regex]::Matches($Declared, '(?m)^home = (.+)\r?$')
    if ($HomeMatches.Count -ne 1 -or $HomeMatches[0].Groups[1].Value.Trim() -ine $BaseHome) { throw 'pyvenv.cfg nie deklaruje dokladnego interpretera bazowego uv.' }
    $GatewayBaseHomeEntry = Get-Item -LiteralPath $BaseHome
    if (-not $GatewayBaseHomeEntry.PSIsContainer -or $GatewayBaseHomeEntry.LinkType -ne 'Junction' -or @($GatewayBaseHomeEntry.Target).Count -ne 1 -or [string]$GatewayBaseHomeEntry.Target[0] -ine $CanonicalHome) { throw 'Zmieniony cel powiazania katalogu interpretera uv; niczego nie zatrzymano.' }
    $HomeOwner = ([Security.Principal.NTAccount](Get-Acl -LiteralPath $BaseHome).Owner).Translate([Security.Principal.SecurityIdentifier]).Value
    if ($HomeOwner -ne $script:ExpectedOwnerSid) { throw 'Inny wlasciciel katalogu interpretera uv; niczego nie zatrzymano.' }
    return [pscustomobject]@{Image=$BaseImage; NativeImage=$NativeImage; ConfigSha256=$Pins[0].sha; VenvSha256=$Pins[1].sha; BaseSha256=$Pins[2].sha}
}

function Stop-OwnedStudioGateway {
    param([string]$ProfilePath, [string]$ManifestPath, [bool]$FilesChanging)
    $FixedTarget = (Join-Path ([Environment]::GetFolderPath([Environment+SpecialFolder]::UserProfile)) 'PycharmProjects\0!n')
    if ($script:Target.TrimEnd('\') -ine $FixedTarget) { throw 'Restart gatewaya jest przypisany tylko do projektu 0!n w profilu wlasciciela.' }
    $ExpectedImage = Join-Path $FixedTarget '.venv\Scripts\python.exe'
    $ExpectedScript = Join-Path $FixedTarget 'tools\runtime_gateway.py'
    $Profile = Get-Content -LiteralPath $ProfilePath -Raw -Encoding UTF8 | ConvertFrom-Json
    $GatewayRows = @($Profile.services | Where-Object { $_.id -eq 'gateway' })
    if ($GatewayRows.Count -ne 1) { throw 'Niepoprawny profil gatewaya: wymagany jeden wpis.' }
    $Gateway = $GatewayRows[0]
    if ($Gateway.start.kind -ne 'external_python' -or $Gateway.start.interpreter -ine $ExpectedImage -or $Gateway.start.script -ne '${source_root}/tools/runtime_gateway.py') {
        throw 'Profil gatewaya nie odpowiada ograniczonemu entrypointowi 0!n.'
    }
    $ExpectedArguments = @($Gateway.start.arguments | ForEach-Object { ([string]$_).Replace('${source_root}', $FixedTarget).Replace('${workspace}', (Join-Path $FixedTarget 'workspace')) })
    Initialize-GatewayProcessGuard
    $Processes = @(Get-CimInstance Win32_Process -Filter "Name = 'python.exe' OR Name = 'pythonw.exe'")
    $Owned = @()
    $BaseCandidates = @()
    foreach ($Process in $Processes) {
        if (-not $Process.CommandLine) { continue }
        $Tokens = @([LionStudioR92GatewayProcessGuard]::Parse([string]$Process.CommandLine))
        # An unrelated gateway, Python job or browser is never a stop candidate.
        if ($Tokens.Count -lt 2 -or $Tokens[1].Replace('/', '\') -ine $ExpectedScript) { continue }
        if ($Tokens.Count -ne $ExpectedArguments.Count + 2) { throw "Gateway projektu ma nieznane argumenty (PID $($Process.ProcessId)); niczego nie zatrzymano." }
        for ($Index = 0; $Index -lt $ExpectedArguments.Count; $Index++) {
            if ($Tokens[$Index + 2] -cne $ExpectedArguments[$Index]) { throw "Gateway projektu ma nieznane argumenty (PID $($Process.ProcessId)); niczego nie zatrzymano." }
        }
        $Owner = Invoke-CimMethod -InputObject $Process -MethodName GetOwnerSid
        if ($Owner.ReturnValue -ne 0 -or $Owner.Sid -ne $script:ExpectedOwnerSid -or $null -eq $Process.CreationDate) {
            throw "Nie potwierdzono wlasciciela lub czasu utworzenia gatewaya (PID $($Process.ProcessId)); niczego nie zatrzymano."
        }
        $Record = [pscustomobject]@{Process=$Process; Creation=([DateTime]$Process.CreationDate).ToUniversalTime().ToFileTimeUtc(); CommandLine=[string]$Process.CommandLine; Image=[string]$Process.ExecutablePath; NativeImage=$ExpectedImage; Kind='VENV'; Parent=$null}
        if ($Tokens[0].Replace('/', '\') -ieq $ExpectedImage -and [string]$Process.ExecutablePath -ieq $ExpectedImage) {
            $Owned += $Record
        } else {
            $BaseCandidates += [pscustomobject]@{Record=$Record; Tokens=$Tokens}
        }
    }
    $RedirectorBinding = $null
    if ($BaseCandidates.Count -gt 0) {
        $RedirectorBinding = Assert-GatewayRedirectorBinding -ExpectedImage $ExpectedImage
        foreach ($Candidate in $BaseCandidates) {
            $Record = $Candidate.Record
            $Parents = @($Owned | Where-Object { $_.Kind -eq 'VENV' -and [int]$_.Process.ProcessId -eq [int]$Record.Process.ParentProcessId })
            if ($Candidate.Tokens[0].Replace('/', '\') -ine $RedirectorBinding.Image -or $Record.Image -ine $RedirectorBinding.Image -or $Parents.Count -ne 1 -or $Parents[0].Creation -gt $Record.Creation) {
                throw "Gateway projektu nie jest dokladnym dzieckiem zweryfikowanego redirectora uv (PID $($Record.Process.ProcessId)); niczego nie zatrzymano."
            }
            $Record.Kind = 'DECLARED_BASE_CHILD'
            $Record.NativeImage = $RedirectorBinding.NativeImage
            $Record.Parent = $Parents[0]
            $Owned += $Record
        }
    }
    # Observe the port only to reject another owner, never to choose a kill PID.
    $Listeners = @(Get-NetTCPConnection -LocalPort 8780 -State Listen -ErrorAction SilentlyContinue)
    $OwnedIds = @($Owned | ForEach-Object { [int]$_.Process.ProcessId })
    foreach ($Listener in $Listeners) {
        if ($OwnedIds -notcontains [int]$Listener.OwningProcess) { throw "Port 8780 zajmuje inny proces (PID $($Listener.OwningProcess)). Wskaz jego wlasciciela i zamknij go w jego aplikacji; instalator nie zatrzyma go po numerze portu." }
    }
    if ($Owned.Count -eq 0) {
        @{status='NOT_RUNNING'; stopped_pids=@(); files_changing=$FilesChanging} | ConvertTo-Json -Depth 4 | Set-Content -LiteralPath (Join-Path $script:RunDir '05-gateway-stop.json') -Encoding UTF8
        return
    }
    if (-not (Test-Path -LiteralPath $ExpectedScript -PathType Leaf)) { throw 'Brak zrodlowego entrypointu uruchomionego gatewaya; niczego nie zatrzymano.' }
    $Upgrade = Get-Content -LiteralPath $ManifestPath -Raw -Encoding UTF8 | ConvertFrom-Json
    $Relative = 'tools/runtime_gateway.py'
    $Accepted = @()
    foreach ($Map in @($Upgrade.files, $Upgrade.r1_base, $Upgrade.reviewed_previous_hashes, $Upgrade.r1_base_line_ending_variants)) {
        if ($null -ne $Map -and $null -ne $Map.PSObject.Properties[$Relative]) { $Accepted += @($Map.PSObject.Properties[$Relative].Value) }
    }
    $ScriptHash = (Get-FileHash -LiteralPath $ExpectedScript -Algorithm SHA256).Hash.ToLowerInvariant()
    if ($Accepted -notcontains $ScriptHash) { throw 'Nieznane bajty entrypointu gatewaya; niczego nie zatrzymano.' }
    $CurrentHealthy = $false
    try {
        $Capability = Invoke-RestMethod -Uri 'http://127.0.0.1:8780/api/studio/transport' -TimeoutSec 2 -Method Get
        $CurrentHealthy = $true
        foreach ($Property in $Gateway.health_equals.PSObject.Properties) {
            if ($null -eq $Capability.PSObject.Properties[$Property.Name] -or $Capability.PSObject.Properties[$Property.Name].Value -cne $Property.Value) { $CurrentHealthy = $false }
        }
    } catch { $CurrentHealthy = $false }
    if (-not $FilesChanging -and $CurrentHealthy) {
        @{status='ALREADY_CURRENT_RUNNING'; stopped_pids=@(); files_changing=$false; script_sha256=$ScriptHash} | ConvertTo-Json -Depth 4 | Set-Content -LiteralPath (Join-Path $script:RunDir '05-gateway-stop.json') -Encoding UTF8
        Write-Host 'Gateway ma juz wymagany adapter R9.2 i nie ma zmian kodu; pozostaje uruchomiony.'
        return
    }
    $Stopped = @()
    $ReleasedParentIds = @()
    # End the exact interpreter child before its redirector; the redirector can
    # exit naturally after the child. No other descendant is enumerated/killed.
    $StopOrder = @($Owned | Sort-Object @{Expression={ if ($_.Kind -eq 'DECLARED_BASE_CHILD') { 0 } else { 1 } }})
    foreach ($Item in $StopOrder) {
        $GatewayPid = [int]$Item.Process.ProcessId
        $Fresh = Get-CimInstance Win32_Process -Filter "ProcessId = $GatewayPid" -ErrorAction SilentlyContinue
        if ($null -eq $Fresh) { continue }
        $FreshOwner = Invoke-CimMethod -InputObject $Fresh -MethodName GetOwnerSid
        if ([string]$Fresh.CommandLine -cne $Item.CommandLine -or [string]$Fresh.ExecutablePath -ine $Item.Image -or $FreshOwner.ReturnValue -ne 0 -or $FreshOwner.Sid -ne $script:ExpectedOwnerSid -or ([DateTime]$Fresh.CreationDate).ToUniversalTime().ToFileTimeUtc() -ne $Item.Creation) {
            throw 'Proces gatewaya zmienil sie od preflightu; przerwano przed zapisem kodu.'
        }
        if ($Item.Kind -eq 'DECLARED_BASE_CHILD') {
            $null = Assert-GatewayRedirectorBinding -ExpectedImage $ExpectedImage
            $FreshParent = Get-CimInstance Win32_Process -Filter "ProcessId = $($Item.Parent.Process.ProcessId)" -ErrorAction SilentlyContinue
            if ($null -eq $FreshParent) { throw 'Redirector nadrzedny zniknal przed zatrzymaniem dziecka; przerwano.' }
            $ParentOwner = Invoke-CimMethod -InputObject $FreshParent -MethodName GetOwnerSid
            if ([int]$Fresh.ParentProcessId -ne [int]$FreshParent.ProcessId -or [string]$FreshParent.CommandLine -cne $Item.Parent.CommandLine -or [string]$FreshParent.ExecutablePath -ine $ExpectedImage -or $ParentOwner.ReturnValue -ne 0 -or $ParentOwner.Sid -ne $script:ExpectedOwnerSid -or ([DateTime]$FreshParent.CreationDate).ToUniversalTime().ToFileTimeUtc() -ne $Item.Parent.Creation) {
                throw 'Powiazanie dziecka i redirectora uv zmienilo sie przed zatrzymaniem; przerwano.'
            }
        }
        try {
            [LionStudioR92GatewayProcessGuard]::StopExact([uint32]$GatewayPid, [long]$Item.Creation, $Item.NativeImage)
        } catch {
            # A redirector can exit between the fresh CIM read and OpenProcess
            # after its exact child exited. A live/recycled PID is never waived.
            if ($Item.Kind -eq 'VENV' -and $ReleasedParentIds -contains $GatewayPid) {
                $AfterExit = Get-CimInstance Win32_Process -Filter "ProcessId = $GatewayPid" -ErrorAction SilentlyContinue
                if ($null -eq $AfterExit) { continue }
            }
            throw
        }
        $script:GatewayStopped = $true
        $Stopped += $GatewayPid
        if ($Item.Kind -eq 'DECLARED_BASE_CHILD') { $ReleasedParentIds += [int]$Item.Parent.Process.ProcessId }
    }
    $Remaining = @(Get-NetTCPConnection -LocalPort 8780 -State Listen -ErrorAction SilentlyContinue)
    if ($Remaining.Count -gt 0) { throw 'Port gatewaya nie zostal zwolniony; przerwano przed zapisem kodu. Nie zatrzymywano nowego ani obcego procesu.' }
    @{status='STOPPED_EXACT_PROJECT_GATEWAY'; stopped_pids=$Stopped; files_changing=$FilesChanging; script_sha256=$ScriptHash; redirector_binding=$RedirectorBinding; restart='DEFERRED_TO_EXPLICIT_USER_STUDIO_START'} | ConvertTo-Json -Depth 4 | Set-Content -LiteralPath (Join-Path $script:RunDir '05-gateway-stop.json') -Encoding UTF8
    Write-Host "Zatrzymano wylacznie zweryfikowany gateway projektu (PID: $($Stopped -join ', ')). Nowa wersja wystartuje po Run Studio."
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
        if (-not (Test-Path -LiteralPath $Required -PathType Leaf)) { throw "Niekompletny pakiet R9.3: $Required" }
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
    Write-Host "0!n Studio R9.3 | Projekt: $Target"
    Write-Host 'Przed Apply zamknij osobne okno LION Broker (LION > Zakoncz albo X). Nie zamykaj innych przegladarek.'
    Write-Host "Python: $ResolvedPython"
    Write-Host "Logi: $RunDir"
    $PlanText = Invoke-StudioInstaller -Arguments @('-B', $Installer, '--target', $Target) -LogName '01-plan.json'
    $Plan = $PlanText | ConvertFrom-Json
    if (@($Plan.conflicts).Count -gt 0) { throw 'Konflikty plikow. Projekt nie zostal zmieniony.' }
    if ($Apply) {
        # The browser-copy plan is read-only and runs before any managed-file writes.
        $PackageBrowserBuilder = Join-Path $PSScriptRoot 'tools\browser_bridge\build_scoped_browser.py'
        if (-not (Test-Path -LiteralPath $PackageBrowserBuilder -PathType Leaf)) { throw 'Brak kompletnego narzedzia przygotowania brokera przegladarki R9.3.' }
        $StudioWorkspace = Join-Path $Target 'workspace'
        $env:PYTHONPATH = Join-Path $PSScriptRoot 'src'
        $BrowserPlanText = Invoke-StudioInstaller -Arguments @('-B', $PackageBrowserBuilder, '--workspace', $StudioWorkspace) -LogName '02-browser-preflight.json'
        $BrowserPlan = $BrowserPlanText | ConvertFrom-Json
        if (@('PLANNED', 'ALREADY_PREPARED', 'UPDATE_PREPARED_FROM_R8_2', 'UPDATE_PREPARED_FROM_R9') -notcontains [string]$BrowserPlan.status) { throw 'Plan brokera przegladarki nie potwierdzil gotowosci. Pliki projektu pozostaly bez zmian.' }
        $PackageRuntimeProfile = Join-Path $PSScriptRoot 'configs\runtime-services.moon-r9_3.json'
        if (-not (Test-Path -LiteralPath $PackageRuntimeProfile -PathType Leaf)) { throw 'Brak zatwierdzonego profilu runtime R9.3.' }
        $RuntimePlanText = Invoke-StudioInstaller -Arguments @('-B', '-m', 'lion_studio.runtime_bootstrap', 'plan', '--workspace', $StudioWorkspace, '--source-root', $PSScriptRoot, '--profile', $PackageRuntimeProfile, '--upgrade-known') -LogName '03-runtime-preflight.json'
        $RuntimePlan = $RuntimePlanText | ConvertFrom-Json
        if (@('PLANNED', 'ALREADY_CONFIGURED', 'UPGRADE_KNOWN_PLANNED') -notcontains [string]$RuntimePlan.status) { throw 'Plan konfiguracji runtime nie potwierdzil gotowosci. Pliki projektu pozostaly bez zmian.' }
        # R9 prepared the browser but could omit its backend configuration file.
        # Validate this repair before code writes; an operator profile is never replaced.
        $PackageBridgeConfig = Join-Path $PSScriptRoot 'tools\configure_browser_bridge.py'
        if (-not (Test-Path -LiteralPath $PackageBridgeConfig -PathType Leaf)) { throw 'Brak narzedzia konfiguracji backendu mostu przegladarki R9.3.' }
        $BridgePlanText = Invoke-StudioInstaller -Arguments @('-B', $PackageBridgeConfig, '--workspace', $StudioWorkspace, '--upgrade-known') -LogName '04-bridge-configuration-preflight.json'
        $BridgePlan = $BridgePlanText | ConvertFrom-Json
        if (@('PLANNED', 'ALREADY_CONFIGURED', 'UPGRADE_KNOWN_PLANNED') -notcontains [string]$BridgePlan.status) { throw 'Plan backendu mostu nie potwierdzil gotowosci. Pliki projektu pozostaly bez zmian.' }
        Stop-OwnedStudioGateway -ProfilePath $PackageRuntimeProfile -ManifestPath (Join-Path $PSScriptRoot 'UPGRADE_MANIFEST.json') -FilesChanging ($Plan.files_to_write -gt 0)
        $null = Invoke-StudioInstaller -Arguments @('-B', $Installer, '--target', $Target, '--apply') -LogName '06-apply.log'
        $FilesApplied = $true
        $VerifyText = Invoke-StudioInstaller -Arguments @('-B', $Installer, '--target', $Target) -LogName '07-verify.json'
        $Verify = $VerifyText | ConvertFrom-Json
        if ($Verify.files_to_write -ne 0 -or @($Verify.conflicts).Count -gt 0) { throw 'Weryfikacja aktualizacji nie powiodla sie. Zachowaj logi i kopie zapasowe.' }
        # Configuration is owner-bound and idempotent. These commands do not start services.
        $env:PYTHONPATH = Join-Path $Target 'src'
        $TargetBrowserBuilder = Join-Path $Target 'tools\browser_bridge\build_scoped_browser.py'
        $BrowserCopyText = Invoke-StudioInstaller -Arguments @('-B', $TargetBrowserBuilder, '--workspace', $StudioWorkspace, '--apply') -LogName '08-browser-copy.json'
        $BrowserCopy = $BrowserCopyText | ConvertFrom-Json
        if (@('PREPARED', 'ALREADY_PREPARED', 'UPDATED_PREPARED_FROM_R8_2', 'UPDATED_PREPARED_FROM_R9') -notcontains [string]$BrowserCopy.status) { throw 'Nie potwierdzono przypietej kopii brokera przegladarki. Sprawdz logi konfiguracji.' }
        $TargetBridgeConfig = Join-Path $Target 'tools\configure_browser_bridge.py'
        $BridgeConfigText = Invoke-StudioInstaller -Arguments @('-B', $TargetBridgeConfig, '--workspace', $StudioWorkspace, '--upgrade-known', '--apply') -LogName '09-bridge-configuration.json'
        $BridgeConfig = $BridgeConfigText | ConvertFrom-Json
        if (@('CONFIGURED', 'ALREADY_CONFIGURED', 'UPGRADED_KNOWN_PROFILE') -notcontains [string]$BridgeConfig.status) { throw 'Nie potwierdzono konfiguracji backendu mostu przegladarki. Sprawdz logi; wlasne profile pozostaly zachowane.' }
        $RuntimeProfile = Join-Path $Target 'configs\runtime-services.moon-r9_3.json'
        if (-not (Test-Path -LiteralPath $RuntimeProfile -PathType Leaf)) { throw 'Brak zatwierdzonego profilu runtime R9.3.' }
        $RuntimeText = Invoke-StudioInstaller -Arguments @('-B', '-m', 'lion_studio.runtime_bootstrap', 'configure', '--workspace', $StudioWorkspace, '--source-root', $Target, '--profile', $RuntimeProfile, '--upgrade-known') -LogName '10-runtime-configuration.json'
        $RuntimeResult = $RuntimeText | ConvertFrom-Json
        if (@('CONFIGURED', 'ALREADY_CONFIGURED', 'UPGRADED_KNOWN_PROFILE') -notcontains [string]$RuntimeResult.status) { throw 'Nie potwierdzono konfiguracji runtime. Istniejace profile pozostaly zachowane.' }
        Write-Host 'GOTOWE: kod R9.3 zweryfikowany; kopia brokera i konfiguracja runtime przygotowane. Uslugi nie byly uruchamiane przez Apply.'
        Write-Host "Kopie: $(Join-Path $Target '.lion-upgrade-backups')"
        Write-Host "W PyCharm uruchom: $(Join-Path $Target 'run_studio.py')"
        Write-Host 'Start uslug nastapi w oddzielnym procesie po uruchomieniu Studio jako wlasciciel profilu. Sprawdz wynik w panelu Uslugi.'
        Write-Host 'Odswiez przegladarke przez Ctrl+F5.'
    } else {
        Write-Host "PLAN GOTOWY. Projekt bez zmian. Plikow do aktualizacji: $($Plan.files_to_write)."
        Write-Host 'Zastosowanie: .\APPLY_R9_3.ps1 -Apply (z tymi samymi opcjami -Target / -PythonExe, jesli ich uzyles).'
    }
    $ResultCode = 0
} catch {
    Write-Host "PRZERWANO: $($_.Exception.Message)" -ForegroundColor Red
    if ($GatewayStopped) { Write-Host 'Zweryfikowany gateway projektu zostal zatrzymany. Nie uruchamiano go ponownie; zachowaj logi i dokoncz aktualizacje przed Run Studio.' }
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
