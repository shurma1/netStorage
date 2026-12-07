#requires -RunAsAdministrator
param([switch]$ClientOnly)

$ErrorActionPreference = 'Stop'
$Root = Join-Path $env:ProgramData 'NetStorage'
$Install = Join-Path $Root 'stunnel'
$InstanceFile = Join-Path $Root 'adapter.txt'
$Alias = 'NetStorage-Loopback'
$Address = '10.255.255.2'
$LocalPort = 445
$Exe = Join-Path $Install 'bin\stunnel.exe'
$HostsFile = Join-Path $env:SystemRoot 'System32\drivers\etc\hosts'
$FirewallRule = 'NetStorageTunnel'
$Service = 'stunnel'
$SmbServerState = Join-Path $Root 'smb-server-state.json'

function Invoke-Checked([string]$File, [string[]]$Arguments) {
    & $File @Arguments
    if ($LASTEXITCODE -ne 0) { throw "$File failed with exit code $LASTEXITCODE." }
}

function Get-StunnelInstallDir {
    foreach ($view in 'Registry32', 'Registry64') {
        $registry = [Microsoft.Win32.RegistryKey]::OpenBaseKey('LocalMachine', $view)
        try {
            $key = $registry.OpenSubKey('SOFTWARE\NSIS_stunnel')
            if ($key) {
                try {
                    $directory = $key.GetValue('Install_Dir')
                    if ($directory -and (Test-Path -LiteralPath (Join-Path $directory 'bin\stunnel.exe') -PathType Leaf)) {
                        return $directory
                    }
                } finally {
                    $key.Dispose()
                }
            }
        } finally {
            $registry.Dispose()
        }
    }
}

function Test-NetStoragePort {
    $socket = [Net.Sockets.TcpListener]::new([Net.IPAddress]::Parse($Address), $LocalPort)
    try {
        $socket.Start()
        return $true
    } catch {
        return $false
    } finally {
        $socket.Stop()
    }
}

$verified = @{}
$hashes = @{}
foreach ($line in Get-Content -LiteralPath (Join-Path $PSScriptRoot 'SHA256SUMS.txt')) {
    if ($line -notmatch '^([0-9a-f]{64})  ([a-zA-Z0-9._-]+)$') { throw 'Invalid checksum manifest.' }
    $expected = $Matches[1]
    $name = $Matches[2]
    $item = Join-Path $PSScriptRoot $name
    if ((Get-FileHash -LiteralPath $item -Algorithm SHA256).Hash -ne $expected) {
        throw "SHA-256 mismatch for $name."
    }
    $verified[$name] = $item
    $hashes[$name] = $expected
}
$package = @($verified.Keys | Where-Object { $_ -match '^stunnel-[0-9]+(?:\.[0-9]+)+-win64-installer\.exe$' })
if ($package.Count -ne 1) { throw 'The stunnel installer is missing.' }
$packageName = $package[0]
$version = $packageName -replace '^stunnel-|\-win64-installer\.exe$', ''
foreach ($required in 'client.pem', 'ca.crt', 'stunnel.conf', 'netstorage-loopback.exe', 'smb-server-state.ps1') {
    if (!$verified.ContainsKey($required)) { throw "Missing $required." }
}
. $verified['smb-server-state.ps1']

$existing = Get-CimInstance Win32_Service -Filter "Name='$Service'"
if ($existing -and $existing.PathName -notlike "*$Exe*") {
    throw 'Another stunnel installation already owns the stunnel service.'
}
New-Item -ItemType Directory -Force -Path $Root | Out-Null
if ((Get-Item -LiteralPath $Root).Attributes -band [IO.FileAttributes]::ReparsePoint) {
    throw 'The NetStorage installation directory is a reparse point.'
}
Invoke-Checked icacls.exe @($Root, '/inheritance:r', '/grant:r', '*S-1-5-18:(OI)(CI)F', '*S-1-5-32-544:(OI)(CI)F')
New-Item -ItemType Directory -Force -Path $Install | Out-Null
Copy-Item -LiteralPath $verified['netstorage-loopback.exe'] -Destination $Root -Force
$helper = Join-Path $Root 'netstorage-loopback.exe'
if ((Get-FileHash -LiteralPath $helper -Algorithm SHA256).Hash -ne $hashes['netstorage-loopback.exe']) {
    throw 'The copied loopback helper did not match its SHA-256 checksum.'
}
Unblock-File -LiteralPath $helper

