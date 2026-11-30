param(
    [Parameter(Mandatory)][string]$RustDesk,
    [Parameter(Mandatory)][string]$PeerAddress,
    [Parameter(Mandatory)][string]$LocalAddress,
    [Parameter(Mandatory)][string]$ResultFile
)
$ErrorActionPreference = 'Stop'
$report = $null

function Read-Option([string]$Name) {
    $stdout = [IO.Path]::GetTempFileName()
    try {
        $capture = @{
            FilePath = $RustDesk
            ArgumentList = @('--option', $Name)
            NoNewWindow = $true
            Wait = $true
            PassThru = $true
            RedirectStandardOutput = $stdout
        }
        $process = Start-Process @capture
        if ($process.ExitCode -ne 0) { throw "RustDesk could not read $Name." }
        return ([string](Get-Content -LiteralPath $stdout -Raw)).Trim()
    } finally {
        Remove-Item -LiteralPath $stdout -Force
    }
}

function Set-Option([string]$Name, [string]$Value) {
    $process = Start-Process -FilePath $RustDesk -ArgumentList @('--option', $Name, $Value) -NoNewWindow -Wait -PassThru
    if ($process.ExitCode -ne 0 -or (Read-Option $Name) -ne $Value) {
        throw "RustDesk did not apply $Name. Check that its installed service is running and settings are unlocked."
    }
}

try {
    $report = [IO.StreamWriter]::new(
        [IO.File]::Open($ResultFile, [IO.FileMode]::Truncate, [IO.FileAccess]::Write, [IO.FileShare]::Read),
        [Text.Encoding]::UTF8
    )
    $local = Get-NetIPAddress -IPAddress $LocalAddress -AddressFamily IPv4
    if ($local.InterfaceAlias -notlike 'Tailscale*') { throw 'Connect the Tailscale adapter before configuring the host.' }
    $service = Get-Service -Name 'RustDesk' -ErrorAction SilentlyContinue
    if (-not $service) { throw 'The RustDesk Windows service is missing. Install RustDesk from Setup first.' }
    if ($service.Status -ne 'Running') {
        Start-Service -InputObject $service
        $service.WaitForStatus('Running', [TimeSpan]::FromSeconds(15))
    }
    $ruleName = 'DrFixBoi-VIAN-RustDesk'
    if ((Read-Option 'direct-server') -eq 'Y') { Set-Option 'direct-server' 'N' }
    # RustDesk's dual-stack listener can report the same IPv4 peer as an IPv6-mapped address.
    $mappedPeer = [ipaddress]::Parse($PeerAddress).MapToIPv6().IPAddressToString
    Set-Option 'whitelist' "$PeerAddress/32,$($mappedPeer)/128"
    Set-Option 'approve-mode' 'password'
    Set-Option 'verification-method' 'use-permanent-password'
    Set-Option 'direct-access-port' '21118'
    if (Get-NetFirewallRule -Name $ruleName -ErrorAction SilentlyContinue) {
        Remove-NetFirewallRule -Name $ruleName
    }
    $firewall = @{
        Name = $ruleName
        DisplayName = 'Desk to Desk RustDesk over Tailscale'
        Program = $RustDesk
        Direction = 'Inbound'
        Action = 'Allow'
        Protocol = 'TCP'
        LocalPort = 21118
        LocalAddress = $LocalAddress
        RemoteAddress = $PeerAddress
        InterfaceAlias = $local.InterfaceAlias
        Profile = 'Any'
    }
    New-NetFirewallRule @firewall | Out-Null
    Set-Option 'direct-server' 'Y'
    $report.WriteLine('OK')
} catch {
    if (-not $report) { throw }
    $report.WriteLine($_.Exception.Message)
    exit 1
} finally {
    if ($report) { $report.Dispose() }
}
