param([Parameter(Mandatory)][ValidateSet('allow', 'remove')][string]$Action)

$ErrorActionPreference = 'Stop'
$rule = 'DeskToDesk-SameAccountSync'
$settings = 'HKLM:\SOFTWARE\DrFixBoi\DeskToDesk'
try {
    if ($Action -eq 'remove') {
        if (Get-NetFirewallRule -Name $rule -ErrorAction SilentlyContinue) {
            Remove-NetFirewallRule -Name $rule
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

    if (Get-NetFirewallRule -Name $rule -ErrorAction SilentlyContinue) {
        Remove-NetFirewallRule -Name $rule
    }
    New-NetFirewallRule -Name $rule -DisplayName 'Desk to Desk sync over Tailscale' `
        -Direction Inbound -Action Allow -Protocol TCP -LocalPort 22279 -Profile Any `
        -LocalAddress '100.64.0.0/10' -RemoteAddress '100.64.0.0/10' `
        -InterfaceAlias $adapters -EdgeTraversalPolicy Block | Out-Null
    if (-not (Test-Path -LiteralPath $settings)) { New-Item -Path $settings -Force | Out-Null }
    New-ItemProperty -LiteralPath $settings -Name TailscaleSync -PropertyType DWord -Value 1 -Force | Out-Null
    exit 0
} catch {
    exit 1
}