$installedVersion = Join-Path $Root 'stunnel-version.txt'
if (!(Test-Path -LiteralPath $Exe) -or !(Test-Path -LiteralPath $installedVersion) -or
    (Get-Content -LiteralPath $installedVersion -Raw).Trim() -ne $packageName) {
    if ($existing) { Stop-Service $Service }
    $vendorDir = Get-StunnelInstallDir
    $vendorVersion = if ($vendorDir) { (Get-Item -LiteralPath (Join-Path $vendorDir 'bin\stunnel.exe')).VersionInfo.ProductVersion }
    if ($vendorVersion -ne $version) {
        $staging = Join-Path $Root ([guid]::NewGuid().ToString('N'))
        New-Item -ItemType Directory -Path $staging | Out-Null
        try {
            $installer = Join-Path $staging $packageName
            Copy-Item -LiteralPath $verified[$packageName] -Destination $installer
            if ((Get-FileHash -LiteralPath $installer -Algorithm SHA256).Hash -ne $hashes[$packageName]) {
                throw 'The copied stunnel installer did not match its SHA-256 checksum.'
            }
            Unblock-File -LiteralPath $installer
            $result = Start-Process -FilePath $installer -WorkingDirectory $staging -ArgumentList '/S /AllUsers' -Wait -PassThru
            if ($result.ExitCode -ne 0) { throw "stunnel installer exited with code $($result.ExitCode)." }
            $vendorDir = Get-StunnelInstallDir
        } finally {
            Remove-Item -LiteralPath $staging -Recurse -Force
        }
    }
    if (!$vendorDir) { throw 'The stunnel installer did not register the installed runtime.' }
    if ($vendorDir -ne $Install) {
        foreach ($folder in 'bin', 'engines', 'ossl-modules') {
            $source = Join-Path $vendorDir $folder
            if (Test-Path -LiteralPath $source -PathType Container) {
                Copy-Item -LiteralPath $source -Destination $Install -Recurse -Force
            }
        }
    }
    if (!(Test-Path -LiteralPath $Exe -PathType Leaf) -or
        (Get-Item -LiteralPath $Exe).VersionInfo.ProductVersion -ne $version) {
        throw "stunnel $version was not found in $Install after setup."
    }
    Set-Content -LiteralPath $installedVersion -Value $packageName -Encoding Ascii
}

if (!(Test-Path -LiteralPath $InstanceFile)) {
    if (Get-NetAdapter -Name $Alias -ErrorAction SilentlyContinue) { throw "An adapter named $Alias already exists." }
    $instance = & $helper install (Join-Path $env:SystemRoot 'inf\netloop.inf')
    $driverResult = $LASTEXITCODE
    if ($driverResult -notin 0, 2 -or !$instance) { throw 'KM-TEST Loopback Adapter installation failed.' }
    Set-Content -LiteralPath $InstanceFile -Value $instance.Trim() -Encoding Ascii
    if ($driverResult -eq 2) { throw 'Restart Windows, then run setup again to configure the adapter.' }
}
$instance = (Get-Content -LiteralPath $InstanceFile -Raw).Trim()
$adapter = $null
for ($attempt = 0; $attempt -lt 20 -and !$adapter; $attempt++) {
    $networkDevice = Get-CimInstance Win32_NetworkAdapter | Where-Object PNPDeviceID -eq $instance
    if ($networkDevice.GUID) {
        $adapter = Get-NetAdapter -IncludeHidden | Where-Object { [guid]$_.InterfaceGuid -eq [guid]$networkDevice.GUID }
    }
    if (!$adapter) { Start-Sleep -Seconds 1 }
}
if (!$adapter) { throw 'Windows could not find the NetStorage loopback adapter.' }
if ($adapter.Name -ne $Alias) { Rename-NetAdapter -Name $adapter.Name -NewName $Alias }
Set-NetIPInterface -InterfaceAlias $Alias -AddressFamily IPv4 -Dhcp Disabled -AutomaticMetric Disabled -InterfaceMetric 9999
if (!(Get-NetIPAddress -InterfaceAlias $Alias -IPAddress $Address -ErrorAction SilentlyContinue)) {
    New-NetIPAddress -InterfaceAlias $Alias -IPAddress $Address -PrefixLength 30 | Out-Null
}
Disable-NetAdapterBinding -Name $Alias -ComponentID ms_server -Confirm:$false
$netbios = "HKLM:\SYSTEM\CurrentControlSet\Services\NetBT\Parameters\Interfaces\Tcpip_{$([guid]$adapter.InterfaceGuid)}"
New-Item -Path $netbios -Force | Out-Null
New-ItemProperty -Path $netbios -Name NetbiosOptions -PropertyType DWord -Value 2 -Force | Out-Null

$configDir = Join-Path $Install 'config'
$configFile = Join-Path $configDir 'stunnel.conf'
$config = (Get-Content -LiteralPath $verified['stunnel.conf'] -Raw).Replace('@INSTALL_DIR@', $Install)
if ($config -notmatch '(?m)^accept = 10\.255\.255\.2:445\s*$') { throw 'Invalid local SMB endpoint. Expected 10.255.255.2:445.' }
if ($config -notmatch '(?m)^connect = (\[?[0-9a-fA-F:.]+\]?):([0-9]{1,5})\s*$') { throw 'Invalid tunnel endpoint.' }
$remoteIp = [ipaddress]::Parse($Matches[1].Trim('[', ']'))
$remotePort = [int]$Matches[2]

