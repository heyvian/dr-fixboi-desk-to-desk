<#
.SYNOPSIS
Creates a writable, encrypted SMB folder share for a single Tailscale peer.
Run in elevated Windows PowerShell. The account must also have NTFS access.
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$Folder,
    [Parameter(Mandatory)][ValidatePattern('^[A-Za-z0-9_-]{1,40}$')][string]$Name,
    [Parameter(Mandatory)][string]$Account,
    [Parameter(Mandatory)][string]$PeerAddress,
    [string]$ResultFile
)
$ErrorActionPreference = 'Stop'
try {
    if ($Account -notmatch '^[^\\]+\\[^\\]+$') {
        throw 'Enter a specific Windows account as COMPUTER\User.'
    }
    $identity = [Security.Principal.NTAccount]::new($Account)
    $sid = $identity.Translate([Security.Principal.SecurityIdentifier]).Value
    if ($sid -notmatch '^S-1-5-21-(\d+-){3}[1-9]\d*$') {
        throw 'Choose a regular Windows user account.'
    }
    $peerIP = [ipaddress]::Parse($PeerAddress)
    $peer = $peerIP.GetAddressBytes()
    if ($peer.Count -ne 4 -or $peer[0] -ne 100 -or $peer[1] -lt 64 -or $peer[1] -gt 127) {
        throw 'Enter a Tailscale IPv4 address.'
    }
    $adapterIP = @(Get-NetIPAddress -AddressFamily IPv4 | Where-Object {
        $_.InterfaceAlias -eq 'Tailscale' -and $_.IPAddress -match '^100\.'
    })
    if ($adapterIP.Count -ne 1) {
        throw 'Connect Tailscale and verify the adapter has one IPv4 address.'
    }
    $item = Get-Item -LiteralPath $Folder
    if (-not $item.PSIsContainer -or $item.FullName -notmatch '^[A-Za-z]:\\.+' -or
        ($item.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
        throw 'Choose an ordinary folder below a local drive root.'
    }
    if (-not (Get-SmbServerConfiguration).RejectUnencryptedAccess) {
        throw 'Enable rejection of unencrypted SMB sessions before creating this share.'
    }
    $ruleName = "DrFixBoi-DriveLink-$Name"
    if ((Get-SmbShare -Name $Name -ErrorAction SilentlyContinue) -or
        (Get-NetFirewallRule -Name $ruleName -ErrorAction SilentlyContinue)) {
        throw 'That share or firewall rule already exists. Choose a new name.'
    }
    $firewall = @{
        Name = $ruleName
        DisplayName = "Desk to Desk $Name"
        Direction = 'Inbound'
        Action = 'Allow'
        Protocol = 'TCP'
        LocalPort = 445
        LocalAddress = $adapterIP[0].IPAddress
        RemoteAddress = $peerIP.IPAddressToString
        InterfaceAlias = $adapterIP[0].InterfaceAlias
        Profile = 'Any'
    }
    New-NetFirewallRule @firewall | Out-Null
    try {
        New-SmbShare -Name $Name -Path $item.FullName -ChangeAccess $Account -EncryptData $true -CachingMode None | Out-Null
    } catch {
        Remove-NetFirewallRule -Name $ruleName
        throw
    }
    $shareAddress = ('\\{0}\{1}' -f $adapterIP[0].IPAddress, $Name)
    if ($ResultFile) {
        $shareAddress | Set-Content -LiteralPath $ResultFile -Encoding UTF8
    } else {
        Write-Output $shareAddress
    }
} catch {
    if ($ResultFile) {
        $_.Exception.Message | Set-Content -LiteralPath $ResultFile -Encoding UTF8
        exit 1
    }
    throw
}
