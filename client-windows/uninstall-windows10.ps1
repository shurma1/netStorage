$ErrorActionPreference = 'Stop'
$Root = Join-Path $env:ProgramData 'NetStorage'
$Install = Join-Path $Root 'stunnel'
$InstanceFile = Join-Path $Root 'adapter.txt'
$HostsFile = Join-Path $env:SystemRoot 'System32\drivers\etc\hosts'

$drive = Get-SmbMapping -LocalPath 'Z:' -ErrorAction SilentlyContinue
if ($drive.RemotePath -ieq '\\NETSTORAGE\storage') {
    Remove-SmbMapping -LocalPath 'Z:' -UpdateProfile -Force
}
$principal = [Security.Principal.WindowsPrincipal]::new([Security.Principal.WindowsIdentity]::GetCurrent())
if (!$principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    $result = Start-Process powershell.exe -Verb RunAs -Wait -PassThru `
        -ArgumentList "-NoProfile -ExecutionPolicy Bypass -File `"$PSCommandPath`""
    exit $result.ExitCode
}
$service = Get-CimInstance Win32_Service -Filter "Name='stunnel'"
if ($service -and $service.PathName -like "*$(Join-Path $Install 'bin\stunnel.exe')*") {
    Stop-Service stunnel
    & sc.exe delete stunnel
    if ($LASTEXITCODE -ne 0) { throw 'Could not remove the stunnel service.' }
}
$installer = Join-Path $Install 'uninstall.exe'
if (Test-Path -LiteralPath $installer) {
    $result = Start-Process -FilePath $installer -ArgumentList '/S /AllUsers' -Wait -PassThru
    if ($result.ExitCode -ne 0) { throw 'stunnel uninstaller failed.' }
}
if (Test-Path -LiteralPath $InstanceFile) {
    $instance = (Get-Content -LiteralPath $InstanceFile -Raw).Trim()
    & (Join-Path $Root 'netstorage-loopback.exe') remove $instance
    if ($LASTEXITCODE -ne 0) { throw 'Could not remove the NetStorage loopback adapter.' }
}
$hosts = @(Get-Content -LiteralPath $HostsFile | Where-Object { $_ -notmatch '# NetStorage$' })
[IO.File]::WriteAllLines($HostsFile, [string[]]$hosts, [Text.Encoding]::ASCII)
Get-NetFirewallRule -Name 'NetStorageTunnel' -ErrorAction SilentlyContinue | Remove-NetFirewallRule
Remove-ItemProperty -Path 'HKLM:\SOFTWARE\NetStorage' -Name SmbPort -ErrorAction SilentlyContinue
$SmbServerState = Join-Path $Root 'smb-server-state.json'
if (Test-Path -LiteralPath $SmbServerState) {
    . (Join-Path $PSScriptRoot 'smb-server-state.ps1')
    Restore-NetStorageSmbServer $SmbServerState
}
if (Test-Path -LiteralPath $Root) { Remove-Item -LiteralPath $Root -Recurse -Force }
Write-Host 'If Explorer still shows Z:, disconnect the NetStorage drive from your regular Windows session.'
