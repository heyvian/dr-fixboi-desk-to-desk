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
$report = $null

function Write-ShareResult([string]$Message) {
    if ($report) {
        $report.WriteLine($Message)
        $report.Flush()
    } else {
        Write-Output $Message
    }
}

function Test-MatchingShare($Share, $Rule, $FolderPath, $AccountSid, $Firewall) {
    if ($Share.Path.TrimEnd('\') -ine $FolderPath.TrimEnd('\') -or
        -not $Share.EncryptData -or $Share.CachingMode -ne 'None' -or
        $Rule.Direction -ne 'Inbound' -or $Rule.Action -ne 'Allow' -or $Rule.Enabled -ne 'True' -or
        $Rule.Profile -ne 'Any' -or $Rule.DisplayName -ne $Firewall.DisplayName) {
        return $false
    }
    $access = @(Get-SmbShareAccess -Name $Share.Name)
    if ($access.Count -ne 1 -or $access[0].AccessControlType -ne 'Allow' -or
        $access[0].AccessRight -ne 'Change') {
        return $false
    }
    $existingIdentity = [Security.Principal.NTAccount]::new($access[0].AccountName)
    if ($existingIdentity.Translate([Security.Principal.SecurityIdentifier]).Value -ne $AccountSid) {
        return $false
    }
    $addresses = $Rule | Get-NetFirewallAddressFilter
    $ports = $Rule | Get-NetFirewallPortFilter
    $interface = $Rule | Get-NetFirewallInterfaceFilter
    $localAddresses = @($addresses.LocalAddress)
    $remoteAddresses = @($addresses.RemoteAddress)
    $localPorts = @($ports.LocalPort)
    $interfaces = @($interface.InterfaceAlias)
    return ($localAddresses.Count -eq 1 -and
        $localAddresses[0] -in @($Firewall.LocalAddress, "$($Firewall.LocalAddress)/32") -and
        $remoteAddresses.Count -eq 1 -and
        $remoteAddresses[0] -in @($Firewall.RemoteAddress, "$($Firewall.RemoteAddress)/32") -and
        $localPorts.Count -eq 1 -and $localPorts[0] -eq '445' -and
        $ports.Protocol -in @('TCP', '6') -and
        $interfaces.Count -eq 1 -and $interfaces[0] -eq $Firewall.InterfaceAlias)
}

try {
    if ($ResultFile) {
        $report = [IO.StreamWriter]::new(
            [IO.File]::Open($ResultFile, [IO.FileMode]::Truncate, [IO.FileAccess]::Write, [IO.FileShare]::Read),
            [Text.Encoding]::UTF8
        )
    }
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
    $shareAddress = ('\\{0}\{1}' -f $adapterIP[0].IPAddress, $Name)
    $shares = @(Get-SmbShare -Name $Name -ErrorAction SilentlyContinue)
    $rules = @(Get-NetFirewallRule -Name $ruleName -ErrorAction SilentlyContinue)
    if ($shares.Count -or $rules.Count) {
        if ($shares.Count -eq 1 -and $rules.Count -eq 1 -and
            (Test-MatchingShare $shares[0] $rules[0] $item.FullName $sid $firewall)) {
            Write-ShareResult $shareAddress
            return
        }
        throw 'A share or firewall rule with that name already exists with different settings. Choose a different share name.'
    }
    New-NetFirewallRule @firewall | Out-Null
    $created = $false
    try {
        New-SmbShare -Name $Name -Path $item.FullName -ChangeAccess $Account -EncryptData $true -CachingMode None | Out-Null
        $created = $true
        Write-ShareResult $shareAddress
    } catch {
        if ($created) { Remove-SmbShare -Name $Name -Force -ErrorAction SilentlyContinue }
        Remove-NetFirewallRule -Name $ruleName -ErrorAction SilentlyContinue
        throw
    }
} catch {
    if ($report) {
        Write-ShareResult $_.Exception.Message
        exit 1
    }
    throw
} finally {
    if ($report) { $report.Dispose() }
}
