function Disable-NetStorageSmbServer([string]$StateFile) {
    $server = Get-Service LanmanServer
    if ($server.DependentServices.Count -or
        @(Get-SmbShare | Where-Object { !$_.Special }).Count -or
        @(Get-SmbSession).Count) {
        throw 'This PC shares resources over SMB or has dependent services. Its Windows Server service must stay enabled.'
    }

    $registry = Get-ItemProperty -LiteralPath 'HKLM:\SYSTEM\CurrentControlSet\Services\LanmanServer'
    $startMode = switch ($registry.Start) {
        2 { if ($registry.DelayedAutoStart -eq 1) { 'delayed-auto' } else { 'auto' } }
        3 { 'demand' }
        4 { 'disabled' }
        default { throw 'Unable to save the Windows Server service startup mode.' }
    }
    if (!(Test-Path -LiteralPath $StateFile)) {
        @{ Startup = $startMode; WasRunning = $server.Status -eq 'Running' } |
            ConvertTo-Json -Compress | Set-Content -LiteralPath $StateFile -Encoding Ascii
    }
    Set-Service LanmanServer -StartupType Disabled
    if ($server.Status -ne 'Stopped') { Stop-Service LanmanServer }
    foreach ($name in 'srv2', 'srvnet') {
        $driver = Get-Service -Name $name -ErrorAction SilentlyContinue
        if ($driver -and $driver.Status -ne 'Stopped') {
            # Some Windows builds keep the listener until these drivers unload or Windows restarts.
            Stop-Service -InputObject $driver -ErrorAction SilentlyContinue
        }
    }
}

function Restore-NetStorageSmbServer([string]$StateFile) {
    if (!(Test-Path -LiteralPath $StateFile)) { return }
    $state = Get-Content -LiteralPath $StateFile -Raw | ConvertFrom-Json
    if ($state.Startup -notin 'auto', 'delayed-auto', 'demand', 'disabled' -or
        $state.WasRunning -isnot [bool]) {
        throw 'The Windows Server service backup is invalid.'
    }
    & sc.exe config LanmanServer 'start=' $state.Startup | Out-Null
    if ($LASTEXITCODE -ne 0) { throw 'Could not restore the Windows Server service startup mode.' }
    if ($state.WasRunning) { Start-Service LanmanServer }
    Remove-Item -LiteralPath $StateFile
}
