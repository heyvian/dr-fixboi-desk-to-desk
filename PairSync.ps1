param(
    [Parameter(Mandatory)][ValidateSet('allow', 'remove')][string]$Action,
    [string]$EnginePath
)

$ErrorActionPreference = 'Stop'
$rule = 'DeskToDesk-SameAccountSync'
$transferRule = 'DeskToDesk-TailnetFileTransfer'
$settings = 'HKLM:\SOFTWARE\DrFixBoi\DeskToDesk'
try {
    if ($Action -eq 'remove') {
        foreach ($name in @($rule, $transferRule)) {
            if (Get-NetFirewallRule -Name $name -ErrorAction SilentlyContinue) {
                Remove-NetFirewallRule -Name $name
            }
        }
        if (Test-Path -LiteralPath $settings) {
            Remove-ItemProperty -LiteralPath $settings -Name TailscaleSync -ErrorAction SilentlyContinue
        }
        exit 0
    }

    $adapters = @(Get-NetAdapter -IncludeHidden | Where-Object {
        $_.InterfaceDescription -eq 'Tailscale Tunnel' -or $_.Name -eq 'Tailscale'
    } | Select-Object -ExpandProperty Name)
    if (-not $adapters) { throw 'Tailscale is not ready.' }
    if (-not $EnginePath -or -not (Test-Path -LiteralPath $EnginePath -PathType Leaf)) {
        throw 'The Desk to Desk sync engine is missing.'
    }

    foreach ($name in @($rule, $transferRule)) {
        if (Get-NetFirewallRule -Name $name -ErrorAction SilentlyContinue) {
            Remove-NetFirewallRule -Name $name
        }
    }
    New-NetFirewallRule -Name $rule -DisplayName 'Desk to Desk sync over Tailscale' `
        -Direction Inbound -Action Allow -Protocol TCP -LocalPort 22279 -Profile Any `
        -LocalAddress '100.64.0.0/10' -RemoteAddress '100.64.0.0/10' `
        -InterfaceAlias $adapters -EdgeTraversalPolicy Block | Out-Null
    New-NetFirewallRule -Name $transferRule -DisplayName 'Desk to Desk direct file transfers over Tailscale' `
        -Direction Inbound -Action Allow -Protocol TCP -LocalPort 22000 -Profile Any -Program $EnginePath `
        -LocalAddress '100.64.0.0/10' -RemoteAddress '100.64.0.0/10' `
        -InterfaceAlias $adapters -EdgeTraversalPolicy Block | Out-Null
    if (-not (Test-Path -LiteralPath $settings)) { New-Item -Path $settings -Force | Out-Null }
    New-ItemProperty -LiteralPath $settings -Name TailscaleSync -PropertyType DWord -Value 2 -Force | Out-Null
    exit 0
} catch {
    exit 1
}