$hosts = @(Get-Content -LiteralPath $HostsFile)
if ($hosts | Where-Object { $_ -notmatch '# NetStorage$' -and ($_ -split '#', 2)[0] -match '(?i)\sNETSTORAGE(?:\s|$)' }) {
    throw 'NETSTORAGE already exists in the hosts file.'
}
$previousConfig = if (Test-Path -LiteralPath $configFile) { [IO.File]::ReadAllBytes($configFile) }
$wasRunning = $existing.State -eq 'Running'
$savedSmbServer = Test-Path -LiteralPath $SmbServerState
$createdService = $false

try {
    if ($existing) { Stop-Service $Service }
    if (!(Test-NetStoragePort)) {
        $systemListener = Get-NetTCPConnection -LocalPort $LocalPort -State Listen -ErrorAction SilentlyContinue |
            Where-Object { $_.OwningProcess -eq 4 -and $_.LocalAddress -in $Address, '0.0.0.0', '::' }
        if (!$systemListener) { throw "TCP port ${Address}:$LocalPort is unavailable. Check which process is using it." }
        if (!$ClientOnly) {
            throw 'Windows file and printer sharing holds TCP 445. On a PC used only as an SMB client, run setup-windows10.cmd -ClientOnly to release it.'
        }
        Disable-NetStorageSmbServer $SmbServerState
        if (!(Test-NetStoragePort)) {
            if ($wasRunning) { Start-Service $Service }
            Write-Warning 'Restart Windows to release TCP 445, then run setup-windows10.cmd again.'
            exit 3010
        }
    }

    New-Item -ItemType Directory -Force -Path $configDir | Out-Null
    Copy-Item -LiteralPath $verified['client.pem'], $verified['ca.crt'] -Destination $configDir -Force
    Invoke-Checked icacls.exe @((Join-Path $configDir 'client.pem'), '/inheritance:r', '/grant:r', '*S-1-5-18:F', '*S-1-5-32-544:F')
    [IO.File]::WriteAllText($configFile, $config, [Text.UTF8Encoding]::new($false))

    $hosts = @($hosts | Where-Object { $_ -notmatch '# NetStorage$' }) + "$Address NETSTORAGE # NetStorage"
    [IO.File]::WriteAllLines($HostsFile, [string[]]$hosts, [Text.Encoding]::ASCII)
    Get-NetFirewallRule -Name $FirewallRule -ErrorAction SilentlyContinue | Remove-NetFirewallRule
    New-NetFirewallRule -Name $FirewallRule -DisplayName 'NetStorage tunnel (outbound)' -Direction Outbound -Action Allow `
        -Program $Exe -Protocol TCP -RemoteAddress $remoteIp.IPAddressToString -RemotePort $remotePort | Out-Null

    if (!$existing) {
        $result = Start-Process -FilePath $Exe -ArgumentList "-install -quiet `"$configFile`"" -Wait -PassThru
        if ($result.ExitCode -ne 0) { throw 'stunnel service installation failed.' }
        $createdService = $true
    }
    Invoke-Checked sc.exe @('config', $Service, 'depend=', 'Tcpip', 'start=', 'auto')
    Invoke-Checked sc.exe @('failure', $Service, 'reset=', '0', 'actions=', 'restart/60000/restart/60000/restart/60000')
    Invoke-Checked sc.exe @('failureflag', $Service, '1')
    Start-Service $Service
    $listener = $null
    for ($attempt = 0; $attempt -lt 10 -and !$listener; $attempt++) {
        $servicePid = (Get-CimInstance Win32_Service -Filter "Name='$Service'").ProcessId
        $listener = Get-NetTCPConnection -LocalAddress $Address -LocalPort $LocalPort -State Listen -ErrorAction SilentlyContinue |
            Where-Object OwningProcess -eq $servicePid
        if (!$listener) { Start-Sleep -Seconds 1 }
    }
    if (!$listener -or !(Test-NetConnection $Address -Port $LocalPort -InformationLevel Quiet)) {
        throw "stunnel did not bind to ${Address}:$LocalPort. Check $Install\stunnel.log."
    }
} catch {
    $setupError = $_
    if ($existing -or $createdService) { Stop-Service $Service -ErrorAction SilentlyContinue }
    if ($createdService) { Invoke-Checked sc.exe @('delete', $Service) }
    if ($null -ne $previousConfig) { [IO.File]::WriteAllBytes($configFile, [byte[]]$previousConfig) }
    if (!$savedSmbServer) { Restore-NetStorageSmbServer $SmbServerState }
    if ($wasRunning) { Start-Service $Service }
    throw $setupError
}
Remove-ItemProperty -Path 'HKLM:\SOFTWARE\NetStorage' -Name SmbPort -ErrorAction SilentlyContinue
Invoke-Checked sc.exe @('query', $Service)
Write-Host 'Run connect-z.bat in your regular Windows session to map Z: to \\NETSTORAGE\storage.'
