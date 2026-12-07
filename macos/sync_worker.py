"""Run Desk to Desk's sync engine for the Mac app over private stdio."""

import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import threading
import uuid

from engine import Engine, SHARE_ID
from paths import automatic_label, copy_label, decode_label, encode_label, safe_component
from receive_files import receive_transfer
from sync_pairing import Pairing


def read_tailnet(binary):
    status = subprocess.run(
        [binary, "status", "--json"], capture_output=True, check=True, timeout=8,
        env={**os.environ, "TAILSCALE_BE_CLI": "1"},
    )
    data = json.loads(status.stdout)
    if not isinstance(data, dict):
        raise ValueError("Tailscale returned an unexpected status.")
    return data


class SyncWorker:
    def __init__(self, root, syncthing, read_status):
        self.root = root
        self.read_status = read_status
        self.default_library = Path.home() / "Desk to Desk"
        root.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.engine = Engine(root, syncthing)
        name = socket.gethostname().split(".")[0][:64]
        self.pairing = Pairing(self.engine, root / "sync-pairing.json", name if safe_component(name) else "Mac",
                               status_provider=read_status)
        self.stopping = threading.Event()

    @property
    def library(self):
        return self.pairing.library or self.default_library

    def folder(self, value):
        folder = Path(value)
        if not folder.is_absolute() or folder.resolve() != folder or not folder.is_dir():
            raise ValueError("Choose an existing folder on this Mac or an attached drive.")
        if folder == self.root or self.root in folder.parents or folder in self.root.parents:
            raise ValueError("Choose a folder outside Desk to Desk’s application files.")
        return folder

    def offer(self, folder, address, node):
        parts = folder.parts[1:]
        volume = "Mac disk"
        if parts[:1] == ("Volumes",) and len(parts) >= 2:
            volume, parts = parts[1], parts[2:]
        label = encode_label(self.pairing.name, volume, parts, False, automatic=True)
        peer = self.pairing.pair((address, node, None), self.device_id)
        self.engine.share("fixboi-" + uuid.uuid4().hex[:24], label, folder, [peer])

    def accept_pending(self):
        errors = []
        known = self.pairing.known_devices()
        stopped = self.pairing.stopped_transfers()
        candidates = []
        for share_id, offer in (self.engine.call("cluster/pending/folders") or {}).items():
            if share_id in stopped or not SHARE_ID.fullmatch(share_id):
                continue
            for device, offered in offer.get("offeredBy", {}).items():
                label = offered.get("label", "")
                if device in known and automatic_label(label):
                    candidates.append((share_id, device, label))
        if candidates:
            trusted = self.pairing.authorized_devices(self.read_status())
            for share_id, device, label in candidates:
                if device not in trusted:
                    continue
                try:
                    parts, single = decode_label(label)
                    receive_transfer(self.engine, self.pairing, self.library, share_id, device,
                                     label, parts, single, automatic=True)
                except (OSError, ValueError) as error:
                    errors.append(str(error))
        return errors

    def snapshot(self):
        try:
            errors = self.accept_pending()
        except (OSError, ValueError, subprocess.SubprocessError):
            errors = ["Waiting for Tailscale to verify incoming folders."]
        transfers = []
        connections = self.engine.call("system/connections")["connections"]
        for folder in self.engine.call("config/folders"):
            key = folder["id"]
            try:
                parts, _ = decode_label(folder["label"])
            except ValueError:
                continue
            state = self.engine.call("db/status", folder=key)
            peers = [device["deviceID"] for device in folder["devices"] if device["deviceID"] != self.device_id]
            copy = copy_label(folder["label"])
            if state.get("error"):
                detail = state["error"]
            elif state["state"] != "idle":
                detail = "Transferring" if state["state"] == "syncing" else state["state"].capitalize()
            elif copy and state.get("globalTotalItems") and not state.get("needTotalItems"):
                detail = "Copy complete"
            elif not peers or any(not connections.get(peer, {}).get("connected") for peer in peers):
                detail = "Waiting for the other computer"
            else:
                progress = [self.engine.call("db/completion", folder=key, device=peer) for peer in peers]
                if any(item.get("remoteState") in {"notSharing", "unknown"} for item in progress):
                    detail = "Waiting for the other computer to receive"
                elif state.get("needTotalItems") or any(item.get("completion", 0) < 100 for item in progress):
                    detail = "Transferring"
                else:
                    detail = "Up to date"
            transfers.append(dict(id=key, name=parts[-1], path=folder["path"], status=detail))
        return dict(library=str(self.library), transfers=transfers, notice=errors[0] if errors else "")

    def request(self, command):
        action = command["action"]
        if action == "share":
            self.offer(self.folder(command["path"]), command["address"], command["node"])
        elif action == "library":
            self.pairing.set_library(self.folder(command["path"]))
        elif action == "stop":
            key = command["id"]
            if not SHARE_ID.fullmatch(key):
                raise ValueError("Choose a Desk to Desk transfer to stop.")
            self.pairing.stop_transfer(key)
        elif action != "status":
            raise ValueError("Unknown sync action.")
        return self.snapshot()

    def serve(self):
        self.device_id = self.engine.start()
        threading.Thread(target=self.pairing.serve, args=(self.device_id, self.stopping), daemon=True).start()
        try:
            for line in sys.stdin:
                try:
                    reply = self.request(json.loads(line))
                except (OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
                    reply = {"error": str(error)}
                print(json.dumps(reply), flush=True)
        finally:
            self.stopping.set()
            self.engine.stop()


if __name__ == "__main__":
    syncthing, tailscale = sys.argv[1:]
    worker = SyncWorker(Path.home() / "Library" / "Application Support" / "Desk to Desk", syncthing,
                        lambda: read_tailnet(tailscale))
    try:
        worker.serve()
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
        print(json.dumps({"error": str(error)}), flush=True)
