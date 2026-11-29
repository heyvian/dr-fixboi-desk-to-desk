from pathlib import Path
import unittest
from unittest.mock import MagicMock, Mock, patch

import windows_setup as setup

SIGNIN = "https://login.tailscale.com/a/test-signin"
CONNECTED = {"BackendState": "Running", "TailscaleIPs": ["100.64.0.2"]}
APPROVAL = {"BackendState": "NeedsMachineAuth"}


class TailscaleSetupTests(unittest.TestCase):
    def test_starts_windows_tray_before_checking_login(self):
        steps = []
        def open_tray(**kwargs):
            self.assertTrue(kwargs["only_if_closed"])
            steps.append("open tray")
        def service_status():
            steps.append("read status")
            return CONNECTED
        with patch.object(setup, "installed_executable", return_value=Path("tailscale.exe")), \
             patch.object(setup, "open_tailscale", side_effect=open_tray), \
             patch.object(setup, "read_tailnet", side_effect=service_status):
            self.assertEqual(setup.connect_tailscale(Mock()), CONNECTED)
        self.assertEqual(steps, ["open tray", "read status"])

    def test_launches_tray_only_when_needed(self):
        tray = Path("Tailscale") / "tailscale-ipn.exe"
        with patch.object(setup, "installed_executable", return_value=tray), \
             patch.object(setup, "tailscale_tray_running", side_effect=[True, False]), \
             patch.object(setup.subprocess, "Popen") as launch:
            setup.open_tailscale(only_if_closed=True)
            launch.assert_not_called()
            setup.open_tailscale(only_if_closed=True)
            launch.assert_called_once_with([str(tray)], cwd=tray.parent)

    def test_waits_for_device_connection_even_if_cli_exits(self):
        initial = {"BackendState": "NeedsLogin", "AuthURL": SIGNIN}
        command = MagicMock()
        command.stdout = iter([])
        command.poll.return_value = 1
        update = Mock()
        with patch.object(setup.webbrowser, "open", return_value=True) as browser, \
             patch.object(setup.time, "sleep"), \
             patch.object(setup, "read_tailnet", side_effect=[initial, {"BackendState": "Starting"}, CONNECTED]):
            status = setup.wait_for_tailscale(command, initial, update)
        self.assertEqual(status, CONNECTED)
        browser.assert_called_once_with(SIGNIN)
        self.assertIn("waiting for Tailscale", update.call_args_list[0].args[0])
        self.assertIn("finish starting", update.call_args_list[1].args[0])

    def test_recognizes_device_approval_after_browser_login(self):
        command = MagicMock()
        command.stdout = iter([])
        update = Mock()
        with patch.object(setup.time, "sleep"), \
             patch.object(setup, "read_tailnet", return_value=APPROVAL):
            status = setup.wait_for_tailscale(command, {"BackendState": "NeedsLogin"}, update)
        self.assertEqual(status, APPROVAL)
        self.assertIn("waiting for device approval", setup.tailnet_message(status))

    def test_ignores_untrusted_browser_target(self):
        command = MagicMock()
        fake_url = "https://login.tailscale.com.example.com/a/test-signin"
        command.stdout = iter([fake_url])
        with patch.object(setup.webbrowser, "open") as browser, \
             patch.object(setup.time, "sleep"), \
             patch.object(setup, "read_tailnet", return_value=CONNECTED):
            setup.wait_for_tailscale(command, {"BackendState": "NeedsLogin", "AuthURL": fake_url}, Mock())
        browser.assert_not_called()


if __name__ == "__main__":
    unittest.main()
