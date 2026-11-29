param(
    [Parameter(Mandatory)][string]$LocalIP,
    [Parameter(Mandatory)][string]$PeerIP,
    [Parameter(Mandatory)][int]$Port,
    [Parameter(Mandatory)][int]$AppPid
)

$ErrorActionPreference = 'Stop'
$rule = 'DeskToDesk-SyncPairing-' + [guid]::NewGuid().ToString('N')
$added = $false
try {
    foreach ($text in @($LocalIP, $PeerIP)) {
        $ip = [Net.IPAddress]::Parse($text)
        $bytes = $ip.GetAddressBytes()
        if ($bytes.Length -ne 4 -or $bytes[0] -ne 100 -or $bytes[1] -lt 64 -or $bytes[1] -gt 127) {
            throw 'Pairing requires Tailscale IPv4 addresses.'
        }
    }
    if ($Port -ne 22278 -or $LocalIP -eq $PeerIP) { throw 'Invalid pairing endpoint.' }
    $adapter = Get-NetIPAddress -AddressFamily IPv4 -IPAddress $LocalIP | Select-Object -First 1
    if ($adapter.InterfaceAlias -notlike 'Tailscale*') { throw 'Choose a Tailscale interface.' }
    $process = Get-Process -Id $AppPid
    if (-not $process.Path) { throw 'Desk to Desk is not running.' }

    function Test-Listener {
        $null -ne (Get-NetTCPConnection -OwningProcess $AppPid -LocalAddress $LocalIP -LocalPort $Port `
            -State Listen -ErrorAction SilentlyContinue)
    }

    if (-not (Test-Listener)) { exit 1 }
    New-NetFirewallRule -Name $rule -DisplayName 'Desk to Desk temporary sync pairing' `
        -Direction Inbound -Action Allow -Protocol TCP -LocalPort $Port `
        -LocalAddress $LocalIP -RemoteAddress $PeerIP -InterfaceAlias $adapter.InterfaceAlias `
        -Program $process.Path -EdgeTraversalPolicy Block | Out-Null
    $added = $true
    $limit = [Diagnostics.Stopwatch]::StartNew()
    while ($limit.Elapsed.TotalSeconds -lt 125 -and (Test-Listener)) {
        Start-Sleep -Milliseconds 500
    }
    exit 0
} catch {
    exit 1
} finally {
    if ($added) { Remove-NetFirewallRule -Name $rule -ErrorAction SilentlyContinue }
}
