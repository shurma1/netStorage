#requires -RunAsAdministrator
$ErrorActionPreference = 'Stop'
$Root = Join-Path $env:ProgramData 'NetStorage'
$Install = Join-Path $Root 'stunnel'
$InstanceFile = Join-Path $Root 'adapter.txt'
$Alias = 'NetStorage-Loopback'
$Address = '10.255.255.2'
$Exe = Join-Path $Install 'bin\stunnel.exe'
$HostsFile = Join-Path $env:SystemRoot 'System32\drivers\etc\hosts'
$FirewallRule = 'NetStorageTunnel'
$Service = 'stunnel'

function Invoke-Checked([string]$File, [string[]]$Arguments) {
    & $File @Arguments
    if ($LASTEXITCODE -ne 0) { throw "$File failed with exit code $LASTEXITCODE." }
}

$verified = @{}
foreach ($line in Get-Content -LiteralPath (Join-Path $PSScriptRoot 'SHA256SUMS.txt')) {
    if ($line -notmatch '^([0-9a-f]{64})  ([a-zA-Z0-9._-]+)$') { throw 'Invalid checksum manifest.' }
    $expected = $Matches[1]
    $name = $Matches[2]
    $item = Join-Path $PSScriptRoot $name
    if ((Get-FileHash -LiteralPath $item -Algorithm SHA256).Hash -ne $expected) {
        throw "SHA-256 mismatch for $name."
    }
    $verified[$name] = $item
    Unblock-File -LiteralPath $item
}
$package = @($verified.Keys | Where-Object { $_ -match '^stunnel-[0-9.]+-win64-installer\.exe$' })
if ($package.Count -ne 1) { throw 'The stunnel installer is missing.' }
foreach ($required in 'client.pem', 'ca.crt', 'stunnel.conf', 'netstorage-loopback.exe') {
    if (!$verified.ContainsKey($required)) { throw "Missing $required." }
}

$existing = Get-CimInstance Win32_Service -Filter "Name='$Service'"
if ($existing -and $existing.PathName -notlike "*$Exe*") {
    throw 'Another stunnel installation already owns the stunnel service.'
}
if ($existing) { Stop-Service $Service }
New-Item -ItemType Directory -Force -Path $Root | Out-Null
if ((Get-Item -LiteralPath $Root).Attributes -band [IO.FileAttributes]::ReparsePoint) {
    throw 'The NetStorage installation directory is a reparse point.'
}
Invoke-Checked icacls.exe @($Root, '/inheritance:r', '/grant:r', '*S-1-5-18:(OI)(CI)F', '*S-1-5-32-544:(OI)(CI)F')
New-Item -ItemType Directory -Force -Path $Install | Out-Null
Copy-Item -LiteralPath $verified['netstorage-loopback.exe'] -Destination $Root -Force
$helper = Join-Path $Root 'netstorage-loopback.exe'

$installedVersion = Join-Path $Root 'stunnel-version.txt'
if (!(Test-Path -LiteralPath $Exe) -or !(Test-Path -LiteralPath $installedVersion) -or
    (Get-Content -LiteralPath $installedVersion -Raw).Trim() -ne $package[0]) {
    $result = Start-Process -FilePath $verified[$package[0]] -ArgumentList "/S /AllUsers /D=$Install" -Wait -PassThru
    if ($result.ExitCode -ne 0 -or !(Test-Path -LiteralPath $Exe)) { throw 'stunnel installation failed.' }
    Set-Content -LiteralPath $installedVersion -Value $package[0] -Encoding Ascii
    if (Get-Service $Service -ErrorAction SilentlyContinue) { Stop-Service $Service }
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
New-Item -ItemType Directory -Force -Path $configDir | Out-Null
Copy-Item -LiteralPath $verified['client.pem'], $verified['ca.crt'] -Destination $configDir -Force
Invoke-Checked icacls.exe @((Join-Path $configDir 'client.pem'), '/inheritance:r', '/grant:r', '*S-1-5-18:F', '*S-1-5-32-544:F')
$config = (Get-Content -LiteralPath $verified['stunnel.conf'] -Raw).Replace('@INSTALL_DIR@', $Install)
if ($config -notmatch '(?m)^connect = (\[?[0-9a-fA-F:.]+\]?):([0-9]{1,5})\s*$') { throw 'Invalid tunnel endpoint.' }
$remoteIp = [ipaddress]::Parse($Matches[1].Trim('[', ']'))
$remotePort = [int]$Matches[2]
[IO.File]::WriteAllText($configFile, $config, [Text.UTF8Encoding]::new($false))

$hosts = @(Get-Content -LiteralPath $HostsFile)
if ($hosts | Where-Object { $_ -notmatch '# NetStorage$' -and ($_ -split '#', 2)[0] -match '(?i)\sNETSTORAGE(?:\s|$)' }) {
    throw 'NETSTORAGE already exists in the hosts file.'
}
$hosts = @($hosts | Where-Object { $_ -notmatch '# NetStorage$' }) + "$Address NETSTORAGE # NetStorage"
[IO.File]::WriteAllLines($HostsFile, [string[]]$hosts, [Text.Encoding]::ASCII)
Get-NetFirewallRule -Name $FirewallRule -ErrorAction SilentlyContinue | Remove-NetFirewallRule
New-NetFirewallRule -Name $FirewallRule -DisplayName 'NetStorage tunnel (outbound)' -Direction Outbound -Action Allow `
    -Program $Exe -Protocol TCP -RemoteAddress $remoteIp.IPAddressToString -RemotePort $remotePort | Out-Null

if (!(Get-Service $Service -ErrorAction SilentlyContinue)) {
    $result = Start-Process -FilePath $Exe -ArgumentList "-install -quiet `"$configFile`"" -Wait -PassThru
    if ($result.ExitCode -ne 0) { throw 'stunnel service installation failed.' }
}
Invoke-Checked sc.exe @('config', $Service, 'depend=', 'Tcpip', 'start=', 'auto')
Invoke-Checked sc.exe @('failure', $Service, 'reset=', '0', 'actions=', 'restart/60000/restart/60000/restart/60000')
Invoke-Checked sc.exe @('failureflag', $Service, '1')
Start-Service $Service
$servicePid = (Get-CimInstance Win32_Service -Filter "Name='$Service'").ProcessId
$listener = Get-NetTCPConnection -LocalAddress $Address -LocalPort 445 -State Listen -ErrorAction SilentlyContinue |
    Where-Object OwningProcess -eq $servicePid
if (!$listener -or !(Test-NetConnection $Address -Port 445 -InformationLevel Quiet)) {
    throw "stunnel did not bind to ${Address}:445. Check $Install\stunnel.log."
}
Invoke-Checked sc.exe @('query', $Service)
Write-Host 'Open Explorer in your regular Windows session and connect Z: to \\NETSTORAGE\storage.'
