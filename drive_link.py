"""Dr. FixBoi’s Desk to Desk desktop application."""

import ctypes
import json
import ntpath
import os
from pathlib import Path
import queue
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk
import uuid

from desktop_ui import (ActionRow, INK, PAPER, SHELL_MUTED, GOLD, ScrollPage, card, icon_image,
                        set_titlebar, theme)
from engine import Engine, PRODUCT, SHARE_ID, USER_ROOT, VERSION
from file_copy import copy_into, next_copy_path, snapshot
from mirror import Mirror, drive_identity, find_original, save_job, seed
from paths import automatic_label, copy_label, decode_label, encode_label, mirror_path, private_unc, volume_name
from recovery_ui import RecoveryPane
import remote_desktop
import sync_pairing
import updates
import windows_setup


STARTUP = "--startup"


def drive_roots():
    mask = ctypes.windll.kernel32.GetLogicalDrives()
    return [Path(f"{chr(65 + index)}:\\") for index in range(26) if mask & (1 << index)]


def app_icon():
    icon = Path(__file__).with_name("desk-to-desk.ico")
    return icon if icon.is_file() else icon.parent / "assets" / icon.name


class Vian:
    def __init__(self, window, *, start_hidden=False):
        self.window = window
        self.tray = None
        self.engine = Engine()
        self.pairing = sync_pairing.Pairing(self.engine, USER_ROOT / "sync-pairing.json", socket.gethostname())
        self.receive_lock = threading.Lock()
        self.job_root = USER_ROOT / "file-jobs"
        home = Path.home()
        self.default_library = next((home / name for name in ("Drive Link", "VIAN") if (home / name).is_dir()),
                                    home / "Desk to Desk")
        self.library = self.pairing.library or self.default_library
        self.library_display = tk.StringVar(value=str(self.library))
        self.tailnet_choices = {}
        self.copy_state = {}
        self.mirror_lock = threading.Lock()
        self.file_operation = False
        self.update_status = tk.StringVar()
        self.available_update = None
        self.pending_installer = None
        self.update_directory = USER_ROOT / "updates"
        self.folder = None
        self.paths = {}
        self.peers = {}
        self.pair_busy = False
        self.pair_status = tk.StringVar()
        self.receiving = False
        self.receive_errors = {}
        self.shares = {}
        self.offers = {}
        self.file_status = {}
        self.conflict_queue = queue.Queue(maxsize=1)
        self.conflicts = []
        self.announced_conflicts = set()
        self.mirror = Mirror()
        self.device_id = None
        self.stopping = threading.Event()
        self.current_path = tk.StringVar(value="This PC")
        self.status = tk.StringVar(value="Starting the sync engine…")
        self.path_status = tk.StringVar(value="")
        self.conflict_status = tk.StringVar(value="")
        self.desktop_profile_path = USER_ROOT / "remote-desktop.json"
        try:
            profile = json.loads(self.desktop_profile_path.read_text(encoding="utf-8"))
            self.desktop_profile = profile if isinstance(profile, dict) else {}
        except (OSError, ValueError):
            self.desktop_profile = {}
        self.desktop_address = tk.StringVar(value=self.desktop_profile.get("address", ""))
        self.desktop_status = tk.StringVar()
        self.setup_status = tk.StringVar(value="Install and connect once on each PC.")
        self.setup_peer = tk.StringVar()
        self.host_status = tk.StringVar()
        self.local_address = tk.StringVar(value="Tailscale address will appear here.")
        self.window_preferences = USER_ROOT / "window.json"
        try:
            preferences = json.loads(self.window_preferences.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            preferences = {}
        if not isinstance(preferences, dict):
            preferences = {}
        self.minimize_to_tray = tk.BooleanVar(value=preferences.get("minimize_to_tray") is True)
        self.close_to_tray = tk.BooleanVar(value=preferences.get("close_to_tray") is not False)
        self.build()
        from windows_tray import Tray

        try:
            self.tray = Tray(window, app_icon(), self.show_window, self.exit, self.restore_without_tray)
        except OSError:
            self.tray_status.set("Windows could not create the tray icon. Use the taskbar to reopen Desk to Desk.")
        self.window.protocol("WM_DELETE_WINDOW", self.close_window)
        self.window.bind("<Unmap>", self.on_unmap)
        self.window.bind("<Map>", self.on_map)
        if start_hidden:
            self.hide_window()
        else:
            self.window.deiconify()
        self.navigate()
        self.worker = threading.Thread(target=self.monitor, daemon=True)
        self.worker.start()
        self.window.after(100, self.start)
        if windows_setup.installed_executable("Tailscale", "tailscale.exe"):
            self.window.after(200, self.refresh_tailnet)
        self.window.after(1200, self.check_for_updates)

    def build(self):
        self.window.title(PRODUCT)
        icon = app_icon()
        if icon.is_file():
            self.window.iconbitmap(default=str(icon))
        width = min(1160, max(840, self.window.winfo_screenwidth() - 60))
        height = min(760, max(560, self.window.winfo_screenheight() - 85))
        self.window.geometry(f"{width}x{height}")
        self.window.minsize(840, 560)
        theme(self.window)

        rail = ttk.Frame(self.window, style="Rail.TFrame", width=206)
        rail.pack(side="left", fill="y")
        rail.pack_propagate(False)
        device = ttk.Frame(rail, style="Rail.TFrame", padding=(18, 16, 10, 14))
        device.pack(fill="x")
        logo_path = Path(__file__).with_name("desk-to-desk.png")
        if not logo_path.is_file():
            logo_path = logo_path.parent / "docs" / logo_path.name
        if logo_path.is_file():
            original = tk.PhotoImage(master=self.window, file=logo_path)
            self.rail_logo = original.subsample(max(1, original.width() // 30))
            ttk.Label(device, style="Rail.TLabel", image=self.rail_logo).pack(side="left", padx=(0, 9))
        device_name = ttk.Frame(device, style="Rail.TFrame")
        device_name.pack(side="left", fill="x")
        ttk.Label(device_name, style="Quiet.Rail.TLabel", text="This PC").pack(anchor="w")
        self.local_name = tk.StringVar(value=self.pairing.name)
        ttk.Label(device_name, style="Device.Rail.TLabel", textvariable=self.local_name,
                  wraplength=131).pack(anchor="w")

        controls = ttk.Menubutton(rail, text="App menu", style="Rail.TMenubutton", cursor="hand2")
        controls.pack(side="bottom", anchor="w", padx=14, pady=12)
        menu = tk.Menu(controls, tearoff=False, background=PAPER, foreground=INK)
        menu.add_command(label="Hide to tray", command=self.hide_window)
        menu.add_command(label="Exit Desk to Desk", command=self.exit)
        controls.configure(menu=menu)

        main = ttk.Frame(self.window)
        main.pack(side="left", fill="both", expand=True)
        footer = ttk.Frame(main, style="Footer.TFrame", padding=(20, 6))
        footer.pack(side="bottom", fill="x")
        ttk.Label(footer, text=f"v{VERSION}", style="Footer.TLabel").pack(side="right")
        status = ttk.Label(footer, textvariable=self.status, style="Footer.TLabel", justify="left")
        status.pack(side="left", fill="x", expand=True)
        footer.bind("<Configure>", lambda event: status.configure(wraplength=max(160, event.width - 96)))

        header = ttk.Frame(main, padding=(23, 15, 20, 12))
        header.pack(fill="x")
        self.page_title = tk.StringVar()
        ttk.Label(header, textvariable=self.page_title, style="Title.TLabel").pack(anchor="w")

        self.workspace = ttk.Frame(main, padding=(22, 0, 20, 10))
        self.workspace.pack(fill="both", expand=True)
        self.workspace.columnconfigure(0, weight=1)
        self.workspace.rowconfigure(0, weight=1)
        self.pages = {}
        self.navigation = {}
        self.active_page = None
        for name, label, build, scroll in (
            ("desktop", "Remote Desktop", self.build_desktop, True),
            ("drives", "Browse drives", self.build_browser, False),
            ("sync", "Computers & sync", self.build_sync, False),
            ("live", "Live access", self.build_live, True),
            ("setup", "Setup", self.build_setup, True),
            ("startup", "Startup & tray", self.build_startup, True),
            ("recovery", "Recovery", self.build_recovery, True),
        ):
            if name == "setup":
                ttk.Separator(rail, style="Rail.TSeparator").pack(fill="x", padx=18, pady=9)
            page = ScrollPage(self.workspace) if scroll else ttk.Frame(self.workspace)
            self.pages[name] = page
            icons = (icon_image(self.window, name, SHELL_MUTED), icon_image(self.window, name, GOLD))
            button = ttk.Button(rail, text=label, image=icons[0], compound="left", style="Rail.TButton",
                                cursor="hand2", command=lambda key=name: self.select_page(key))
            button.pack(fill="x", padx=12, pady=2)
            self.navigation[name] = (label, button, icons)
            build(page.content if scroll else page)
        self.select_page("setup")
        self.window.bind("<MouseWheel>", self.scroll_page, add="+")

    def select_page(self, name):
        previous = self.active_page
        if previous == name:
            return
        if previous is not None:
            self.pages[previous].grid_remove()
            _, button, icons = self.navigation[previous]
            button.configure(style="Rail.TButton", image=icons[0])
        self.active_page = name
        self.pages[name].grid(row=0, column=0, sticky="nsew")
        label, button, icons = self.navigation[name]
        button.configure(style="Selected.Rail.TButton", image=icons[1])
        self.page_title.set(label)

    def scroll_page(self, event):
        page = self.pages[self.active_page]
        if isinstance(page, ScrollPage):
            page.wheel(event)

    def build_browser(self, parent):
        navigation = ttk.Frame(parent)
        navigation.pack(fill="x", pady=(0, 10))
        ttk.Button(navigation, text="This PC", command=self.navigate).pack(side="left")
        ttk.Button(navigation, text="Up", command=self.up).pack(side="left", padx=7)
        address = ttk.Entry(navigation, textvariable=self.current_path)
        address.pack(side="left", fill="x", expand=True)
        address.bind("<Return>", lambda _: self.go_to())
        ttk.Button(navigation, text="Go", command=self.go_to).pack(side="left", padx=(7, 0))
        browse_actions = ActionRow(parent)
        browse_actions.pack(side="bottom", fill="x", pady=(10, 0))
        browse_actions.button("Sync selected file or folder…", self.offer_selection, primary=True)
        browse_actions.button("Copy once to PC…", lambda: self.offer_selection(copy=True))
        browse_actions.button("Make folder accessible…", self.make_accessible)
        browse_actions.button("Copy to this PC…", self.copy_local_selection)
        ttk.Label(parent, style="Quiet.TLabel", textvariable=self.path_status).pack(side="bottom", anchor="w", pady=(5, 0))
        self.browser = self.table(parent, ("Name", "Type"), (550, 140), icons=True)
        self.browser_icons = {kind: icon_image(self.window, name, "#71537c")
                              for kind, name in (("Drive", "drive"), ("Folder", "drives"), ("File", "file"))}
        self.browser.bind("<Double-1>", lambda _: self.open_selection())
        self.browser.bind("<Return>", lambda _: self.open_selection())

    def build_sync(self, parent):
        peers_bar = ActionRow(parent)
        peers_bar.pack(fill="x")
        self.pair_button = peers_bar.button("Pair a computer…", self.pair, primary=True)
        peers_bar.button("Pair with ID…", self.pair_with_id)
        peers_bar.button("Copy my device ID", self.copy_id)
        peers_bar.button("Remove selected computer…", self.remove_peer)
        ttk.Label(parent, textvariable=self.pair_status, style="Quiet.TLabel", wraplength=590).pack(anchor="w")
        library_bar = ActionRow(parent)
        library_bar.pack(fill="x", pady=(3, 0))
        library_bar.add(ttk.Label(library_bar, text="Default sync location", style="Section.TLabel"))
        library_bar.button("Change…", self.choose_sync_library)
        library_bar.button("Use default", lambda: self.run(lambda: self.set_sync_library(None)))
        ttk.Label(parent, textvariable=self.library_display, style="Quiet.TLabel",
                  wraplength=585, padding=(0, 0, 0, 8)).pack(anchor="w")

        sync_actions = ActionRow(parent)
        sync_actions.pack(side="bottom", fill="x", pady=(8, 0))
        sync_actions.button("Accept invitation / Open local folder", self.sync_action)
        sync_actions.button("Review conflict", self.review_conflict)
        sync_actions.button("Stop sync / Finish copy…", self.stop_transfer)
        ttk.Label(parent, textvariable=self.conflict_status, style="Quiet.TLabel").pack(side="bottom", anchor="w")
        self.peer_table = self.table(parent, ("Paired computer", "Connection"), (400, 200), height=3, expand=False)
        ttk.Label(parent, text="Sync folders and invitations", style="Section.TLabel",
                  padding=(0, 12, 0, 6)).pack(anchor="w")
        self.sync_table = self.table(parent, ("Selection", "Status"), (510, 360), height=4)
        self.sync_table.bind("<Double-1>", lambda _: self.sync_action())
        self.sync_table.bind("<Return>", lambda _: self.sync_action())

    def build_live(self, parent):
        panel = card(parent, "Open a live Windows share")
        ttk.Label(panel, style="Quiet.Card.TLabel", text=(
            "On the source PC, choose Make folder accessible. Enter the share address here."
        ), wraplength=530, justify="left").pack(anchor="w", pady=(0, 10))
        self.live_path = tk.StringVar()
        ttk.Label(panel, style="Card.TLabel", text=r"Share path   \\100.64.0.1\Project").pack(anchor="w", pady=(0, 5))
        ttk.Entry(panel, textvariable=self.live_path, width=48).pack(fill="x")
        actions = ActionRow(panel, card=True)
        actions.pack(fill="x", pady=(10, 0))
        actions.button("Browse in Desk to Desk", lambda: self.open_live(browse=True), primary=True)
        actions.button("Open in File Explorer", self.open_live)
        actions.button("Map a drive letter", self.map_live)
        self.live_status = tk.StringVar(value="Use the mapped drive in Rhino’s File → Open dialog.")
        ttk.Label(panel, textvariable=self.live_status, style="Quiet.Card.TLabel", wraplength=530).pack(anchor="w")

    def build_recovery(self, parent):
        self.recovery_pane = RecoveryPane(parent, self, USER_ROOT / "recovery.json")

    def build_startup(self, parent):
        from windows_startup import enabled

        self.tray_status = tk.StringVar()
        self.start_with_windows = tk.BooleanVar()
        panel = card(parent, "Launch")
        ttk.Checkbutton(panel, text="Start in the tray when I sign in to Windows", style="Card.TCheckbutton",
                        variable=self.start_with_windows, command=self.set_startup).pack(anchor="w")
        panel = card(parent, "Window behavior")
        for label, variable in (
            ("Hide to tray when I minimize the window", self.minimize_to_tray),
            ("Keep running in the tray when I close the window", self.close_to_tray),
        ):
            ttk.Checkbutton(panel, text=label, style="Card.TCheckbutton", variable=variable,
                            command=self.save_window_preferences).pack(anchor="w")
        ttk.Label(panel, style="Quiet.Card.TLabel", wraplength=530, justify="left", text=(
            "Sync continues in the tray. Reopen from the system tray or Start menu."
        )).pack(anchor="w", pady=(7, 0))
        ttk.Label(parent, textvariable=self.tray_status, style="Quiet.TLabel", wraplength=530).pack(anchor="w")
        try:
            self.start_with_windows.set(enabled())
        except OSError as error:
            self.tray_status.set(f"Couldn’t read the Windows startup setting · {error}")

    def set_startup(self):
        from windows_startup import configure

        enabled = self.start_with_windows.get()
        try:
            configure(enabled)
        except OSError as error:
            self.start_with_windows.set(not enabled)
            self.tray_status.set(f"Couldn’t change Windows startup · {error}")
            return
        self.tray_status.set("Desk to Desk will start after you sign in." if enabled else "Windows startup is off.")

    def save_window_preferences(self):
        preferences = {"minimize_to_tray": self.minimize_to_tray.get(), "close_to_tray": self.close_to_tray.get()}
        try:
            self.window_preferences.parent.mkdir(parents=True, exist_ok=True)
            temporary = self.window_preferences.with_suffix(".new")
            temporary.write_text(json.dumps(preferences), encoding="utf-8")
            temporary.replace(self.window_preferences)
        except OSError as error:
            self.tray_status.set(f"Couldn’t save tray preferences · {error}")
        else:
            self.tray_status.set("")

    def hide_window(self):
        if self.tray and self.tray.show():
            self.window.withdraw()
        else:
            self.window.iconify()

    def close_window(self):
        if self.close_to_tray.get():
            self.hide_window()
        else:
            self.exit()

    def restore_without_tray(self):
        if self.window.state() == "withdrawn":
            self.window.iconify()

    def show_window(self):
        self.window.deiconify()
        self.window.lift()
        self.window.focus_force()

    def on_unmap(self, event):
        if (event.widget is self.window and self.window.state() == "iconic" and self.minimize_to_tray.get()
                and self.tray and self.tray.show()):
            self.window.withdraw()

    def on_map(self, event):
        if event.widget is self.window:
            self.window.after_idle(set_titlebar, self.window)
            if self.available_update is not None:
                self.window.after_idle(self.prompt_for_update)

    def build_setup(self, parent):
        panel = card(parent, "Tailscale connection")
        ttk.Label(panel, style="Quiet.Card.TLabel",
                  text="Install and connect Tailscale and RustDesk on this PC.").pack(anchor="w", pady=(0, 9))
        actions = ActionRow(panel, card=True)
        actions.pack(fill="x")
        self.install_button = actions.button("Install and connect", self.install_tools, primary=True)
        self.signin_button = actions.button("Sign in to Tailscale", self.sign_in_tailscale)
        actions.button("Open Tailscale", self.open_tailscale)
        self.refresh_button = actions.button("Refresh devices", self.refresh_tailnet)
        ttk.Label(panel, textvariable=self.setup_status, style="Card.TLabel", wraplength=530).pack(anchor="w")
        local = ActionRow(panel, card=True)
        local.pack(fill="x", pady=(5, 0))
        local.add(ttk.Label(local, textvariable=self.local_address, style="Quiet.Card.TLabel"))
        local.button("Copy my address", self.copy_local_address)

        panel = card(parent, "Remote desktop host")
        ttk.Label(panel, style="Quiet.Card.TLabel", wraplength=530, justify="left", text=(
            "Set a permanent password in RustDesk under Settings → Security. "
            "Then select the laptop you’ll connect from."
        )).pack(anchor="w", pady=(0, 7))
        password = ActionRow(panel, card=True)
        password.pack(fill="x")
        password.button("Open RustDesk to set password", lambda: self.run(windows_setup.start_rustdesk))
        peer = ActionRow(panel, card=True)
        peer.pack(fill="x")
        self.host_peer_menu = peer.add(ttk.Combobox(peer, textvariable=self.setup_peer, state="readonly", width=36))
        self.host_button = peer.button("Configure this PC as host", self.configure_host)
        ttk.Label(panel, textvariable=self.host_status, style="Card.TLabel", wraplength=530).pack(anchor="w")

        panel = card(parent, "Desk to Desk")
        options = ActionRow(panel, card=True)
        options.pack(fill="x")
        self.update_button = options.button("Check for updates", lambda: self.check_for_updates(manual=True))
        options.button("Display name…", self.rename_sync)
        options.button("Enable Tailscale sync", self.enable_sync)
        ttk.Label(panel, textvariable=self.update_status, style="Card.TLabel", wraplength=530).pack(anchor="w")

    def check_for_updates(self, *, manual=False):
        if self.update_button.instate(["disabled"]):
            return
        self.update_button.state(["disabled"])
        if manual:
            self.update_status.set("Checking GitHub Releases…")

        def check(_):
            updates.remove_finished_downloads(self.update_directory, VERSION)
            return updates.check(VERSION)

        def finish(update, error):
            self.update_button.state(["!disabled"])
            if error:
                if manual:
                    self.update_status.set(f"Couldn’t check for updates · {error}")
                return
            if update is None:
                if manual:
                    self.update_status.set("You’re running the newest available installer version.")
                return
            self.update_status.set(f"Desk to Desk {update.version} is available.")
            self.available_update = update
            self.prompt_for_update()

        self.background(check, finish)

    def prompt_for_update(self):
        if self.available_update is None or not self.window.winfo_viewable():
            return
        update, self.available_update = self.available_update, None
        if messagebox.askyesno(
                "Update Desk to Desk",
                f"Desk to Desk {update.version} is available on GitHub. Download it and open Windows Setup?\n\n"
                "Desk to Desk will close to let Setup run. Your paired PCs, sync jobs, and files will stay in place.",
                parent=self.window):
            self.download_update(update)

    def download_update(self, update):
        self.update_button.state(["disabled"])
        self.update_status.set(f"Downloading Desk to Desk {update.version}…")

        def downloaded(installer, error):
            self.update_button.state(["!disabled"])
            if error:
                self.update_status.set(f"Couldn’t download the update · {error}")
                return
            if (self.file_operation or self.recovery_pane.busy or self.pair_busy or self.receiving
                    or self.install_button.instate(["disabled"])):
                self.update_status.set("Update downloaded. Finish the active setup or file operation, then check again.")
                return
            self.pending_installer = installer
            self.exit()

        self.background(lambda _: updates.download(update, self.update_directory), downloaded)

    def background(self, action, finished, status=None):
        messages = queue.SimpleQueue()

        def worker():
            update = lambda text: messages.put(("progress", text))
            try:
                messages.put(("done", action(update)))
            except Exception as error:
                messages.put(("error", str(error) or type(error).__name__))

        def poll():
            while not messages.empty():
                event, value = messages.get()
                if event == "progress":
                    if status is not None:
                        status.set(value)
                else:
                    finished(value if event == "done" else None, value if event == "error" else None)
                    return
            self.window.after(100, poll)

        threading.Thread(target=worker, daemon=True).start()
        self.window.after(100, poll)

    def enable_setup_buttons(self, enabled):
        state = ["!disabled"] if enabled else ["disabled"]
        for button in (self.install_button, self.signin_button, self.refresh_button, self.host_button):
            button.state(state)

    def install_tools(self):
        self.enable_setup_buttons(False)
        self.setup_status.set("Checking installed tools…")

        def install(update):
            windows_setup.install_tools(update)
            status = windows_setup.connect_tailscale(update)
            if status.get("BackendState") == "Running" and not windows_setup.sync_firewall_enabled():
                update("Allowing Tailscale sync · approve Windows administrator access if prompted")
                try:
                    windows_setup.enable_sync_firewall()
                except OSError as error:
                    status.update(DeskSyncError=str(error))
            return self.named_tailnet(status)

        self.background(install, self.tailnet_finished, self.setup_status)

    def sign_in_tailscale(self):
        self.enable_setup_buttons(False)
        self.setup_status.set("Checking Tailscale on this PC…")
        self.background(lambda update: self.named_tailnet(windows_setup.connect_tailscale(update)),
                        self.tailnet_finished, self.setup_status)

    def open_tailscale(self):
        self.run(windows_setup.open_tailscale)

    def refresh_tailnet(self):
        if self.refresh_button.instate(["disabled"]):
            return
        self.enable_setup_buttons(False)
        self.setup_status.set("Reading Tailscale devices…")
        self.background(lambda _: self.named_tailnet(windows_setup.read_tailnet()), self.tailnet_finished)

    def named_tailnet(self, status):
        if not self.device_id:
            return status
        try:
            targets = self.pairing.discover(self.device_id, status=status)
        except (OSError, ValueError):
            return status
        names = {node: label.rsplit("  ·  ", 1)[0] for label, (_, node, _) in targets.items()}
        devices = {}
        for key, device in (status.get("Peer") or {}).items():
            name = names.get(device.get("ID"))
            devices[key] = {**device, "HostName": name} if name else device
        return {**status, "Peer": devices}

    def tailnet_finished(self, status, error):
        self.enable_setup_buttons(True)
        self.update_desktop_status()
        self.tailnet_choices = {}
        local = ""
        message = error or windows_setup.tailnet_message(status)
        if not error and status.get("BackendState") == "Running":
            self.tailnet_choices = remote_desktop.tailnet_peers(status)
            local = next(remote_desktop.tailnet_addresses(status.get("TailscaleIPs")), "")
            network = status.get("CurrentTailnet") or {}
            name = network.get("Name") or network.get("MagicDNSSuffix")
            connection = f"Connected to {name}" if name else "Tailscale connected"
            if not local:
                message = connection + " · waiting for a Tailscale IPv4 address"
            elif not self.tailnet_choices:
                message = connection + " · no other PCs visible. Check that both PCs joined the same Tailscale network."
            else:
                message = f"{connection} · {len(self.tailnet_choices)} other device(s)"

        choices = list(self.tailnet_choices)
        self.host_peer_menu.configure(values=choices)
        self.desktop_peer_menu.configure(values=choices)
        if self.setup_peer.get() not in self.tailnet_choices:
            self.setup_peer.set(choices[0] if len(choices) == 1 else "")
        if self.desktop_peer.get() not in self.tailnet_choices:
            self.desktop_peer.set(choices[0] if len(choices) == 1 else "")
        if len(choices) == 1 and not self.desktop_address.get():
            self.desktop_address.set(self.tailnet_choices[choices[0]])
        self.own_tailnet_address = local
        self.local_address.set(f"This PC · {local}" if local else "Tailscale address will appear here.")
        if not error and status.get("DeskSyncError"):
            message += " · " + status["DeskSyncError"]
        self.setup_status.set(message)

    def copy_local_address(self):
        if address := getattr(self, "own_tailnet_address", ""):
            self.window.clipboard_clear()
            self.window.clipboard_append(address)

    def configure_host(self):
        peer = self.tailnet_choices.get(self.setup_peer.get())
        if not peer:
            self.host_status.set("Select your laptop. If it’s missing, connect Tailscale on the laptop and refresh devices.")
            return
        if not messagebox.askyesno(
            "Configure Desk to Desk host",
            f"Allow remote control from {self.setup_peer.get()}?\n\n"
            "Confirm you have already set a permanent password in RustDesk. "
            "Desk to Desk will set password-only approval and replace RustDesk’s IP allowlist with this laptop.",
            parent=self.window,
        ):
            return

        def configure(update):
            status = windows_setup.read_tailnet()
            remote_desktop.check_peer(status, peer)
            local = next(remote_desktop.tailnet_addresses(status.get("TailscaleIPs")), None)
            rustdesk = windows_setup.installed_executable("RustDesk", "rustdesk.exe")
            if not local or not rustdesk:
                raise ValueError("Complete Install and connect first.")
            update("Configuring RustDesk · approve the Windows administrator prompt")
            with tempfile.TemporaryDirectory(prefix="vian-host-") as temporary:
                result = Path(temporary) / "result.txt"
                code = windows_setup.elevated_script("ConfigureRustDesk.ps1", [rustdesk, peer, local, result])
                detail = result.read_text(encoding="utf-8-sig").strip() if result.exists() else ""
                if code or detail != "OK":
                    raise OSError(detail or "Host setup did not complete. Open RustDesk and check its service.")
            return ("Host configured. On your laptop, open Remote Desktop, choose this PC, and enter your "
                    "RustDesk password when you connect.")

        def finish(result, error):
            self.enable_setup_buttons(True)
            self.host_status.set(error or result)

        self.enable_setup_buttons(False)
        self.background(configure, finish, self.host_status)

    def build_desktop(self, parent):
        panel = card(parent, "Connect to a PC")
        self.desktop_peer = tk.StringVar()
        ttk.Label(panel, text="Home PC", style="Card.TLabel").pack(anchor="w", pady=(3, 5))
        self.desktop_peer_menu = ttk.Combobox(panel, textvariable=self.desktop_peer, state="readonly", width=38)
        self.desktop_peer_menu.pack(anchor="w")
        self.desktop_peer_menu.bind("<<ComboboxSelected>>", lambda _: self.desktop_address.set(
            self.tailnet_choices.get(self.desktop_peer.get(), "")))
        ttk.Label(panel, text="Tailscale address", style="Card.TLabel").pack(anchor="w", pady=(9, 5))
        address = ttk.Entry(panel, textvariable=self.desktop_address, width=38)
        address.pack(anchor="w")
        address.bind("<Return>", lambda _: self.connect_desktop())

        buttons = ActionRow(panel, card=True)
        buttons.pack(fill="x", pady=(12, 0))
        self.desktop_connect = buttons.button("Connect", self.connect_desktop, primary=True)
        buttons.button("Select RustDesk…", self.select_rustdesk)
        buttons.button("Refresh devices", self.refresh_tailnet)
        self.update_desktop_status()
        ttk.Label(panel, textvariable=self.desktop_status, style="Quiet.Card.TLabel",
                  wraplength=530, justify="left").pack(anchor="w")

        panel = card(parent, "On the home PC")
        ttk.Label(panel, style="Quiet.Card.TLabel", wraplength=530, justify="left", text=(
            "Use Setup → Configure this PC as host and leave the PC awake."
        )).pack(anchor="w")
        panel = card(parent, "Multiple monitors")
        ttk.Label(panel, style="Quiet.Card.TLabel", wraplength=530, justify="left", text=(
            "Use RustDesk’s monitor menu to switch displays. You can also enable "
            "Show displays as individual windows in RustDesk’s Display settings."
        )).pack(anchor="w")

    def rustdesk_path(self):
        if configured := self.desktop_profile.get("executable"):
            path = Path(configured)
            if path.is_absolute() and path.is_file():
                return path
        return remote_desktop.installed_executable("RustDesk", "rustdesk.exe")

    def update_desktop_status(self):
        binary = self.rustdesk_path()
        self.desktop_status.set(f"RustDesk found at {binary}" if binary else "Use Install and connect in the Setup tab.")

    def save_desktop_profile(self):
        self.desktop_profile_path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.desktop_profile_path.with_suffix(".new")
        temporary.write_text(json.dumps(self.desktop_profile), encoding="utf-8")
        temporary.replace(self.desktop_profile_path)

    def select_rustdesk(self):
        path = filedialog.askopenfilename(parent=self.window, title="Select the official RustDesk executable",
                                          filetypes=[("Windows executable", "*.exe")])
        if path:
            self.desktop_profile["executable"] = path
            self.run(self.save_desktop_profile)
            self.update_desktop_status()

    def connect_desktop(self):
        if self.desktop_connect.instate(["disabled"]):
            return
        executable, target = self.rustdesk_path(), self.desktop_address.get()
        result = queue.SimpleQueue()
        self.desktop_connect.state(["disabled"])
        self.desktop_status.set("Checking Tailscale and opening RustDesk…")

        def open_session():
            try:
                result.put((remote_desktop.connect(executable, target), None))
            except (OSError, ValueError, subprocess.SubprocessError) as error:
                result.put((None, str(error)))

        def finish():
            try:
                address, error = result.get_nowait()
            except queue.Empty:
                self.window.after(100, finish)
                return
            self.desktop_connect.state(["!disabled"])
            if error:
                self.desktop_status.set(error)
                return
            self.desktop_profile["address"] = address
            self.run(self.save_desktop_profile)
            self.desktop_status.set("RustDesk opened. Complete authentication in its session window.")

        threading.Thread(target=open_session, daemon=True).start()
        self.window.after(100, finish)

    def table(self, parent, columns, widths, height=14, expand=True, *, icons=False):
        container = ttk.Frame(parent)
        container.pack(fill="both", expand=expand)
        table = ttk.Treeview(container, columns=columns, show="tree headings" if icons else "headings",
                             height=height, selectmode="browse")
        if icons:
            table.column("#0", width=34, stretch=False, minwidth=34)
        table.tag_configure("alternate", background="#f8f2e9")
        for column, width in zip(columns, widths):
            table.heading(column, text=column)
            table.column(column, width=width, minwidth=120)
        scroll = ttk.Scrollbar(container, orient="vertical", command=table.yview)
        table.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        table.pack(side="left", fill="both", expand=True)
        return table

    def run(self, action):
        try:
            return action()
        except (OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
            messagebox.showerror("Desk to Desk", str(error), parent=self.window)
        return None

    def start(self):
        try:
            self.device_id = self.engine.start()
        except (OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
            self.status.set(f"Sync engine unavailable · {error}")
            return
        self.status.set("Sync engine running")
        threading.Thread(target=self.pairing.serve, args=(self.device_id, self.stopping), daemon=True).start()
        self.refresh()

    def refresh(self):
        try:
            connections = self.engine.call("system/connections")["connections"]
            self.peers = {entry["deviceID"]: entry for entry in self.engine.call("config/devices")
                          if entry["deviceID"] != self.device_id}
            self.fill(self.peer_table, {
                key: (item["name"] or key, "Online" if connections.get(key, {}).get("connected") else "Offline")
                for key, item in self.peers.items()
            })
            folders = self.engine.call("config/folders")
            self.shares = {item["id"]: item for item in folders}
            self.offers = {}
            known = self.pairing.known_devices()
            stopped = self.pairing.stopped_transfers()
            rows = {}
            for share_id, devices in (self.engine.call("cluster/pending/folders") or {}).items():
                if share_id in stopped:
                    continue
                for peer, offered in sorted(devices["offeredBy"].items(), key=lambda item: item[0] not in known):
                    if peer not in self.peers or not SHARE_ID.fullmatch(share_id):
                        continue
                    try:
                        parts, single = decode_label(offered["label"])
                    except ValueError:
                        continue
                    self.offers[share_id] = (peer, offered["label"], parts, single)
                    copy = copy_label(offered["label"])
                    invitation = "Copy invitation" if copy else "Sync invitation"
                    rows[share_id] = (" › ".join(parts),
                                      self.receive_errors.get(share_id) or
                                      ("Receiving in the sync library" if peer in known and automatic_label(offered["label"]) else
                                       f"{invitation} · double-click to accept"))
                    break
            self.receive_same_account(known)
            try:
                self.file_status, self.conflicts = self.conflict_queue.get_nowait()
            except queue.Empty:
                pass
            local_conflicts = {key for key, value in self.file_status.items() if value.startswith("Conflict")}
            active = set(self.conflicts) | local_conflicts
            self.conflict_status.set("Sync conflict · both versions preserved" if active else "")
            self.announced_conflicts.intersection_update(active)
            if active - self.announced_conflicts and self.window.winfo_viewable():
                self.announced_conflicts.update(active)
                self.window.after_idle(self.alert_conflict)
            for folder in folders:
                try:
                    parts, _ = decode_label(folder["label"])
                except ValueError:
                    continue
                status = self.engine.call("db/status", folder=folder["id"])
                remotes = [device["deviceID"] for device in folder["devices"] if device["deviceID"] != self.device_id]
                copy = copy_label(folder["label"])
                if status["state"] != "idle":
                    label = status.get("error") or status["state"].capitalize()
                elif self.copy_state.get(folder["id"]):
                    label = "Copy complete"
                elif not remotes:
                    label = "No paired PCs for this transfer"
                elif any(not connections.get(peer, {}).get("connected") for peer in remotes):
                    label = "Waiting for paired PC"
                else:
                    progress = [self.engine.call("db/completion", folder=folder["id"], device=peer)
                                for peer in remotes]
                    if any(item.get("remoteState") in {"unknown", "notSharing"} for item in progress):
                        label = ("Waiting for the receiving PC" if automatic_label(folder["label"])
                                 else "Waiting for invitation acceptance")
                    elif status.get("needTotalItems", 0) or any(item.get("completion", 0) < 100 for item in progress):
                        label = "Transferring"
                    else:
                        label = "Copy complete" if copy else "Synced"
                        if copy:
                            self.copy_state[folder["id"]] = True
                mirror_status = self.file_status.get(folder["id"])
                if mirror_status and mirror_status != "Original and sync folder match":
                    label = mirror_status
                rows[folder["id"]] = (" › ".join(parts), label)
            self.fill(self.sync_table, rows)
            if not self.file_operation:
                self.status.set("Sync engine running")
        except (OSError, ValueError, KeyError, TypeError) as error:
            self.status.set(f"Sync status unavailable · {error}")
        finally:
            self.window.after(3500, self.refresh)

    @staticmethod
    def fill(table, rows, images=None):
        current = table.selection()
        old = set(table.get_children())
        for index, (key, values) in enumerate(rows.items()):
            options = {"values": values, "tags": ("alternate",) if index % 2 else ()}
            if images:
                options["image"] = images.get(values[1], images["File"])
            if key in old:
                table.item(key, **options)
                old.remove(key)
            else:
                table.insert("", "end", iid=key, **options)
        for key in old:
            table.delete(key)
        if current and table.exists(current[0]):
            table.selection_set(current)

    def navigate(self, folder=None):
        try:
            entries = drive_roots() if folder is None else sorted(
                folder.iterdir(), key=lambda item: (not item.is_dir(), item.name.casefold()))
        except OSError as error:
            self.path_status.set(str(error))
            return
        self.folder = folder
        self.current_path.set(str(folder) if folder is not None else "This PC")
        self.path_status.set(f"{len(entries)} items")
        self.paths.clear()
        rows = {}
        self.browser.delete(*self.browser.get_children())
        for entry in entries:
            key = str(len(self.paths))
            self.paths[key] = entry
            rows[key] = (entry.name if folder is not None else str(entry),
                         "Drive" if folder is None else "Folder" if entry.is_dir() else entry.suffix.upper() or "File")
        self.fill(self.browser, rows, self.browser_icons)

    def go_to(self):
        value = self.current_path.get().strip()
        self.navigate() if value.casefold() == "this pc" else self.navigate(Path(value))

    def up(self):
        if self.folder is not None:
            self.navigate(self.folder.parent if self.folder.parent != self.folder else None)

    def selected(self, table):
        selection = table.selection()
        return selection[0] if selection else None

    def open_selection(self):
        path = self.paths.get(self.selected(self.browser))
        if path is not None:
            self.navigate(path) if path.is_dir() else self.run(lambda: os.startfile(path))

    def copy_id(self):
        if self.device_id:
            self.window.clipboard_clear()
            self.window.clipboard_append(self.device_id)
            self.pair_status.set("Device ID copied · paste it into Pair with ID on the other PC")

    def rename_sync(self):
        name = simpledialog.askstring(
            "Display name", "Enter the name other Desk to Desk PCs will see. Leave blank for the computer name.",
            initialvalue=self.pairing.name, parent=self.window,
        )
        if name is not None:
            self.run(lambda: self.pairing.rename(name))
            self.local_name.set(self.pairing.name)

    def choose_sync_library(self):
        selected = filedialog.askdirectory(
            parent=self.window, title="Choose the default folder for new syncs and copies",
            initialdir=str(self.library if self.library.is_dir() else Path.home()), mustexist=True,
        )
        if selected:
            self.run(lambda: self.set_sync_library(Path(selected)))

    def set_sync_library(self, path):
        if path is not None:
            path = path.resolve(strict=True)
            if not path.is_dir() or ctypes.windll.kernel32.GetDriveTypeW(path.anchor) not in (2, 3):
                raise ValueError("Choose a folder on a local or removable Windows drive.")
            if path == USER_ROOT or USER_ROOT in path.parents:
                raise ValueError("Choose a folder outside Desk to Desk’s application storage.")
        with self.receive_lock:
            self.pairing.set_library(path)
            self.library = path or self.default_library
        self.library_display.set(str(self.library))
        self.pair_status.set("New incoming syncs and copies will use this folder.")

    def enable_sync(self):
        if self.install_button.instate(["disabled"]):
            return
        self.enable_setup_buttons(False)
        self.setup_status.set("Allowing Tailscale sync · approve Windows administrator access if prompted")

        def finished(_, error):
            self.enable_setup_buttons(True)
            self.setup_status.set(error or "Same-account sync is available while Desk to Desk is running.")

        self.background(lambda _: windows_setup.enable_sync_firewall(force=True), finished)

    def pair(self):
        if self.pair_busy or self.file_operation:
            return
        if not self.device_id:
            self.pair_status.set("Wait for the sync engine to start, then try again.")
            return
        self.pair_busy = True
        self.pair_button.state(["disabled"])
        self.pair_status.set("Finding computers on your Tailscale account…")

        def finish(message=""):
            self.pair_busy = False
            self.pair_button.state(["!disabled"])
            self.pair_status.set(message)

        def discovered(peers, error):
            if error or not peers:
                finish(error or "No other Windows PCs found on your Tailscale account.")
                return
            selected = self.choose_pair_target(peers)
            if not selected:
                finish()
                return
            self.pair_status.set(f"Pairing with {selected}…")
            self.background(lambda _: self.pairing.pair(peers[selected], self.device_id),
                            lambda _, error: finish(error or f"Paired with {selected}."))

        self.background(lambda _: self.pairing.discover(self.device_id), discovered)

    def choose_pair_target(self, peers):
        dialog = tk.Toplevel(self.window)
        dialog.title("Pair a computer")
        dialog.transient(self.window)
        set_titlebar(dialog)
        dialog.grab_set()
        ttk.Label(dialog, text="Select a PC on your Tailscale account.", padding=(16, 12, 16, 6)).pack(anchor="w")
        choice = tk.StringVar(value=next(iter(peers)) if len(peers) == 1 else "")
        menu = ttk.Combobox(dialog, textvariable=choice, values=list(peers), state="readonly", width=48)
        menu.pack(fill="x", padx=16)
        target = None

        def confirm():
            nonlocal target
            if choice.get() in peers:
                target = choice.get()
                dialog.destroy()

        controls = ttk.Frame(dialog, padding=(16, 0, 16, 12))
        controls.pack(fill="x")
        ttk.Button(controls, text="Pair", style="Action.TButton", command=confirm).pack(side="left")
        ttk.Button(controls, text="Cancel", command=dialog.destroy).pack(side="left", padx=6)
        dialog.bind("<Return>", lambda _: confirm())
        dialog.bind("<Escape>", lambda _: dialog.destroy())
        menu.focus_set()
        self.window.wait_window(dialog)
        return target

    def pair_with_id(self):
        if not self.device_id:
            return
        device_id = simpledialog.askstring("Pair with ID", "Device ID shown on the other PC", parent=self.window)
        if not device_id:
            return
        name = simpledialog.askstring("Pair with ID", "Name for that PC", parent=self.window)
        if name:
            self.run(lambda: self.engine.pair(device_id, name))

    def remove_peer(self):
        device_id = self.selected(self.peer_table)
        if device_id and messagebox.askyesno("Remove computer", "Revoke future sync access for this computer?",
                                             parent=self.window):
            def forget():
                with self.receive_lock:
                    self.pairing.forget(device_id)

            self.run(forget)

    def choose_peers(self, choices, copy=False):
        dialog = tk.Toplevel(self.window)
        dialog.title("Copy to computers" if copy else "Sync to computers")
        dialog.transient(self.window)
        set_titlebar(dialog)
        dialog.grab_set()
        options = {label: tk.BooleanVar(value=len(choices) == 1) for label in choices}
        for label, selected in options.items():
            ttk.Checkbutton(dialog, text=label, variable=selected).pack(anchor="w", padx=16, pady=5)
        selected_peers = []

        def confirm():
            selected_peers.extend(choices[label] for label, value in options.items() if value.get())
            if selected_peers:
                dialog.destroy()

        buttons = ttk.Frame(dialog, padding=(16, 10))
        buttons.pack(anchor="w")
        ttk.Button(buttons, text="Start copy" if copy else "Start sync", command=confirm).pack(side="left")
        ttk.Button(buttons, text="Cancel", command=dialog.destroy).pack(side="left", padx=6)
        dialog.bind("<Escape>", lambda _: dialog.destroy())
        self.window.wait_window(dialog)
        return selected_peers

    def offer_selection(self, *, copy=False):
        path = self.paths.get(self.selected(self.browser))
        if path is None or not self.device_id:
            messagebox.showinfo("Send files", "Select a local file or folder after the sync engine has started.",
                                parent=self.window)
            return
        if self.pair_busy or self.file_operation:
            return
        self.pair_busy = True
        self.status.set("Finding computers on your Tailscale account…")

        def discovered(targets, error):
            choices = targets.copy() if targets else {}
            listed = {target[2] for target in choices.values()}
            for device_id, peer in self.peers.items():
                if device_id not in listed:
                    name = peer["name"] or device_id
                    choices[f"{name}  ·  {device_id[:7]} (paired)"] = device_id
            if not choices:
                self.pair_busy = False
                messagebox.showinfo("Send files", error or "No other PCs found on your Tailscale account.",
                                    parent=self.window)
                return
            try:
                selected = self.choose_peers(choices, copy)
            finally:
                self.pair_busy = False
            if selected:
                def send():
                    automatic = all(isinstance(target, tuple) for target in selected)
                    peers = [target if isinstance(target, str) else self.pairing.pair(target, self.device_id)
                             for target in selected]
                    self.register_selection(path, list(dict.fromkeys(peers)), copy=copy, automatic=automatic)

                self.run_file_action("Preparing copy…" if copy else "Preparing sync…", send,
                                     "Copy started" if copy else "Sync started")

        self.background(lambda _: self.pairing.discover(self.device_id), discovered)

    def run_file_action(self, pending, action, success):
        if self.file_operation:
            messagebox.showinfo("Desk to Desk", "A file operation is already in progress.", parent=self.window)
            return
        self.file_operation = True
        self.status.set(pending)

        def finish(value, error):
            self.file_operation = False
            description = success(value) if callable(success) and not error else success
            self.status.set(error or description)
            if error:
                messagebox.showerror("Desk to Desk", error, parent=self.window)

        self.background(lambda _: action(), finish)

    def register_selection(self, path, peers, *, copy=False, automatic=False):
        absolute = Path(os.path.abspath(path))
        if absolute.resolve() != absolute or ctypes.windll.kernel32.GetDriveTypeW(absolute.anchor) not in (2, 3):
            raise ValueError("Choose a regular file or folder on a local hard drive or USB drive.")
        if absolute == USER_ROOT or USER_ROOT in absolute.parents or absolute in USER_ROOT.parents:
            raise ValueError("Choose a project outside Desk to Desk’s application files.")
        if not absolute.exists():
            raise ValueError("That file or folder is no longer available.")
        single = absolute.is_file()
        label = encode_label(self.pairing.name, volume_name(absolute), absolute.parts[1:], single,
                             copy=copy, automatic=automatic)
        share_id = "fixboi-" + uuid.uuid4().hex[:24]
        if copy:
            stage = USER_ROOT / "one-time-copies" / share_id
            stage.parent.mkdir(parents=True, exist_ok=True)
            try:
                snapshot(absolute, stage)
                self.engine.share(share_id, label, stage, peers, absolute.name if single else None, mode="sendonly")
            except (ValueError, OSError):
                # A timed-out API call may have registered the snapshot. Keep it in that case.
                if all(folder["id"] != share_id for folder in self.engine.call("config/folders")):
                    shutil.rmtree(stage, ignore_errors=True)
                raise
        elif single:
            with self.mirror_lock:
                self.register_single_file(absolute, peers, label, share_id)
        else:
            self.engine.share(share_id, label, absolute, peers)

    def register_single_file(self, absolute, peers, label, share_id):
        for entry in self.job_root.glob("*.json"):
            if Path(json.loads(entry.read_text(encoding="utf-8"))["original"]) == absolute:
                raise ValueError("This file already has a sync job.")
        self.job_root.mkdir(parents=True, exist_ok=True)
        stage = USER_ROOT / "single-files" / share_id / absolute.name
        stage.parent.mkdir(parents=True)
        identity = drive_identity(absolute.anchor)
        baseline = seed(absolute, stage)
        job_path = self.job_root / (share_id + ".json")
        save_job(job_path, {"original": str(absolute), "stage": str(stage), "volume": identity, "baseline": baseline})
        try:
            self.engine.share(share_id, label, stage.parent, peers, absolute.name)
        except (ValueError, OSError):
            if all(folder["id"] != share_id for folder in self.engine.call("config/folders")):
                job_path.unlink()
                shutil.rmtree(stage.parent, ignore_errors=True)
            raise

    def sync_action(self):
        key = self.selected(self.sync_table)
        if key in self.offers:
            self.run(lambda: self.accept(key, *self.offers[key]))
        elif key in self.shares:
            self.run(lambda: os.startfile(self.shares[key]["path"]))

    def accept(self, share_id, peer, label, parts, single):
        copy = copy_label(label)
        default = mirror_path(self.library, parts, single, copy=copy)
        if copy:
            default = next_copy_path(default, single)
        choice = messagebox.askyesnocancel(
            "Accept copy" if copy else "Accept sync",
            f"{'Receive a one-time copy' if copy else 'Start two-way sync'} here?\n\n{default}\n\n"
            "Choose Yes to use this path, or No to pick a parent folder.",
            parent=self.window,
        )
        if choice is None:
            return
        if not choice:
            selected = filedialog.askdirectory(parent=self.window, title="Choose the parent folder for this transfer")
            if not selected:
                return
            default = mirror_path(Path(selected), parts, single, copy=copy)
            if copy:
                default = next_copy_path(default, single)
        if default.exists():
            raise ValueError(f"The destination already exists. Choose another parent folder:\n{default}")
        self.run_file_action(
            "Accepting invitation…",
            lambda: self.receive_transfer(share_id, peer, label, parts, single, destination=default),
            "Invitation accepted",
        )

    def receive_transfer(self, share_id, peer, label, parts, single, *, destination=None, automatic=False):
        with self.receive_lock:
            if share_id in self.pairing.stopped_transfers():
                return
            if automatic and peer not in self.pairing.known_devices():
                return
            if not any(device["deviceID"] == peer for device in self.engine.call("config/devices")):
                return
            if any(folder["id"] == share_id for folder in self.engine.call("config/folders")):
                return
            copy = copy_label(label)
            if destination is None:
                if self.pairing.library is not None and not self.library.is_dir():
                    raise OSError("The default sync location is unavailable. Reconnect its drive or choose another folder.")
                base = mirror_path(self.library, parts, single, copy=copy)
                destination = next_copy_path(base, single, suffix=" - copy" if copy else " - sync")
            self.engine.share(share_id, label, destination, [peer], parts[-1] if single else None,
                              mode="receiveonly" if copy else "sendreceive", create_new=True)

    def receive_same_account(self, known):
        if self.receiving or self.file_operation:
            return
        offers = {key: offer for key, offer in self.offers.items()
                  if offer[0] in known and automatic_label(offer[1])}
        if not offers:
            self.receive_errors = {}
            return
        self.receiving = True

        def receive(_):
            errors = {}
            try:
                trusted = self.pairing.authorized_devices(windows_setup.read_tailnet())
            except (OSError, ValueError, subprocess.SubprocessError):
                return {key: "Waiting for Tailscale to verify the sending PC" for key in offers}
            for key, offer in offers.items():
                if self.stopping.is_set():
                    break
                if offer[0] not in trusted:
                    errors[key] = "Waiting for Tailscale to verify the sending PC"
                    continue
                try:
                    self.receive_transfer(key, *offer, automatic=True)
                except (OSError, ValueError, KeyError) as error:
                    errors[key] = f"Couldn’t receive in sync library · {error}"
            return errors

        def finished(errors, error):
            self.receiving = False
            if not error:
                self.receive_errors = errors

        self.background(receive, finished)

    def stop_transfer(self):
        key = self.selected(self.sync_table)
        folder = self.shares.get(key)
        if not folder:
            return
        copy = copy_label(folder["label"])
        complete = self.copy_state.get(key)
        if copy and not complete and folder["type"] == "receiveonly":
            self.run(lambda: self.check_copy_finished(key))
            complete = self.copy_state.get(key)
        if copy and not complete:
            action = "Cancel this copy"
        elif copy:
            action = "Finish this copy"
        else:
            action = "Stop syncing this selection"
        if not messagebox.askyesno(action, f"{action}?\n\nFiles already on either PC will stay there.",
                                   parent=self.window):
            return

        def stop():
            with self.receive_lock, self.mirror_lock:
                self.pairing.stop_transfer(key)
                (self.job_root / (key + ".json")).unlink(missing_ok=True)
            stage = USER_ROOT / "one-time-copies" / key
            if copy and SHARE_ID.fullmatch(key) and Path(folder["path"]) == stage:
                shutil.rmtree(stage, ignore_errors=True)

        self.run_file_action("Removing transfer…", stop, "Removed transfer")

    def check_copy_finished(self, key):
        status = self.engine.call("db/status", folder=key)
        if status.get("state") == "idle" and status.get("globalTotalItems") and not status.get("needTotalItems"):
            self.copy_state[key] = True

    def copy_local_selection(self):
        path = self.paths.get(self.selected(self.browser))
        if path is None or path == Path(path.anchor):
            return
        parent = filedialog.askdirectory(parent=self.window, title="Choose where to put the copy")
        if parent:
            destination = Path(parent)
            if ctypes.windll.kernel32.GetDriveTypeW(destination.anchor) not in (2, 3):
                messagebox.showinfo("Copy to this PC", "Choose a local or USB destination drive.", parent=self.window)
                return
            self.run_file_action("Copying…", lambda: copy_into(path, destination),
                                 lambda target: f"Copied to {target}")

    def make_accessible(self):
        folder = self.paths.get(self.selected(self.browser))
        if folder is None or not folder.is_dir() or folder == Path(folder.anchor):
            messagebox.showinfo("Make folder accessible", "Select a project folder below a local drive root.",
                                parent=self.window)
            return
        self.run(lambda: self.prepare_live_share(folder))

    def prepare_live_share(self, folder):
        if folder.resolve() != folder or ctypes.windll.kernel32.GetDriveTypeW(folder.anchor) not in (2, 3):
            raise ValueError("Choose a regular local project folder.")
        if folder == USER_ROOT or USER_ROOT in folder.parents or folder in USER_ROOT.parents:
            raise ValueError("Choose a project outside Desk to Desk’s application files.")
        if not self.tailnet_choices:
            raise ValueError("Connect Tailscale on both PCs and refresh devices in Setup.")
        peer = self.pick_tailnet_peer("Make folder accessible")
        if not peer:
            return
        name = simpledialog.askstring("Make folder accessible", "Share name (letters, numbers, _ or -)",
                                      parent=self.window)
        if not name:
            return
        account = simpledialog.askstring("Make folder accessible", r"Windows account allowed to write (PC\User)",
                                         initialvalue=f"{socket.gethostname()}\\{os.getenv('USERNAME', '')}",
                                         parent=self.window)
        if not account or not messagebox.askyesno(
                "Make folder accessible",
                f"Share {folder} with {peer}?\n\nWindows will grant {account} writable access.",
                parent=self.window):
            return

        def create():
            remote_desktop.check_peer(windows_setup.read_tailnet(), peer)
            with tempfile.TemporaryDirectory(prefix="vian-share-") as temporary:
                result = Path(temporary) / "share.txt"
                code = windows_setup.elevated_script("LiveShare.ps1", [folder, name, account, peer, result])
                address = result.read_text(encoding="utf-8-sig").strip() if result.exists() else ""
                if code or not address:
                    raise OSError(address or "Windows could not create the share. Check the account and share name.")
                return private_unc(address)

        def ready(address):
            self.window.clipboard_clear()
            self.window.clipboard_append(address)
            messagebox.showinfo("Folder accessible", f"Share path copied to the clipboard.\n\n{address}",
                                parent=self.window)
            return f"Folder accessible · {address}"

        self.run_file_action("Creating Windows share…", create, ready)

    def pick_tailnet_peer(self, title):
        dialog = tk.Toplevel(self.window)
        dialog.title(title)
        dialog.transient(self.window)
        set_titlebar(dialog)
        dialog.grab_set()
        options = list(self.tailnet_choices)
        choice = tk.StringVar(value=options[0] if len(options) == 1 else "")
        ttk.Label(dialog, text="Choose the computer").pack(anchor="w", padx=14, pady=(12, 4))
        ttk.Combobox(dialog, values=options, textvariable=choice, state="readonly", width=42).pack(padx=14)
        result = []
        def select():
            if address := self.tailnet_choices.get(choice.get()):
                result.append(address)
                dialog.destroy()
        ttk.Button(dialog, text="Choose", command=select).pack(pady=12)
        self.window.wait_window(dialog)
        return result[0] if result else None

    def open_live(self, *, browse=False):
        def open_share():
            address = private_unc(self.live_path.get())
            remote_desktop.check_peer(windows_setup.read_tailnet(), ntpath.splitdrive(address)[0][2:].split("\\", 1)[0])
            if browse:
                self.select_page("drives")
                self.navigate(Path(address))
            else:
                os.startfile(address)

        self.run(open_share)

    def map_live(self):
        def map_share():
            address = private_unc(self.live_path.get())
            remote_desktop.check_peer(windows_setup.read_tailnet(), ntpath.splitdrive(address)[0][2:].split("\\", 1)[0])
            subprocess.Popen([str(windows_setup.system_binary("net.exe")), "use", "*", address, "/persistent:no"],
                             creationflags=subprocess.CREATE_NEW_CONSOLE)
        self.run(map_share)

    def monitor(self):
        conflicts = []
        cycle = 0
        while not self.stopping.is_set():
            results = {}
            for job in self.job_root.glob("*.json"):
                try:
                    with self.mirror_lock:
                        if job.exists():
                            results[job.stem] = self.mirror.check(job)
                except (OSError, ValueError, KeyError) as error:
                    results[job.stem] = f"Waiting · {error}"
            if cycle % 10 == 0:
                conflicts = self.find_conflicts()
            try:
                self.conflict_queue.get_nowait()
            except queue.Empty:
                pass
            self.conflict_queue.put_nowait((results, conflicts))
            cycle += 1
            self.stopping.wait(2)

    def find_conflicts(self):
        conflicts = []
        for folder in self.shares.copy().values():
            for root, dirs, files in os.walk(folder["path"]):
                if self.stopping.is_set():
                    return conflicts
                dirs[:] = [name for name in dirs if not name.startswith(".")
                           and not os.path.islink(os.path.join(root, name))
                           and not os.path.isjunction(os.path.join(root, name))]
                conflicts.extend(os.path.join(root, name) for name in files if ".sync-conflict-" in name)
        return conflicts

    def review_conflict(self):
        key = self.selected(self.sync_table)
        if self.file_status.get(key, "").startswith("Conflict"):
            def open_versions():
                job = json.loads((self.job_root / (key + ".json")).read_text(encoding="utf-8"))
                original = find_original(job)
                if original is not None:
                    os.startfile(original.parent)
                os.startfile(Path(job["stage"]).parent)
            self.run(open_versions)
        elif self.conflicts:
            self.run(lambda: os.startfile(Path(self.conflicts[0]).parent))

    def alert_conflict(self):
        if not self.stopping.is_set():
            messagebox.showwarning("Desk to Desk sync conflict", "Both copies changed. The versions were preserved. "
                                   "Open the sync folder to review them.", parent=self.window)

    def exit(self):
        if self.file_operation or self.recovery_pane.busy or self.receiving:
            self.show_window()
            messagebox.showinfo("Desk to Desk", "Wait for the current file or recovery operation to finish before exiting.",
                                parent=self.window)
            return
        self.stopping.set()
        if self.tray:
            self.tray.close()
        self.window.destroy()


def main():
    from windows_tray import activate_existing

    start_hidden = STARTUP in sys.argv[1:]
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("DrFixBoi.DeskToDesk")
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_wchar_p]
    kernel.CreateMutexW.restype = ctypes.c_void_p
    kernel.CloseHandle.argtypes = [ctypes.c_void_p]
    mutex = kernel.CreateMutexW(None, False, "Local\\DrFixBoiDriveLink")
    if not mutex or ctypes.get_last_error() == 183:
        if mutex:
            kernel.CloseHandle(mutex)
            if start_hidden:
                return
            # A second launch can arrive while the first is still building its window.
            for _ in range(20):
                if activate_existing():
                    return
                time.sleep(.05)
        messagebox.showinfo("Desk to Desk", "Desk to Desk is already running or could not open its session.")
        return
    try:
        application = tk.Tk()
        application.withdraw()
        vian = Vian(application, start_hidden=start_hidden)
        try:
            application.mainloop()
        finally:
            if vian.tray:
                vian.tray.close()
        if vian.pending_installer:
            vian.worker.join()
    finally:
        kernel.CloseHandle(mutex)
    if installer := vian.pending_installer:
        try:
            subprocess.Popen([str(installer)], cwd=installer.parent)
        except OSError as error:
            messagebox.showerror("Desk to Desk Update", f"Couldn’t start the installer. You can open it here:\n{installer}\n\n{error}")


if __name__ == "__main__":
    main()
