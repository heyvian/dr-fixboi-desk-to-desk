param(
    [Parameter(Mandatory)][ValidateSet('install', 'remove')][string]$Operation,
    [Parameter(Mandatory)][ValidateSet('services', 'wake')][string]$Role,
    [Parameter(Mandatory)][string]$Source,
    [Parameter(Mandatory)][string]$Config
)

$ErrorActionPreference = 'Stop'
$taskName = if ($Role -eq 'services') { 'Desk to Desk Service Recovery' } else { 'Desk to Desk Wake Sender' }
$root = Join-Path ([Environment]::GetFolderPath('ProgramFiles')) 'Desk to Desk Recovery'

try {
    if (Test-Path -LiteralPath $root) {
        if ((Get-Item -LiteralPath $root -Force).Attributes -band [IO.FileAttributes]::ReparsePoint) {
            throw 'The Desk to Desk Recovery folder must be a regular folder.'
        }
    } elseif ($Operation -eq 'install') {
        New-Item -ItemType Directory -Path $root | Out-Null
    }

    if ($Operation -eq 'install') {
        $acl = Get-Acl -LiteralPath $root
        $acl.SetAccessRuleProtection($true, $false)
        foreach ($entry in @($acl.Access)) { $acl.RemoveAccessRuleAll($entry) }
        $inherit = [Security.AccessControl.InheritanceFlags]'ContainerInherit, ObjectInherit'
        foreach ($sid in @('S-1-5-18', 'S-1-5-32-544')) {
            $identity = [Security.Principal.SecurityIdentifier]::new($sid)
            $rule = [Security.AccessControl.FileSystemAccessRule]::new(
                $identity, 'FullControl', $inherit, 'None', 'Allow')
            $acl.AddAccessRule($rule)
        }
        $acl.SetOwner([Security.Principal.SecurityIdentifier]::new('S-1-5-32-544'))
        Set-Acl -LiteralPath $root -AclObject $acl

        if (-not (Test-Path -LiteralPath (Join-Path $Source 'python/pythonw.exe') -PathType Leaf)) {
            throw 'Install Desk to Desk from Windows Setup before adding a background task.'
        }
        $directory = Join-Path $root ($Role + '-' + [guid]::NewGuid().ToString('N'))
        New-Item -ItemType Directory -Path $directory | Out-Null
        Copy-Item -LiteralPath (Join-Path $Source 'python') -Destination $directory -Recurse
        Copy-Item -LiteralPath (Join-Path $Source 'recovery.py') -Destination $directory
        Copy-Item -LiteralPath $Config -Destination (Join-Path $directory 'pairing.json')

        if ($Role -eq 'services') {
            Get-Service -Name 'Tailscale', 'RustDesk' | Out-Null
            foreach ($name in @('Tailscale', 'RustDesk')) {
                Set-Service -Name $name -StartupType Automatic
                & (Join-Path $env:SystemRoot 'System32/sc.exe') failure $name reset= 86400 actions= restart/5000/restart/15000/restart/60000 | Out-Null
                if ($LASTEXITCODE -ne 0) { throw "Could not enable restart on failure for $name." }
            }
        }

        $action = New-ScheduledTaskAction -Execute (Join-Path $directory 'python/pythonw.exe') `
            -Argument ('-I -B "{0}" --agent "{1}"' -f (Join-Path $directory 'recovery.py'), $directory) `
            -WorkingDirectory $directory
        $principal = New-ScheduledTaskPrincipal -UserId 'SYSTEM' -LogonType ServiceAccount
        $settings = New-ScheduledTaskSettingsSet -ExecutionTimeLimit ([TimeSpan]::Zero) `
            -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable `
            -MultipleInstances IgnoreNew -RestartCount 3 -RestartInterval ([TimeSpan]::FromMinutes(1))

        if (Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue) {
            Stop-ScheduledTask -TaskName $taskName
        }
        Register-ScheduledTask -TaskName $taskName -Action $action -Principal $principal `
            -Trigger (New-ScheduledTaskTrigger -AtStartup) -Settings $settings -Force | Out-Null
        Start-ScheduledTask -TaskName $taskName
    } else {
        if (Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue) {
            Stop-ScheduledTask -TaskName $taskName
            Unregister-ScheduledTask -TaskName $taskName -Confirm:$false
        }
    }

    if (Test-Path -LiteralPath $root) {
        Get-ChildItem -LiteralPath $root -Directory -Filter "$Role-*" | Where-Object {
            $_.Name -match "^$Role-[a-f0-9]{32}$" -and $_.FullName -ne $directory -and
            -not ($_.Attributes -band [IO.FileAttributes]::ReparsePoint)
        } | Remove-Item -Recurse -Force -ErrorAction SilentlyContinue
    }
    exit 0
} catch {
    exit 1
}
