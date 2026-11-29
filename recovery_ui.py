"""Desk to Desk controls for service recovery and Wake-on-LAN."""

import json
from pathlib import Path
import socket
import subprocess
import tempfile
import tkinter as tk
from tkinter import messagebox, simpledialog, ttk
from urllib.error import HTTPError

import recovery
import windows_setup


def ethernet_adapters():
    powershell = windows_setup.system_binary("WindowsPowerShell", "v1.0", "powershell.exe")
    source = """
Get-NetAdapter -Physical | Where-Object {
    ("$($_.MediaType)" -eq '802.3' -or $_.NdisPhysicalMedium -eq 14) -and
        "$($_.PhysicalMediaType)" -notmatch '802.11|Wireless'
} | Sort-Object @{Expression={$_.Status -ne 'Up'}}, Name |
    Select-Object Name, MacAddress, ifIndex | ConvertTo-Json -Compress
"""
    process = subprocess.run(
        [str(powershell), *windows_setup.powershell_arguments(source, ())],
        check=True, capture_output=True, timeout=12, creationflags=subprocess.CREATE_NO_WINDOW,
    )
    data = json.loads(process.stdout.decode("mbcs")) if process.stdout.strip() else []
    return data if isinstance(data, list) else [data]


def manage_task(operation, role, profile=None):
    source = Path(__file__).resolve().parent
    if operation == "install":
        if not (source / "python" / "pythonw.exe").is_file():
            raise ValueError("Use the packaged Desk to Desk build to install a background task.")
        recovery.exchange(profile, "request")
    with tempfile.TemporaryDirectory(prefix="desk-recovery-") as temporary:
        config = Path(temporary) / "pairing.json"
        if profile:
            recovery.write_json(config, profile)
        code = windows_setup.elevated_script("RecoveryWorker.ps1", [operation, role, source, config])
    if code:
        raise OSError("Windows could not change the background task. Install Tailscale and RustDesk first for service recovery.")


