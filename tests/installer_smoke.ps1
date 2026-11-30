param([Parameter(Mandatory)][string]$Version)
$ErrorActionPreference = 'Stop'

function Run-Setup([string]$Executable) {
    $log = Join-Path $env:RUNNER_TEMP ('VIAN-setup-' + [guid]::NewGuid() + '.log')
    $process = Start-Process -FilePath $Executable -ArgumentList @(
        '/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART', "/LOG=""$log"""
    ) -Wait -PassThru
    if ($process.ExitCode -ne 0) {
        Get-Content -LiteralPath $log -Tail 75
        $engineLog = Join-Path $env:LOCALAPPDATA 'DrFixBoi/DriveLink/engine/launcher.log'
        if (Test-Path -LiteralPath $engineLog) {
            Get-Content -LiteralPath $engineLog -Tail 60
        }
        throw "$Executable returned Windows exit code $($process.ExitCode)."
    }
}

$installer = (Resolve-Path 'dist/Desk-to-Desk-Windows-x64-Setup.exe').Path
$program = Join-Path $env:LOCALAPPDATA 'Programs/VIAN'
$payload = Join-Path $program "versions/$Version"
$payload = $payload.Replace('/', '\')
$legacy = Join-Path $program '0.3.0'
$settings = Join-Path $env:LOCALAPPDATA 'DrFixBoi/DriveLink'
New-Item -ItemType Directory -Path $settings, $legacy -Force | Out-Null
Set-Content -LiteralPath (Join-Path $settings 'installer-test.txt') -Value 'keep VIAN settings'
Set-Content -LiteralPath (Join-Path $legacy 'legacy-install.txt') -Value 'keep old ZIP files'
$menu = Join-Path ([Environment]::GetFolderPath('Programs')) 'Desk to Desk.lnk'
$startupKey = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Run'
$startupName = 'DrFixBoiDeskToDesk'
$startupCommand = '"{0}" -B "{1}" --startup' -f (Join-Path $payload 'python\pythonw.exe'), (Join-Path $payload 'drive_link.py')

function Get-StartupCommand {
    if (Test-Path -LiteralPath $startupKey) {
        (Get-Item -LiteralPath $startupKey).GetValue($startupName)
    }
}

Run-Setup $installer
if (Get-StartupCommand) {
    throw 'Setup enabled startup without asking.'
}
$shortcut = (New-Object -ComObject WScript.Shell).CreateShortcut($menu)
if ($shortcut.TargetPath -ne (Join-Path $payload 'python/pythonw.exe').Replace('/', '\')) {
    throw 'Desk to Desk Start menu shortcut did not point at the installed runtime.'
}
$iconLocation = $shortcut.IconLocation
$separator = $iconLocation.LastIndexOf(',')
if ($separator -lt 0) { throw 'The shortcut did not specify an icon.' }
$icon = $iconLocation.Substring(0, $separator)
$iconIndex = $iconLocation.Substring($separator + 1)
$expectedIcon = (Join-Path $payload 'desk-to-desk.ico').Replace('/', '\')
if ($icon.Trim().Trim('"') -ne $expectedIcon -or "$iconIndex".Trim() -ne '0') {
    throw 'The Desk to Desk Start menu shortcut did not use the app icon.'
}
if (-not (Test-Path 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\{C9090600-4124-4DF5-A2B1-944EAFC66C41}_is1')) {
    throw 'Windows did not register the Desk to Desk uninstaller for this user.'
}
Push-Location $payload
try {
    & ./python/python.exe -B -c "import drive_link, updates; assert drive_link.VERSION == '$Version'"
    if ($LASTEXITCODE -ne 0) { throw 'The installed application did not load.' }
    & ./python/python.exe -B -c 'import windows_startup as s; s.configure(True); assert s.enabled(); s.configure(False); assert not s.enabled(); s.configure(True)'
    if ($LASTEXITCODE -ne 0 -or (Get-StartupCommand) -ne $startupCommand) {
        throw 'The startup option did not toggle the installed background launch.'
    }
    $syncPID = & ./python/python.exe -B -c 'from engine import Engine; engine = Engine(); engine.start(isolated=True); print(engine.process.pid)'
    if ($LASTEXITCODE -ne 0 -or -not $syncPID) { throw 'The installed sync engine did not start.' }
} finally {
    Pop-Location
}

Set-ItemProperty -Path $startupKey -Name $startupName -Value ($startupCommand.Replace($payload, (Join-Path $program 'versions\0.0.1')))
Run-Setup $installer
if ((Get-StartupCommand) -ne $startupCommand) {
    throw 'Setup did not preserve and refresh the enabled startup entry.'
}
if (Get-Process -Id ([int]$syncPID) -ErrorAction SilentlyContinue) {
    Wait-Process -Id ([int]$syncPID) -Timeout 15 -ErrorAction Stop
}
if (-not (Test-Path (Join-Path $settings 'engine/config.xml'))) {
    throw 'Repair removed the existing sync configuration.'
}
$uninstaller = (Get-ChildItem -LiteralPath $program -Filter 'unins*.exe' | Select-Object -First 1).FullName
if (-not $uninstaller) { throw 'Desk to Desk uninstaller is missing.' }
Run-Setup $uninstaller
if (Test-Path (Join-Path $payload 'drive_link.py')) { throw 'Uninstall left the active launcher installed.' }
if (Test-Path $menu) { throw 'Uninstall left the Desk to Desk shortcut installed.' }
if (Get-StartupCommand) {
    throw 'Uninstall left the Desk to Desk startup entry installed.'
}
foreach ($file in @((Join-Path $settings 'installer-test.txt'), (Join-Path $legacy 'legacy-install.txt'))) {
    if (-not (Test-Path $file)) { throw "Uninstall removed data outside the installed payload: $file" }
}
Write-Host 'Install, startup registration, repair, uninstall, and preservation of existing VIAN data passed.'
