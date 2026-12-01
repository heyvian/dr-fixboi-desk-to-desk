import ctypes
from ctypes import wintypes
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import tkinter as tk
import unittest
from unittest.mock import patch


@unittest.skipUnless(os.name == "nt", "Windows tray")
class TrayTests(unittest.TestCase):
    def test_hidden_start_minimize_reopen_and_exit(self):
        from desktop_ui import SHELL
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
            self.assertEqual(root.title(), drive_link.PRODUCT)
            self.assertEqual(app.active_page, "setup")
            app.navigation["drives"][1].invoke()
            root.update()
            self.assertTrue(app.pages["drives"].winfo_ismapped())
            self.assertFalse(app.pages["setup"].winfo_ismapped())
            self.assertEqual(app.page_title.get(), "Files")
            self.assertTrue(app.copy_once_button.instate(["disabled"]))

            projects = Path(directory) / "Projects"
            chosen = projects / "Working folder"
            chosen.mkdir(parents=True)
            app.navigate(projects)
            app.browser.selection_set("0")
            (projects / "Another folder").mkdir()
            app.refresh_files_button.invoke()
            self.assertEqual(app.paths[app.selected(app.browser)], chosen)
            self.assertEqual(list(app.paths.values()), [projects / "Another folder", chosen])

            chosen.rmdir()
            app.browser.focus_set()
            root.update()
            app.browser.event_generate("<F5>")
            root.update()
            self.assertEqual(list(app.paths.values()), [projects / "Another folder"])
            self.assertIsNone(app.selected(app.browser))

            picked = projects / "Another folder"
            with patch.object(drive_link.filedialog, "askdirectory", return_value=str(picked)) as picker, \
                 patch.object(app, "offer_transfer") as send:
                app.sync_folder_button.invoke()
                self.assertEqual(picker.call_args.kwargs["initialdir"], str(projects))
                send.assert_called_once_with(picked, copy=False)

            app.navigation["sync"][1].invoke()
            root.update()
            self.assertEqual(app.page_title.get(), "Transfers")
            self.assertIn("No transfers yet", app.transfer_tip.get())
            self.assertTrue(app.transfer_open.instate(["disabled"]))
            key = "fixboi-" + "a" * 24
            original = Path(directory) / "Working files" / "example.txt"
            app.job_root.mkdir()
            (app.job_root / (key + ".json")).write_text(json.dumps({"original": str(original)}), encoding="utf-8")
            app.shares[key] = {"path": str(Path(directory) / "single-files" / key), "type": "sendreceive",
                               "label": "Desk to Desk Sync "}
            app.fill(app.sync_table, {key: (original.name, "Two-way sync", "Up to date")})
            app.sync_table.selection_set(key)
            root.update()
            self.assertEqual(app.transfer_path.get(), str(original.parent))
            with patch.object(drive_link, "find_original", return_value=original), patch.object(os, "startfile") as start:
                app.transfer_open.invoke()
                start.assert_called_once_with(original.parent)

            invitation = "fixboi-" + "b" * 24
            offer = ("peer", "VIAN Copy ", ["Other PC", "Drive", "example.txt"], True)
            app.offers[invitation] = offer
            app.fill(app.sync_table, {invitation: ("example.txt", "Copy once", "Invitation to accept")})
            app.sync_table.selection_set(invitation)
            root.update()
            self.assertIn("From Other PC", app.transfer_tip.get())
            self.assertEqual(app.transfer_open.cget("text"), "Accept invitation…")
            with patch.object(app, "accept") as accept:
                app.transfer_open.invoke()
                accept.assert_called_once_with(invitation, *offer)

            ancestor = ctypes.WinDLL("user32").GetAncestor
            ancestor.argtypes = [wintypes.HWND, wintypes.UINT]
            ancestor.restype = wintypes.HWND
            caption = ctypes.WinDLL("dwmapi").DwmGetWindowAttribute
            caption.argtypes = [wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]
            caption.restype = ctypes.c_long
            colour = wintypes.DWORD()
            # Windows 10 falls back to the native dark caption.
            if caption(ancestor(root.winfo_id(), 2), 35, ctypes.byref(colour), ctypes.sizeof(colour)) == 0:
                self.assertEqual(colour.value, int.from_bytes(bytes.fromhex(SHELL[1:]), "little"))

            root.state("zoomed")
            root.update()
            self.assertEqual(root.state(), "zoomed")
            root.state("normal")
            root.update()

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
