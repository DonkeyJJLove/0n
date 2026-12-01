#requires -Version 5.1
[CmdletBinding()]
param(
    [string]$Target = (Join-Path ([Environment]::GetFolderPath([Environment+SpecialFolder]::UserProfile)) 'PycharmProjects\0!n'),
    [string]$PythonExe = '',
    [string]$RollbackBackup = '',
    [switch]$Apply
)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$OldUtf8 = $env:PYTHONUTF8
$OldEncoding = $env:PYTHONIOENCODING
$ExitCode = 1
try {
    $env:PYTHONUTF8 = '1'
    $env:PYTHONIOENCODING = 'utf-8'
    $Installer = Join-Path $PSScriptRoot 'install_upgrade.py'
    foreach ($Required in @('install_upgrade.py', 'UPGRADE_MANIFEST.json')) {
        if (-not (Test-Path -LiteralPath (Join-Path $PSScriptRoot $Required) -PathType Leaf)) {
            throw "Niekompletny pakiet: $Required"
        }
    }
    if ($Apply -and -not $RollbackBackup) {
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
    }
    $Prefix = @()
    if (-not $PythonExe) {
        $Venv = Join-Path $Target '.venv\Scripts\python.exe'
        if (Test-Path -LiteralPath $Venv -PathType Leaf) { $PythonExe = $Venv }
        else {
            $Command = Get-Command py.exe -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
            if ($null -ne $Command) { $PythonExe = $Command.Source; $Prefix = @('-3') }
            else {
                $Command = Get-Command python.exe -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
                if ($null -eq $Command) { throw 'Nie znaleziono Python 3.11+. Podaj -PythonExe.' }
                $PythonExe = $Command.Source
            }
        }
    }
    $ProbeArgs = @($Prefix) + @('-B', '-c', 'import sys; sys.exit(0 if sys.version_info >= (3,11) else 9)')
    & $PythonExe @ProbeArgs
    if ($LASTEXITCODE -ne 0) { throw 'Wymagany Python 3.11+.' }
    if (-not $RollbackBackup) {
        if (-not (Test-Path -LiteralPath (Join-Path $Target 'run_studio.py') -PathType Leaf)) { throw 'Nie znaleziono istniejacego projektu Studio.' }
        $TargetPath = [IO.Path]::GetFullPath($Target).TrimEnd('\')
        if ([IO.Path]::GetFullPath($PSScriptRoot).StartsWith($TargetPath + '\', [StringComparison]::OrdinalIgnoreCase)) { throw 'Rozpakuj wydanie poza projektem docelowym.' }
        if ($Apply) {
            $Active = @(Get-CimInstance Win32_Process | Where-Object {
                $CommandLine = [string]$_.CommandLine
                $Normalized = $CommandLine.Replace('\\','\')
                $Normalized.IndexOf($TargetPath,[StringComparison]::OrdinalIgnoreCase) -ge 0 -and
                ($Normalized -match 'run_studio\.py|holomosaic_browser[\\/]main\.cjs|browser_bridge[\\/]launch_scoped_browser\.py')
            })
            if ($Active.Count -gt 0) { throw ('Zatrzymaj Studio i okno brokera tego projektu. PID: ' + (($Active | ForEach-Object ProcessId) -join ', ')) }
        }
    }
    $RunArgs = @($Prefix) + @('-B', $Installer, '--target', $Target)
    if ($RollbackBackup) { $RunArgs += @('--rollback', $RollbackBackup) }
    if ($Apply) { $RunArgs += '--apply' }
    & $PythonExe @RunArgs
    $ExitCode = $LASTEXITCODE
    if ($ExitCode -ne 0) { throw "Instalator zakonczyl sie kodem $ExitCode." }
    if ($Apply -and -not $RollbackBackup) {
        Write-Host 'Zainstalowano Studio R11. Uruchom dotychczasowy run_studio.py, Ctrl+F5, otworz Backend / komunikacja lub Broker w Pokladzie Sterowania.'
    }
} catch {
    Write-Host ('PRZERWANO: ' + $_.Exception.Message)
    $ExitCode = 1
} finally {
    $env:PYTHONUTF8 = $OldUtf8
    $env:PYTHONIOENCODING = $OldEncoding
}
exit $ExitCode
