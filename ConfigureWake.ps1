param(
    [Parameter(Mandatory)][string]$InterfaceIndex,
    [Parameter(Mandatory)][ValidateSet('off', 'keep')][string]$FastStartup
)

$ErrorActionPreference = 'Stop'
try {
    $adapter = Get-NetAdapter -Physical | Where-Object {
        $_.ifIndex -eq [int]$InterfaceIndex -and ("$($_.MediaType)" -eq '802.3' -or $_.NdisPhysicalMedium -eq 14) -and
        "$($_.PhysicalMediaType)" -notmatch '802.11|Wireless'
    }
    if (-not $adapter) { throw 'Choose a physical wired Ethernet adapter.' }
    $adapterName = [WildcardPattern]::Escape($adapter.Name)
    $changes = 0
    try {
        Set-NetAdapterPowerManagement -Name $adapterName -WakeOnMagicPacket Enabled -NoRestart
        $changes = $changes -bor 1
    } catch {}

    $driverOptions = Get-NetAdapterAdvancedProperty -Name $adapterName -AllProperties -ErrorAction SilentlyContinue
    foreach ($option in $driverOptions) {
        if ($option.RegistryKeyword -notin @('*WakeOnMagicPacket', 'S5WakeOnLAN', 'ShutdownWakeOnLan') -or
            '1' -notin $option.ValidRegistryValues) { continue }
        try {
            Set-NetAdapterAdvancedProperty -Name $adapterName -RegistryKeyword $option.RegistryKeyword `
                -RegistryValue '1' -NoRestart
            $changes = $changes -bor 2
        } catch {}
    }
    if ($FastStartup -eq 'off') {
        Set-ItemProperty -LiteralPath 'HKLM:\SYSTEM\CurrentControlSet\Control\Session Manager\Power' `
            -Name HiberbootEnabled -Type DWord -Value 0
        $changes = $changes -bor 4
    }
    exit $changes
} catch {
    exit 128
}
