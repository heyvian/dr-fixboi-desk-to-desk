"""Local Syncthing control plane. File traffic goes straight between Syncthing peers."""

from http.client import RemoteDisconnected
import json
import os
from pathlib import Path
import re
import secrets
import socket
import subprocess
import sys
import time
from urllib.parse import urlencode
from urllib.request import ProxyHandler, Request, build_opener
from urllib.error import HTTPError, URLError
import xml.etree.ElementTree as ET

DEVICE_ID = re.compile(r"[A-Z2-7]{7}(?:-[A-Z2-7]{7}){7}")
SHARE_ID = re.compile(r"fixboi-[0-9a-f]{24}")
PRODUCT = "Dr. FixBoi®’s Desk to Desk"
VERSION = "0.3.8"
ENGINE_VERSION = "2.1.7"
USER_ROOT = Path(os.getenv("LOCALAPPDATA", Path.home())) / "DrFixBoi" / "DriveLink"


class Engine:
    def __init__(self, root=USER_ROOT, executable=None):
        self.root = Path(root)
        self.home = self.root / "engine"
        self.executable = Path(executable) if executable else Path(__file__).with_name("syncthing.exe")
        self.opener = build_opener(ProxyHandler({}))
        self.process = None
        self.url = self.key = ""

    def start(self, isolated=False):
        self.home.mkdir(parents=True, exist_ok=True)
        config_path = self.home / "config.xml"
        flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        if not config_path.exists():
            if not self.executable.is_file():
                raise ValueError("Place syncthing.exe beside the application, or use the Windows build.")
            password = secrets.token_urlsafe(32)
            subprocess.run(
                [str(self.executable), "generate", "--home", str(self.home), "--no-port-probing",
                 "--gui-user", "drive-link", "--gui-password", "-"],
                input=password + "\n", text=True, check=True, capture_output=True, creationflags=flags,
            )
            config = ET.parse(config_path)
            with socket.socket() as connection:
                connection.bind(("127.0.0.1", 0))
                port = connection.getsockname()[1]
            config.find("gui/address").text = f"127.0.0.1:{port}"
            options = config.find("options")
            for name in ["localAnnounceEnabled", "natEnabled", "crashReportingEnabled",
                         "announceLANAddresses", "startBrowser"]:
                options.find(name).text = "false"
            options.find("urAccepted").text = "-1"
            if isolated:
                with socket.socket() as connection:
                    connection.bind(("127.0.0.1", 0))
                    listen_port = connection.getsockname()[1]
                options.find("listenAddress").text = f"tcp://127.0.0.1:{listen_port}"
                options.find("globalAnnounceEnabled").text = "false"
                options.find("relaysEnabled").text = "false"
            updated = config_path.with_suffix(".new")
            config.write(updated, encoding="utf-8")
            updated.replace(config_path)

        self.load_control_settings()
        try:
            return self.call("system/status")["myID"]
        except (OSError, ValueError):
            pass
        arguments = [str(self.executable), "serve", "--home", str(self.home), "--no-browser", "--no-upgrade"]
        if isolated:
            arguments.append("--no-restart")
        with (self.home / "launcher.log").open("ab") as log:
            self.process = subprocess.Popen(
                arguments,
                stdin=subprocess.DEVNULL, stdout=log, stderr=log,
                creationflags=flags | (subprocess.DETACHED_PROCESS if os.name == "nt" else 0),
                start_new_session=os.name != "nt",
            )
        for _ in range(50):
            try:
                return self.call("system/status")["myID"]
            except (OSError, ValueError):
                if self.process.poll() is not None:
                    break
                time.sleep(.2)
        raise ValueError(f"Syncthing could not start. See {self.home / 'launcher.log'}")

    def load_control_settings(self):
        config = ET.parse(self.home / "config.xml")
        address = config.findtext("gui/address")
        if not re.fullmatch(r"127\.0\.0\.1:[0-9]+", address or ""):
            raise ValueError("The sync engine control address must stay on 127.0.0.1.")
        self.url = f"http://{address}/rest/"
        self.key = config.findtext("gui/apikey")

    def stop(self):
        try:
            self.load_control_settings()
        except FileNotFoundError:
            return
        try:
            self.call("system/shutdown", "POST")
        except URLError as error:
            if isinstance(error.reason, ConnectionRefusedError):
                return
            if not isinstance(error.reason, TimeoutError):
                raise
        except (TimeoutError, ConnectionResetError, RemoteDisconnected):
            pass  # The request may have reached Syncthing before its listener closed.
        deadline = time.monotonic() + 45
        while time.monotonic() < deadline:
            if self.process is not None and self.process.poll() is not None:
                return
            try:
                self.call("system/ping")
            except URLError as error:
                if isinstance(error.reason, ConnectionRefusedError):
                    return
                if not isinstance(error.reason, TimeoutError):
                    raise
            except (TimeoutError, ConnectionResetError, RemoteDisconnected):
                pass  # The HTTP listener can close while Syncthing finishes shutting down.
            time.sleep(.2)
        raise OSError("The Desk to Desk sync engine did not stop.")

    def call(self, endpoint, method="GET", data=None, **query):
        request = Request(
            self.url + endpoint + ("?" + urlencode(query) if query else ""),
            data=json.dumps(data).encode() if data is not None else None,
            headers={"X-API-Key": self.key, "Content-Type": "application/json"},
            method=method,
        )
        try:
            with self.opener.open(request, timeout=2) as response:
                payload = response.read()
        except HTTPError as error:
            raise ValueError(f"Syncthing: {error.read(500).decode(errors='replace').strip()}") from error
        return json.loads(payload) if payload and payload.lstrip().startswith((b"{", b"[")) else None

    def pair(self, device_id, name, addresses=None, *, exist_ok=False, update_name=False):
        device_id = device_id.strip().upper()
        if not DEVICE_ID.fullmatch(device_id):
            raise ValueError("Copy the complete sync Device ID from Desk to Desk on the other PC.")
        existing = next((device for device in self.call("config/devices") if device["deviceID"] == device_id), None)
        if existing is not None:
            if exist_ok:
                if update_name and existing["name"] != name:
                    self.call(f"config/devices/{device_id}", "PATCH", {"name": name})
                return
            raise ValueError("This device ID is already in your list.")
        device = self.call("config/defaults/device")
        device.update(deviceID=device_id, name=name.strip(), autoAcceptFolders=False,
                      introducer=False, addresses=addresses or ["dynamic"])
        self.call(f"config/devices/{device_id}", "PUT", device)

    def share(self, share_id, label, root, peer_ids, file_name=None, *, mode="sendreceive", create_new=False):
        if not SHARE_ID.fullmatch(share_id) or not peer_ids or any(
                not DEVICE_ID.fullmatch(peer) for peer in peer_ids):
            raise ValueError("Select at least one paired PC.")
        if mode not in {"sendreceive", "sendonly", "receiveonly"}:
            raise ValueError("Unknown transfer mode.")
        root = Path(root)
        folders = self.call("config/folders")
        for folder in folders:
            other = Path(folder["path"]).resolve()
            if root == other or root in other.parents or other in root.parents:
                raise ValueError("This location overlaps a folder already registered for sync.")
        folder = self.call("config/defaults/folder")
        folder.update(
            id=share_id, label=label, path=str(root), type=mode,
            devices=[{"deviceID": peer} for peer in peer_ids],
            fsWatcherEnabled=True, fsWatcherDelayS=2, rescanIntervalS=60,
            ignorePerms=True, maxConflicts=-1,
            versioning={"type": "simple", "params": {"keep": "5"}},
        )
        root.mkdir(parents=True, exist_ok=not create_new)
        rules_written = False
        try:
            if file_name:
                # Single files get isolated roots. Keep additions to these roots out of the share.
                escaped = re.sub(r"([~*?\[\]{}])", r"~\1", file_name)
                rules = f"#escape=~\n!/{escaped}\n*\n"
                with (root / ".stignore").open("x", encoding="utf-8", newline="\n") as ignore:
                    rules_written = True
                    ignore.write(rules)
            self.call(f"config/folders/{share_id}", "PUT", folder)
        except (OSError, ValueError):
            if create_new:
                try:
                    if all(item["id"] != share_id for item in self.call("config/folders")):
                        if rules_written:
                            (root / ".stignore").unlink(missing_ok=True)
                        root.rmdir()
                except (OSError, ValueError):
                    pass
            raise


if __name__ == "__main__" and sys.argv[1:] == ["--stop"]:
    Engine().stop()
