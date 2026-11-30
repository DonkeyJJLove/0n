[CmdletBinding()]
param(
    [string]$Root = (Join-Path $PSScriptRoot '..\..'),
    [string]$Workspace,
    [ValidateRange(1,65535)] [int]$Port = 18765,
    [string]$InstallDir,
    [string]$StartupDir,
    [switch]$NoStartup,
    [switch]$NoLaunch
)
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
$rootPath = (Resolve-Path -LiteralPath $Root).ProviderPath
if ([string]::IsNullOrWhiteSpace($Workspace)) { $Workspace = Join-Path $rootPath 'workspace' }
if (-not [IO.Path]::IsPathRooted($Workspace)) { $Workspace = Join-Path $rootPath $Workspace }
$workspacePath = [IO.Path]::GetFullPath($Workspace)
foreach ($part in @('.venv\Scripts\python.exe','studio_control.py')) {
    if (-not (Test-Path -LiteralPath (Join-Path $rootPath $part) -PathType Leaf)) {
        throw "Brakuje pliku $part w wybranym katalogu Studio."
    }
}
if (-not $InstallDir) {
    $InstallDir = Join-Path ([Environment]::GetFolderPath('LocalApplicationData')) 'LionStudio\Tray'
}
$InstallDir = [IO.Path]::GetFullPath($InstallDir)
if (-not $NoStartup -and -not $StartupDir) {
    $StartupDir = [Environment]::GetFolderPath('Startup')
}
$framework = Join-Path $env:WINDIR 'Microsoft.NET'
$csc = @('Framework64\v4.0.30319\csc.exe','Framework\v4.0.30319\csc.exe') |
    ForEach-Object { Join-Path $framework $_ } | Where-Object { Test-Path -LiteralPath $_ -PathType Leaf } |
    Select-Object -First 1
if (-not $csc) { throw 'Nie znaleziono kompilatora C# z .NET Framework 4.x.' }
$source = Join-Path $PSScriptRoot 'StudioTray.cs'
$encoding = New-Object System.Text.UTF8Encoding($false)
$identity = $rootPath.TrimEnd('\').ToUpperInvariant() + "`n" + $workspacePath.TrimEnd('\').ToUpperInvariant() + "`n" + $Port
$sha = [Security.Cryptography.SHA256]::Create()
try { $digest = [BitConverter]::ToString($sha.ComputeHash($encoding.GetBytes($identity))).Replace('-', '').ToLowerInvariant() }
finally { $sha.Dispose() }
$configDir = Join-Path (Join-Path $InstallDir 'instances') $digest
$binDir = Join-Path $InstallDir 'bin'
$null = [IO.Directory]::CreateDirectory($binDir)
$null = [IO.Directory]::CreateDirectory($configDir)
$build = Join-Path $binDir ('build-' + [Guid]::NewGuid().ToString('N'))
$null = [IO.Directory]::CreateDirectory($build)
try {
    $tempExe = Join-Path $build 'StudioTray.exe'
    $arguments = @('/nologo','/target:winexe','/platform:anycpu','/optimize+','/codepage:65001',
                   '/reference:System.dll','/reference:System.Core.dll','/reference:System.Drawing.dll',
                   '/reference:System.Windows.Forms.dll','/reference:System.Web.Extensions.dll',
                   ("/out:" + $tempExe),$source)
    $buildLog = & $csc @arguments 2>&1
    if ($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath $tempExe -PathType Leaf)) {
        throw ('Kompilacja ikony nie powiodła się. ' + ($buildLog -join ' '))
    }
    $exeHash = (Get-FileHash -LiteralPath $tempExe -Algorithm SHA256).Hash.ToLowerInvariant()
    $exe = Join-Path $binDir ("StudioTray-" + $exeHash + '.exe')
    if (-not [IO.File]::Exists($exe)) {
        try { [IO.File]::Move($tempExe,$exe) }
        catch [IO.IOException] { if (-not [IO.File]::Exists($exe)) { throw } }
    }
    if ((Get-FileHash -LiteralPath $exe -Algorithm SHA256).Hash.ToLowerInvariant() -ne $exeHash) {
        throw 'Istniejący program ikony ma inną zawartość niż skompilowany plik.'
    }
}
finally { if (Test-Path -LiteralPath $build) { Remove-Item -LiteralPath $build -Recurse -Force } }
$config = Join-Path $configDir 'settings.json'
$configJson = [ordered]@{Root=$rootPath; Workspace=$workspacePath; Port=$Port} | ConvertTo-Json
$configTmp = Join-Path $configDir ([Guid]::NewGuid().ToString('N') + '.tmp')
try {
    [IO.File]::WriteAllText($configTmp,$configJson,$encoding)
    if ([IO.File]::Exists($config)) { [IO.File]::Replace($configTmp,$config,[System.Management.Automation.Language.NullString]::Value) }
    else { [IO.File]::Move($configTmp,$config) }
}
finally { if ([IO.File]::Exists($configTmp)) { [IO.File]::Delete($configTmp) } }

function Write-TrayShortcut([string]$Link) {
    $linkDir = [IO.Path]::GetDirectoryName($Link)
    $tempLink = Join-Path $linkDir ([Guid]::NewGuid().ToString('N') + '.lnk')
    try {
        $cmd = New-Object Diagnostics.ProcessStartInfo
        $cmd.FileName = $exe
        $cmd.Arguments = '--write-shortcut "' + $config + '" "' + $tempLink + '"'
        $cmd.UseShellExecute = $false
        $cmd.CreateNoWindow = $true
        $writer = [Diagnostics.Process]::Start($cmd)
        try {
            if (-not $writer.WaitForExit(10000) -or $writer.ExitCode -ne 0) {
                throw 'Nie udało się zapisać skrótu Windows.'
            }
        }
        finally { $writer.Dispose() }
        if ([IO.File]::Exists($Link)) { [IO.File]::Replace($tempLink,$Link,[System.Management.Automation.Language.NullString]::Value) }
        else { [IO.File]::Move($tempLink,$Link) }
    }
    finally { if ([IO.File]::Exists($tempLink)) { [IO.File]::Delete($tempLink) } }
}
$manualLink = Join-Path $configDir 'Studio 0n.lnk'
Write-TrayShortcut $manualLink
$startupLink = $null
if (-not $NoStartup) {
    if ([string]::IsNullOrWhiteSpace($StartupDir)) { throw 'Nie znaleziono folderu Autostart tego użytkownika.' }
    $startupFolder = [IO.Path]::GetFullPath($StartupDir)
    $null = [IO.Directory]::CreateDirectory($startupFolder)
    $startupLink = Join-Path $startupFolder ("Studio 0n - $Port - " + $digest.Substring(0,12) + '.lnk')
    Write-TrayShortcut $startupLink
}
if (-not $NoLaunch) {
    Start-Process -FilePath $exe -ArgumentList ('"' + $config + '"') -WorkingDirectory $rootPath
}
[pscustomobject]@{Executable=$exe; Config=$config; Shortcut=$manualLink; StartupShortcut=$startupLink; Port=$Port}
