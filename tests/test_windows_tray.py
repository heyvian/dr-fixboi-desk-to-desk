import os
from pathlib import Path
from tempfile import TemporaryDirectory
import tkinter as tk
import unittest
from unittest.mock import patch


@unittest.skipUnless(os.name == "nt", "Windows tray")
class TrayTests(unittest.TestCase):
    def test_hidden_start_minimize_reopen_and_exit(self):
        import drive_link
        import windows_tray as native

        with (
            TemporaryDirectory() as directory,
            patch.object(drive_link, "USER_ROOT", Path(directory)),
            patch.object(drive_link.Vian, "start"),
            patch.object(drive_link.Vian, "monitor"),
            patch.object(drive_link.Vian, "check_for_updates"),
            patch.object(drive_link.windows_setup, "installed_executable", return_value=None),
            patch.object(native, "notify", return_value=True) as notify,
        ):
            # Keep the Tk window and Win32 message dispatch real, even on runners without Explorer.
            root = tk.Tk()
            root.withdraw()
            app = drive_link.Vian(root, start_hidden=True)
            self.addCleanup(app.tray.close)
            self.addCleanup(lambda: app.exit() if not app.stopping.is_set() else None)

            def dispatch_tray_event():
                root.after(250, root.quit)
                root.mainloop()

            self.assertTrue(app.tray.icon)
            root.update()
            self.assertEqual(root.state(), "withdrawn")
            self.assertTrue(native.activate_existing())
            dispatch_tray_event()
            self.assertEqual(root.state(), "normal")

            root.iconify()
            root.update()
            self.assertEqual(root.state(), "iconic")
            app.show_window()
            root.update()
            app.minimize_to_tray.set(True)
            app.save_window_preferences()
            self.assertTrue(app.window_preferences.is_file())
            root.iconify()
            root.update()
            self.assertEqual(root.state(), "withdrawn")
            self.assertTrue(native.post_message(app.tray.handle, native.TRAY_EVENT, 0, 0x0203))
            dispatch_tray_event()
            self.assertEqual(root.state(), "normal")
            app.close_window()
            self.assertEqual(root.state(), "withdrawn")

            self.assertTrue(native.post_message(app.tray.handle, native.TASKBAR_CREATED, 0, 0))
            dispatch_tray_event()
            self.assertEqual([call.args[0] for call in notify.call_args_list], [0, 4, 0, 4])
            with patch.object(native, "track_menu", return_value=2):
                app.tray.menu()
            self.assertTrue(app.stopping.is_set())
            self.assertEqual(notify.call_args.args[0], 2)
            self.assertFalse(native.activate_existing())
