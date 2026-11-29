param([Parameter(Mandatory)][string]$Payload)
$ErrorActionPreference = 'Stop'
$script = Join-Path $Payload 'RecoveryWorker.ps1'
$config = Join-Path $env:RUNNER_TEMP ('desk-to-desk-agent-' + [guid]::NewGuid().ToString('N') + '.json')
$taskName = 'Desk to Desk Wake Sender'
$protectedFolder = Join-Path ([Environment]::GetFolderPath('ProgramFiles')) 'Desk to Desk Recovery'
@{
    role = 'wake'
    relay = 'https://127.0.0.1:1/recovery-relay.php'
    token = 'a' * 64
    name = 'isolated wake test'
    key = 'b' * 64
    mac = '02:11:22:33:44:55'
} | ConvertTo-Json -Compress | Set-Content -LiteralPath $config -Encoding utf8

try {
    & powershell.exe -NoProfile -NonInteractive -ExecutionPolicy Bypass -File $script install wake $Payload $config
    if ($LASTEXITCODE -ne 0) { throw 'Could not install the independent wake sender.' }
    Start-Sleep -Seconds 4
    $task = Get-ScheduledTask -TaskName $taskName
    if ($task.State -ne 'Running' -or $task.Principal.UserId -notin @('SYSTEM', 'NT AUTHORITY\SYSTEM', 'S-1-5-18') -or
        -not $task.Actions.Execute.StartsWith($protectedFolder, [StringComparison]::OrdinalIgnoreCase)) {
        throw 'The wake task did not start using the protected runtime.'
    }
    $allowed = @('S-1-5-18', 'S-1-5-32-544')
    $rules = (Get-Acl -LiteralPath $task.Actions.WorkingDirectory).GetAccessRules(
        $true, $true, [System.Security.Principal.SecurityIdentifier])
    if ($rules.IdentityReference.Value | Where-Object { $_ -notin $allowed }) {
        throw 'The wake sender folder is accessible to an unexpected principal.'
    }
} finally {
    & powershell.exe -NoProfile -NonInteractive -ExecutionPolicy Bypass -File $script remove wake $Payload $config
    Remove-Item -LiteralPath $config -ErrorAction SilentlyContinue
    if (Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue) {
        throw 'The wake sender task was not removed.'
    }
}
Write-Host 'Independent background wake task, protected runtime, and cleanup passed.'