class RecoveryPane:
    def __init__(self, parent, app, settings):
        self.app = app
        self.settings = settings
        self.busy = False
        try:
            self.profiles = json.loads(settings.read_text(encoding="utf-8"))
            if not isinstance(self.profiles, dict):
                self.profiles = {}
        except (OSError, ValueError):
            self.profiles = {}
        self.status = tk.StringVar()
        self.paired = tk.StringVar()
        self.update_labels()

        ttk.Label(parent, text="Recovery", font=("Segoe UI Semibold", 15)).pack(anchor="w")
        ttk.Label(parent, text="Set up the home PC", font=("Segoe UI Semibold", 11),
                  padding=(0, 10, 0, 3)).pack(anchor="w")
        self.buttons = []
        self.row(parent, [
            ("Set up service recovery…", self.configure_services),
            ("Set up Wake-on-LAN…", self.configure_wake),
            ("Copy a setup code…", self.copy_saved),
            ("Show wake QR…", self.show_qr),
        ])
        self.note(parent, "Recovery starts Tailscale and RustDesk on a running PC. Wake from shutdown requires Ethernet "
                          "and firmware support. Wake over the internet also needs a sender on your home network.")
        ttk.Label(parent, text="On the laptop", font=("Segoe UI Semibold", 11),
                  padding=(0, 10, 0, 3)).pack(anchor="w")
        self.row(parent, [
            ("Pair a home PC…", self.pair),
            ("Recover home PC", lambda: self.request("services")),
            ("Wake home PC", lambda: self.request("wake")),
            ("Wake on local network", self.wake_local),
        ])
        self.row(parent, [("Test relay connection", self.check)])
        ttk.Label(parent, wraplength=700, textvariable=self.paired).pack(anchor="w", pady=(3, 0))
        ttk.Label(parent, text="On the always-on device at home", font=("Segoe UI Semibold", 11),
                  padding=(0, 10, 0, 3)).pack(anchor="w")
        self.row(parent, [
            ("Install wake sender…", self.install_sender),
            ("Remove background task…", self.remove_task),
        ])
        ttk.Label(parent, textvariable=self.status, wraplength=730, justify="left",
                  padding=(0, 12, 0, 0)).pack(anchor="w")

    @staticmethod
    def note(parent, text):
        ttk.Label(parent, text=text, wraplength=730, justify="left").pack(anchor="w", pady=(3, 0))

    def row(self, parent, commands):
        frame = ttk.Frame(parent)
        frame.pack(anchor="w", pady=(2, 0))
        for label, command in commands:
            button = ttk.Button(frame, text=label, command=command)
            button.pack(side="left", padx=(0, 6))
            self.buttons.append(button)

    def update_labels(self):
        labels = []
        for role, label in (("services", "Recovery"), ("wake", "Wake-on-LAN")):
            target = self.profiles.get("paired_" + role)
            if isinstance(target, dict):
                labels.append(f"{label} · {target.get('name', '')}")
        self.paired.set("   |   ".join(labels) or "Pair a setup code to control your home PC.")

    def remember(self, key, profile):
        values = {**self.profiles, key: profile}
        recovery.write_json(self.settings, values)
        self.profiles = values
        self.update_labels()

    def relay_details(self, *, optional=False):
        address = simpledialog.askstring("Recovery relay", (
            "Enter the relay’s HTTPS URL. Leave it blank for local-network wake only."
            if optional else "Enter the HTTPS address of your Desk to Desk recovery relay."
        ), parent=self.app.window)
        if address is None:
            return None
        address = address.strip()
        if not address and optional:
            return "", ""
        token = simpledialog.askstring("Recovery relay access token", "Enter the relay’s access token.",
                                       show="*", parent=self.app.window)
        return (address, token.strip()) if token is not None else None

    def ask_code(self, title):
        code = simpledialog.askstring(title, "Paste the setup code from your home PC.",
                                      show="*", parent=self.app.window)
        return self.app.run(lambda: recovery.decode_code(code)) if code else None

    def copy_code(self, profile):
        self.app.window.clipboard_clear()
        self.app.window.clipboard_append(recovery.pairing_code(profile))

    def choose_role(self, title):
        option = simpledialog.askstring(title, "Type recovery or wake.", parent=self.app.window)
        if option and option.strip().lower() == "recovery":
            return "services"
        if option and option.strip().lower() == "wake":
            return "wake"
        if option:
            self.status.set("Enter recovery or wake.")
        return None

    def work(self, text, action, completed=None):
        self.busy = True
        self.status.set(text)
        for button in self.buttons:
            button.state(["disabled"])

        def finish(value, error):
            self.busy = False
            for button in self.buttons:
                button.state(["!disabled"])
            if error:
                self.status.set(error)
            elif completed:
                self.app.run(lambda: completed(value))
            else:
                self.status.set(value)

        self.app.background(action, finish)

    def configure_services(self):
        if not (details := self.relay_details()):
            return
        profile = self.app.run(lambda: recovery.new_profile("services", *details))
        if profile is None or not messagebox.askyesno(
            "Set up service recovery",
            "Set Tailscale and RustDesk to start with Windows and restart after a crash? Desk to Desk will also "
            "install a background task for signed requests. Repeating setup replaces the previous service recovery code.",
            parent=self.app.window,
        ):
            return

        def finish(_):
            self.remember("host_services", profile)
            self.copy_code(profile)
            self.status.set("Recovery task installed. Paste the copied setup code on your laptop. "
                            "Enable Run unattended in Tailscale so the PC is reachable before Windows sign-in.")

        self.work("Checking relay and requesting administrator approval…",
                  lambda _: manage_task("install", "services", profile), finish)

    def configure_wake(self):
        if not (details := self.relay_details(optional=True)):
            return

        def choose(adapters):
            if not adapters:
                self.status.set("No physical Ethernet adapter found. Connect the home PC using wired Ethernet.")
                return
            adapter = adapters[0]
            if len(adapters) > 1:
                names = "\n".join(f"{i}. {item['Name']}" for i, item in enumerate(adapters, 1))
                choice = simpledialog.askinteger("Select Ethernet adapter", names, minvalue=1, maxvalue=len(adapters),
                                                 initialvalue=1, parent=self.app.window)
                if choice is None:
                    return
                adapter = adapters[choice - 1]
            profile = recovery.new_profile("wake", *details, mac=adapter["MacAddress"])
            fast = messagebox.askyesnocancel(
                "Set up Wake-on-LAN",
                f"Configure {adapter['Name']} and also turn off Windows Fast Startup for a full shutdown test?\n\n"
                "Yes turns off Fast Startup. No applies the adapter changes only. Check UEFI for wake from S5.",
                parent=self.app.window,
            )
            if fast is None:
                return

            def apply(_):
                if profile["relay"]:
                    recovery.exchange(profile, "request")
                changed = windows_setup.elevated_script("ConfigureWake.ps1", [adapter["ifIndex"], "off" if fast else "keep"])
                if changed > 7:
                    raise OSError("Windows could not apply the wake settings. Check the selected Ethernet adapter.")
                return changed

            def report(changed):
                self.remember("host_wake", profile)
                self.copy_code(profile)
                summary = ("Applied supported adapter settings." if changed & 3
                           else "Windows reported no adjustable magic-packet settings.")
                fast_status = " Fast Startup is off." if changed & 4 else ""
                next_step = (" Pair this code on your laptop and install a wake sender on an always-on device."
                             if profile["relay"] else " Pair this code on your laptop to test wake on your home network.")
                self.status.set(f"{summary}{fast_status} Code copied.{next_step} Check UEFI and test from full shutdown.")

            self.work("Requesting administrator approval for Wake-on-LAN…", apply, report)

        self.work("Finding wired Ethernet adapters…", lambda _: ethernet_adapters(), choose)

    def copy_saved(self):
        role = self.choose_role("Copy a setup code")
        if role:
            profile = self.profiles.get("host_" + role)
            if not profile:
                self.status.set("Set up this feature on the home PC first.")
                return
            self.copy_code(profile)
            self.status.set("Setup code copied. Share it only with devices you control.")

    def show_qr(self):
        profile = self.profiles.get("host_wake")
        if not profile or not profile.get("relay"):
            self.status.set("Set up Wake-on-LAN with an HTTPS relay first.")
            return
        try:
            import qrcode
        except ImportError:
            self.status.set("Use the packaged build for QR pairing, or copy the setup code.")
            return
        code = qrcode.QRCode()
        code.add_data(recovery.pairing_code(profile))
        code.make(fit=True)
        matrix = code.get_matrix()
        scale = max(2, 360 // len(matrix))
        side = scale * len(matrix)
        pixels = b"".join(
            b"".join((b"\x00" if dark else b"\xff") * 3 * scale for dark in row) * scale
            for row in matrix
        )
        dialog = tk.Toplevel(self.app.window)
        dialog.title("Pair the Android wake sender")
        dialog.transient(self.app.window)
        ttk.Label(dialog, text="Scan with Desk to Desk Wake Sender. Keep this code private.", padding=12).pack()
        dialog.qr = tk.PhotoImage(data=f"P6\n{side} {side}\n255\n".encode("ascii") + pixels,
                                  format="PPM", master=dialog)
        ttk.Label(dialog, image=dialog.qr, padding=8).pack()
        ttk.Button(dialog, text="Done", command=dialog.destroy).pack(pady=(0, 12))

    def pair(self):
        profile = self.ask_code("Pair a home PC")
        if profile:
            self.app.run(lambda: self.remember("paired_" + profile["role"], profile))
            self.status.set(f"Paired {profile['name']} for {'service recovery' if profile['role'] == 'services' else 'Wake-on-LAN'}.")

    def install_sender(self):
        profile = self.ask_code("Install a wake sender")
        if not profile:
            return
        if profile["role"] != "wake" or not profile["relay"]:
            self.status.set("Use a Wake-on-LAN setup code with an HTTPS relay.")
            return
        if profile["name"].lower() == socket.gethostname().lower():
            self.status.set("Install the sender on a device that stays on when the home PC is off.")
            return
        self.work("Checking relay and requesting administrator approval…",
                  lambda _: manage_task("install", "wake", profile),
                  lambda _: self.status.set("Wake sender installed. Leave this device online on your home network."))

    def remove_task(self):
        role = self.choose_role("Remove a background task")
        if role:
            def finish(_):
                if role == "services":
                    self.remember("host_services", None)
                self.status.set("Removed the background task. Windows service startup and recovery settings stay in effect.")

            self.work("Requesting administrator approval…", lambda _: manage_task("remove", role), finish)

    def wake_local(self):
        profile = self.profiles.get("paired_wake")
        if not profile:
            self.status.set("Pair the home PC’s Wake-on-LAN code first.")
            return
        self.work("Sending on the local network…", lambda _: recovery.perform(recovery.validate_profile(profile)))

    def check(self):
        role = self.choose_role("Test a relay connection")
        if role:
            self.request(role, check=True)

    def request(self, role, *, check=False):
        profile = self.profiles.get("paired_" + role)
        if not profile:
            self.status.set("Pair the relevant setup code from the home PC first.")
            return

        def send(_):
            try:
                return recovery.submit(recovery.validate_profile(profile), check=check)
            except HTTPError as error:
                if error.code == 403:
                    raise ValueError("The relay rejected the access token. Check the relay configuration.") from None
                raise

        self.work("Sending request and waiting for a reply…", send)
