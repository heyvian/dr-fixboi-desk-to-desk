import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import windows_setup


class SetupReportTests(unittest.TestCase):
    def test_report_exists_before_elevation_and_returns_windows_text(self):
        def report(script, arguments):
            self.assertEqual(script, "LiveShare.ps1")
            self.assertEqual(arguments[:-1], ["test-folder"])
            path = arguments[-1]
            self.assertEqual(path.read_bytes(), b"")
            with path.open("r+", encoding="utf-8-sig") as output:
                output.write("The selected account couldn’t be found.\r\n")
            return 1

        with patch.object(windows_setup, "elevated_script", side_effect=report) as launch:
            result = windows_setup.elevated_script_result("LiveShare.ps1", ["test-folder"])
        self.assertEqual(result, (1, "The selected account couldn’t be found."))
        self.assertFalse(launch.call_args.args[1][-1].exists())


SHARE_FIXTURE = r"""
param($Script, $Folder, $Result, $Mode)
$name = 'Test-live-folder'
$account = [Security.Principal.WindowsIdentity]::GetCurrent().Name
function Get-NetIPAddress {
    [pscustomobject]@{ InterfaceAlias = 'Tailscale'; IPAddress = '100.64.0.1' }
}
function Get-SmbServerConfiguration { [pscustomobject]@{ RejectUnencryptedAccess = $true } }
function Get-SmbShare {
    if ($Mode -ne 'new') {
        [pscustomobject]@{
            Name = $name; Path = (Get-Item -LiteralPath $Folder).FullName; EncryptData = $true; CachingMode = 'None'
        }
    }
}
function Get-SmbShareAccess {
    [pscustomobject]@{ AccountName = $account; AccessControlType = 'Allow'; AccessRight = 'Change' }
}
function Get-NetFirewallRule {
    if ($Mode -ne 'new') {
        [pscustomobject]@{
            DisplayName = "Desk to Desk $name"; Enabled = 'True'; Direction = 'Inbound'; Action = 'Allow'; Profile = 'Any'
        }
    }
}
function Get-NetFirewallAddressFilter {
    $remote = if ($Mode -eq 'different-peer') { '100.64.0.3' } else { '100.64.0.2/32' }
    [pscustomobject]@{ LocalAddress = @('100.64.0.1'); RemoteAddress = @($remote) }
}
function Get-NetFirewallPortFilter { [pscustomobject]@{ LocalPort = @('445'); Protocol = 'TCP' } }
function Get-NetFirewallInterfaceFilter { [pscustomobject]@{ InterfaceAlias = @('Tailscale') } }
function New-NetFirewallRule {
    param($Name, $DisplayName, $Direction, $Action, $Protocol, $LocalPort,
          $LocalAddress, $RemoteAddress, $InterfaceAlias, $Profile)
    if ($Mode -ne 'new' -or $LocalPort -ne 445 -or $InterfaceAlias -ne 'Tailscale' -or
        $LocalAddress -ne '100.64.0.1' -or $RemoteAddress -ne '100.64.0.2') {
        throw 'Unexpected firewall change.'
    }
}
function New-SmbShare {
    param($Name, $Path, $ChangeAccess, $EncryptData, $CachingMode)
    if ($Mode -ne 'new' -or -not $EncryptData -or $ChangeAccess -ne $account -or $CachingMode -ne 'None') {
        throw 'Unexpected share change.'
    }
}
if ($Mode -eq 'matching') { Set-PSDebug -Trace 2 }
& $Script $Folder $name $account '100.64.0.2' $Result
exit $LASTEXITCODE
"""


@unittest.skipUnless(os.name == "nt", "Windows PowerShell and account SIDs")
class LiveShareTests(unittest.TestCase):
    def test_reports_new_and_matching_shares_and_rejects_a_different_peer(self):
        script = Path(__file__).resolve().parents[1] / "LiveShare.ps1"
        powershell = windows_setup.system_binary("WindowsPowerShell", "v1.0", "powershell.exe")
        with TemporaryDirectory() as directory:
            folder = Path(directory).resolve() / "Folder to share"
            folder.mkdir()
            result = Path(directory) / "result.txt"
            for mode in ("new", "matching", "different-peer"):
                with self.subTest(mode=mode):
                    result.write_text("old result", encoding="utf-8")
                    process = subprocess.run(
                        [str(powershell), *windows_setup.powershell_arguments(
                            SHARE_FIXTURE, [script, folder, result, mode],
                        )],
                        capture_output=True, timeout=20,
                    )
                    message = result.read_text(encoding="utf-8-sig").strip()
                    if mode == "different-peer":
                        self.assertEqual(process.returncode, 1, process.stderr)
                        self.assertIn("already exists with different settings", message)
                    else:
                        self.assertEqual(process.returncode, 0, (process.stdout.decode("ascii", "replace"),
                                                                 process.stderr, message))
                        self.assertEqual(message, r"\\100.64.0.1\Test-live-folder")
