"""Dr. FixBoi's Windows drive browser and sync launcher."""

import base64
import ctypes
import json
import os
from pathlib import Path
import queue
import socket
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk
import uuid
import webbrowser

from engine import Engine, PRODUCT, SHARE_ID, USER_ROOT
from mirror import Mirror, drive_identity, find_original, save_job, seed
from paths import decode_label, encode_label, mirror_path, private_unc, volume_name
import remote_desktop


PURPLE = "#241139"
PAPER = "#fcf6eb"
INK = "#26183c"
ORANGE = "#ffca72"


def drive_roots():
    mask = ctypes.windll.kernel32.GetLogicalDrives()
    return [Path(f"{chr(65 + index)}:\\") for index in range(26) if mask & (1 << index)]


class DriveLink:
    def __init__(self, window):
        self.window = window
        self.engine = Engine()
        self.job_root = USER_ROOT / "file-jobs"
        self.library = Path.home() / "Drive Link"
        self.folder = None
        self.paths = {}
        self.peers = {}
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
        self.build()
        self.navigate()
        self.worker = threading.Thread(target=self.monitor, daemon=True)
        self.worker.start()
        self.window.protocol("WM_DELETE_WINDOW", self.window.iconify)
        self.window.after(100, self.start)

    def build(self):
        self.window.title(PRODUCT)
        self.window.geometry("1100x710")
        self.window.minsize(840, 620)
        self.window.configure(background=PAPER)
        style = ttk.Style(self.window)
        style.theme_use("clam")
        style.configure(".", font=("Segoe UI", 10), background=PAPER, foreground=INK)
        style.configure("Treeview", rowheight=28, background="#fffcf7", fieldbackground="#fffcf7")
        style.configure("Treeview.Heading", background="#efdeee", foreground=INK, font=("Segoe UI Semibold", 10))
        style.map("Treeview", background=[("selected", "#593f76")], foreground=[("selected", "white")])
        style.configure("TButton", padding=(10, 5))
        style.configure("Action.TButton", background=ORANGE, font=("Segoe UI Semibold", 10))

        banner = tk.Frame(self.window, bg=PURPLE, padx=22, pady=13)
        banner.pack(fill="x")
        tk.Label(banner, text="✦  " + PRODUCT, bg=PURPLE, fg=ORANGE,
                 font=("Segoe UI Black", 21), anchor="w").pack(side="left")
        ttk.Button(banner, text="Exit launcher", command=self.exit).pack(side="right")
        ttk.Label(self.window, textvariable=self.status, padding=(18, 6)).pack(fill="x")
        tabs = ttk.Notebook(self.window)
        tabs.pack(fill="both", expand=True, padx=16, pady=(0, 10))
        browse = ttk.Frame(tabs, padding=12)
        sync = ttk.Frame(tabs, padding=12)
        live = ttk.Frame(tabs, padding=18)
        tabs.add(browse, text="Browse drives")
        tabs.add(sync, text="Computers & sync")
        tabs.add(live, text="Live access")
        desktop = ttk.Frame(tabs, padding=18)
        tabs.add(desktop, text="Remote Desktop")
        self.build_desktop(desktop)

        navigation = ttk.Frame(browse)
        navigation.pack(fill="x", pady=(0, 10))
        ttk.Button(navigation, text="This PC", command=self.navigate).pack(side="left")
        ttk.Button(navigation, text="Up", command=self.up).pack(side="left", padx=6)
        address = ttk.Entry(navigation, textvariable=self.current_path)
        address.pack(side="left", fill="x", expand=True)
        address.bind("<Return>", lambda _: self.go_to())
        ttk.Button(navigation, text="Go", command=self.go_to).pack(side="left", padx=(6, 0))
        self.browser = self.table(browse, ("Name", "Type"), (550, 140))
        self.browser.bind("<Double-1>", lambda _: self.open_selection())
        browse_actions = ttk.Frame(browse)
        browse_actions.pack(fill="x", pady=(9, 0))
        ttk.Button(browse_actions, text="Sync selected file or folder…", style="Action.TButton",
                   command=self.offer_selection).pack(side="left")
        ttk.Button(browse_actions, text="Make folder accessible…", command=self.make_accessible).pack(
            side="left", padx=8)
        ttk.Button(browse_actions, text="Open", command=self.open_selection).pack(side="left")
        ttk.Label(browse_actions, textvariable=self.path_status).pack(side="left", padx=4)

        peers_bar = ttk.Frame(sync)
        peers_bar.pack(fill="x", pady=(0, 6))
        ttk.Button(peers_bar, text="Copy my device ID", command=self.copy_id).pack(side="left")
        ttk.Button(peers_bar, text="Pair a computer…", command=self.pair).pack(side="left", padx=6)
        ttk.Button(peers_bar, text="Remove selected computer…", command=self.remove_peer).pack(side="left")
        self.peer_table = self.table(sync, ("Paired computer", "Connection"), (400, 200), height=3, expand=False)
        ttk.Label(sync, text="Sync folders and invitations", font=("Segoe UI Semibold", 11),
                  padding=(0, 9, 0, 4)).pack(anchor="w")
        self.sync_table = self.table(sync, ("Selection", "Status"), (510, 360), height=8)
        self.sync_table.bind("<Double-1>", lambda _: self.sync_action())
        ttk.Label(sync, textvariable=self.conflict_status, padding=(0, 5)).pack(anchor="w")
        sync_actions = ttk.Frame(sync)
        sync_actions.pack(fill="x")
        ttk.Button(sync_actions, text="Accept invitation / Open local folder", command=self.sync_action).pack(side="left")
        ttk.Button(sync_actions, text="Review conflict", command=self.review_conflict).pack(side="left", padx=6)

        ttk.Label(live, text="Open a live Windows share", font=("Segoe UI Semibold", 15)).pack(anchor="w")
        ttk.Label(live, text=("Use Make folder accessible on the PC that has the files. "
                              "Then enter the share address here on the other PC."),
                  wraplength=675, padding=(0, 10)).pack(anchor="w")
        self.live_path = tk.StringVar()
        ttk.Label(live, text=r"Share path   \\100.64.0.1\Project", padding=(0, 3)).pack(anchor="w")
        ttk.Entry(live, textvariable=self.live_path, width=60).pack(anchor="w")
        ttk.Button(live, text="Open in File Explorer", style="Action.TButton",
                   command=self.open_live).pack(anchor="w", pady=10)
        ttk.Label(live, text="To give Rhino a drive letter, use File Explorer → This PC → Map network drive.",
                  wraplength=675).pack(anchor="w")

    def build_desktop(self, parent):
        ttk.Label(parent, text="Connect to your home desktop", font=("Segoe UI Semibold", 15)).pack(anchor="w")
        ttk.Label(parent, text="RustDesk streams your existing Windows desktop over Tailscale.",
                  wraplength=680, padding=(0, 8)).pack(anchor="w")
        ttk.Label(parent, text="Home PC Tailscale IPv4 address").pack(anchor="w", pady=(8, 4))
        address = ttk.Entry(parent, textvariable=self.desktop_address, width=38)
        address.pack(anchor="w")
        address.bind("<Return>", lambda _: self.connect_desktop())

        buttons = ttk.Frame(parent)
        buttons.pack(anchor="w", pady=10)
        self.desktop_connect = ttk.Button(buttons, text="Connect", style="Action.TButton", command=self.connect_desktop)
        self.desktop_connect.pack(side="left")
        ttk.Button(buttons, text="Select RustDesk…", command=self.select_rustdesk).pack(side="left", padx=8)
        ttk.Button(buttons, text="Get RustDesk", command=lambda: webbrowser.open(
            remote_desktop.RUSTDESK_DOWNLOAD)).pack(side="left")
        self.update_desktop_status()
        ttk.Label(parent, textvariable=self.desktop_status, wraplength=675).pack(anchor="w", pady=(0, 16))

        ttk.Label(parent, text="On the home PC", font=("Segoe UI Semibold", 11)).pack(anchor="w")
        ttk.Label(parent, wraplength=680, justify="left", padding=(0, 4), text=(
            "Install RustDesk, enable Direct IP access, and set a permanent password. "
            "Under IP Whitelisting, enter the laptop’s Tailscale IPv4. Leave both PCs connected to Tailscale."
        )).pack(anchor="w", pady=(0, 12))
        ttk.Label(parent, text="Multiple monitors", font=("Segoe UI Semibold", 11)).pack(anchor="w")
        ttk.Label(parent, wraplength=680, justify="left", padding=(0, 4), text=(
            "Use RustDesk’s monitor menu to switch home displays or open them in separate windows. "
            "Enable Show displays as individual windows in RustDesk’s Display settings."
        )).pack(anchor="w")

    def rustdesk_path(self):
        if configured := self.desktop_profile.get("executable"):
            path = Path(configured)
            if path.is_absolute() and path.is_file():
                return path
        return remote_desktop.installed_executable("RustDesk", "rustdesk.exe")

    def update_desktop_status(self):
        binary = self.rustdesk_path()
        self.desktop_status.set(f"RustDesk found at {binary}" if binary else "Install RustDesk or select its executable.")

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

    def table(self, parent, columns, widths, height=14, expand=True):
        container = ttk.Frame(parent)
        container.pack(fill="both", expand=expand)
        table = ttk.Treeview(container, columns=columns, show="headings", height=height, selectmode="browse")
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
            messagebox.showerror("Drive Link", str(error), parent=self.window)
        return None

    def start(self):
        self.device_id = self.run(self.engine.start)
        if not self.device_id:
            self.status.set("Sync engine unavailable · exit and reopen after fixing setup")
            return
        self.status.set(f"{socket.gethostname()}  ·  Sync engine running")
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
            rows = {}
            for share_id, devices in (self.engine.call("cluster/pending/folders") or {}).items():
                for peer, offered in devices["offeredBy"].items():
                    if peer not in self.peers or not SHARE_ID.fullmatch(share_id):
                        continue
                    try:
                        parts, single = decode_label(offered["label"])
                    except ValueError:
                        continue
                    self.offers[share_id] = (peer, offered["label"], parts, single)
                    rows[share_id] = (" › ".join(parts), "Invitation · double-click to accept")
                    break
            try:
                self.file_status, self.conflicts = self.conflict_queue.get_nowait()
            except queue.Empty:
                pass
            local_conflicts = {key for key, value in self.file_status.items() if value.startswith("Conflict")}
            active = set(self.conflicts) | local_conflicts
            self.conflict_status.set("Sync conflict · both versions preserved" if active else "")
            if active - self.announced_conflicts:
                self.window.after_idle(self.alert_conflict)
            self.announced_conflicts = active
            for folder in folders:
                try:
                    parts, _ = decode_label(folder["label"])
                except ValueError:
                    continue
                status = self.engine.call("db/status", folder=folder["id"])
                remotes = [device["deviceID"] for device in folder["devices"] if device["deviceID"] != self.device_id]
                if status["state"] != "idle":
                    label = status.get("error") or status["state"].capitalize()
                elif any(not connections.get(peer, {}).get("connected") for peer in remotes):
                    label = "Waiting for paired PC"
                else:
                    progress = [self.engine.call("db/completion", folder=folder["id"], device=peer)
                                for peer in remotes]
                    if any(item.get("remoteState") in {"unknown", "notSharing"} for item in progress):
                        label = "Waiting for invitation acceptance"
                    elif status.get("needTotalItems", 0) or any(item.get("completion", 0) < 100 for item in progress):
                        label = "Transferring"
                    else:
                        label = "Synced"
                mirror_status = self.file_status.get(folder["id"])
                if mirror_status and mirror_status != "Original and sync folder match":
                    label = mirror_status
                rows[folder["id"]] = (" › ".join(parts), label)
            self.fill(self.sync_table, rows)
            self.status.set(f"{socket.gethostname()}  ·  Sync engine running")
        except (OSError, ValueError, KeyError, TypeError) as error:
            self.status.set(f"Sync status unavailable · {error}")
        finally:
            self.window.after(3500, self.refresh)

    @staticmethod
    def fill(table, rows):
        current = table.selection()
        old = set(table.get_children())
        for key, values in rows.items():
            if key in old:
                table.item(key, values=values)
                old.remove(key)
            else:
                table.insert("", "end", iid=key, values=values)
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
        self.fill(self.browser, rows)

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
            self.status.set("Device ID copied · paste it into Pair a computer on the other PC")

    def pair(self):
        if not self.device_id:
            return
        device_id = simpledialog.askstring("Pair a computer", "Device ID shown on the other PC", parent=self.window)
        if not device_id:
            return
        name = simpledialog.askstring("Pair a computer", "Name for that PC", parent=self.window)
        if name:
            self.run(lambda: self.engine.pair(device_id, name))

    def remove_peer(self):
        device_id = self.selected(self.peer_table)
        if device_id and messagebox.askyesno("Remove computer", "Revoke future sync access for this computer?",
                                             parent=self.window):
            self.run(lambda: self.engine.call(f"config/devices/{device_id}", "DELETE"))

    def choose_peers(self):
        dialog = tk.Toplevel(self.window)
        dialog.title("Sync to computers")
        dialog.transient(self.window)
        dialog.grab_set()
        options = {peer: tk.BooleanVar(value=len(self.peers) == 1) for peer in self.peers}
        for peer, selected in options.items():
            ttk.Checkbutton(dialog, text=self.peers[peer]["name"] or peer, variable=selected).pack(
                anchor="w", padx=16, pady=5)
        selected_ids = []
        def confirm():
            selected_ids.extend(peer for peer, value in options.items() if value.get())
            dialog.destroy()
        ttk.Button(dialog, text="Send invitation", command=confirm).pack(padx=16, pady=12)
        self.window.wait_window(dialog)
        return selected_ids

    def offer_selection(self):
        path = self.paths.get(self.selected(self.browser))
        if path is None or not self.peers:
            messagebox.showinfo("Sync", "Select a local file or folder and pair a destination PC first.", parent=self.window)
            return
        peers = self.choose_peers()
        if peers:
            self.run(lambda: self.register_selection(path, peers))

    def register_selection(self, path, peers):
        absolute = Path(os.path.abspath(path))
        if absolute.resolve() != absolute or ctypes.windll.kernel32.GetDriveTypeW(absolute.anchor) not in (2, 3):
            raise ValueError("Choose a regular file or folder on a local hard drive or USB drive.")
        if absolute == USER_ROOT or USER_ROOT in absolute.parents or absolute in USER_ROOT.parents:
            raise ValueError("Choose a project outside Drive Link's application files.")
        if not absolute.exists():
            raise ValueError("That file or folder is no longer available.")
        single = absolute.is_file()
        label = encode_label(socket.gethostname(), volume_name(absolute), absolute.parts[1:], single)
        share_id = "fixboi-" + uuid.uuid4().hex[:24]
        if single:
            for entry in self.job_root.glob("*.json"):
                if Path(json.loads(entry.read_text(encoding="utf-8"))["original"]) == absolute:
                    raise ValueError("This file already has a sync job.")
            self.job_root.mkdir(parents=True, exist_ok=True)
            stage = USER_ROOT / "single-files" / share_id / absolute.name
            stage.parent.mkdir(parents=True)
            identity = drive_identity(absolute.anchor)
            baseline = seed(absolute, stage)
            self.engine.share(share_id, label, stage.parent, peers, absolute.name)
            save_job(self.job_root / (share_id + ".json"), {
                "original": str(absolute), "stage": str(stage), "volume": identity, "baseline": baseline,
            })
        else:
            self.engine.share(share_id, label, absolute, peers)

    def sync_action(self):
        key = self.selected(self.sync_table)
        if key in self.offers:
            peer, label, parts, single = self.offers[key]
            self.run(lambda: self.accept(key, peer, label, parts, single))
        elif key in self.shares:
            self.run(lambda: os.startfile(self.shares[key]["path"]))

    def accept(self, share_id, peer, label, parts, single):
        default = mirror_path(self.library, parts, single)
        if default.exists():
            raise ValueError(f"The destination already exists. Move it aside before accepting:\n{default}")
        if messagebox.askyesno("Accept sync invitation", f"Create a two-way sync folder here?\n\n{default}",
                               parent=self.window):
            self.engine.share(share_id, label, default, [peer], parts[-1] if single else None)

    def make_accessible(self):
        folder = self.paths.get(self.selected(self.browser))
        if folder is None or not folder.is_dir() or folder == Path(folder.anchor):
            messagebox.showinfo("Make folder accessible", "Select a project folder below a local drive root.",
                                parent=self.window)
            return
        fields = [
            ("Share name (letters, numbers, underscores or hyphens)", ""),
            ("Windows account with write access on this PC (COMPUTER\\User)",
             f"{socket.gethostname()}\\{os.getenv('USERNAME', '')}"),
            ("Tailscale IPv4 address of the PC you want to grant access to", ""),
        ]
        values = []
        for prompt, initial in fields:
            value = simpledialog.askstring("Make folder accessible", prompt, initialvalue=initial, parent=self.window)
            if value is None or not value.strip():
                return
            values.append(value.strip())
        name, account, peer = values
        if messagebox.askyesno("Make folder accessible",
                               f"Create a writable, encrypted Windows share for {folder}?\n\n"
                               f"Account: {account}\nTailscale peer: {peer}\n\n"
                               "The administrator window will show the address after setup.",
                               parent=self.window):
            self.run(lambda: self.create_live_share(folder, name, account, peer))

    @staticmethod
    def create_live_share(folder, name, account, peer):
        powershell = Path(os.environ["SystemRoot"]) / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
        script = Path(__file__).with_name("LiveShare.ps1")
        # Pass a single command to the Windows administrator console. Literal quoting
        # preserves spaces, apostrophes and Unicode in local paths and account names.
        quoted = ["'" + str(value).replace("'", "''") + "'" for value in (folder, name, account, peer)]
        command = "& {\n" + script.read_text(encoding="utf-8") + "\n} " + " ".join(quoted)
        encoded = base64.b64encode(command.encode("utf-16-le")).decode("ascii")
        parameters = f"-NoLogo -NoProfile -NoExit -EncodedCommand {encoded}"
        shell = ctypes.windll.shell32.ShellExecuteW
        shell.restype = ctypes.c_void_p
        result = shell(None, "runas", str(powershell), parameters, None, 1)
        if result is None or result <= 32:
            raise OSError("Windows did not start the administrator window.")

    def open_live(self):
        self.run(lambda: os.startfile(private_unc(self.live_path.get())))

    def monitor(self):
        conflicts = []
        cycle = 0
        while not self.stopping.is_set():
            results = {}
            for job in self.job_root.glob("*.json"):
                try:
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
            messagebox.showwarning("Drive Link sync conflict", "Both copies changed. The versions were preserved. "
                                   "Open the sync folder to review them.", parent=self.window)

    def exit(self):
        self.stopping.set()
        self.window.destroy()


if __name__ == "__main__":
    application = tk.Tk()
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateMutexW.restype = ctypes.c_void_p
    mutex = kernel.CreateMutexW(None, False, "Local\\DrFixBoiDriveLink")
    if not mutex or ctypes.get_last_error() == 183:
        application.withdraw()
        messagebox.showinfo("Drive Link", "Drive Link is already running or could not open its session.")
        sys.exit(1)
    DriveLink(application)
    application.mainloop()
