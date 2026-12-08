"""Pair sync engines using the current Tailscale account and device identities."""

from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import socket
import subprocess
import threading
import time

from engine import DEVICE_ID
from paths import safe_component
from remote_desktop import tailnet_addresses
from windows_setup import read_tailnet


PAIR_PORT = 22279
PROTOCOL = "Desk to Desk sync 2"
MAX_MESSAGE = 4096


def personal_node(device):
    return (isinstance(device, dict) and isinstance(device.get("ID"), str) and bool(device["ID"])
            and type(device.get("UserID")) is int and device["UserID"] > 0
            and not any(device.get(field) for field in ("Tags", "AltSharerUserID", "ShareeNode")))


def account_devices(status):
    own = status.get("Self")
    if status.get("BackendState") != "Running" or not personal_node(own):
        raise ValueError("Sign in to Tailscale with a personal device to use same-account sync.")
    local = next(tailnet_addresses(status.get("TailscaleIPs")), None)
    if not local or local not in tailnet_addresses(own.get("TailscaleIPs")):
        raise ValueError("This PC does not have a Tailscale IPv4 address yet.")
    peers = {}
    for device in (status.get("Peer") or {}).values():
        if not personal_node(device) or device["UserID"] != own["UserID"] or device["ID"] == own["ID"]:
            continue
        if address := next(tailnet_addresses(device.get("TailscaleIPs")), None):
            if address != local:
                peers[address] = device
    return local, own, peers


def write_message(connection, data):
    message = json.dumps(data, ensure_ascii=True, separators=(",", ":")).encode("ascii")
    if len(message) >= MAX_MESSAGE:
        raise ValueError("The pairing message is too large.")
    connection.sendall(message + b"\n")


def read_message(connection):
    frame = bytearray()
    deadline = time.monotonic() + 4
    while len(frame) < MAX_MESSAGE:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError("The other PC did not finish the pairing exchange.")
        connection.settimeout(remaining)
        block = connection.recv(MAX_MESSAGE - len(frame))
        if not block:
            break
        frame.extend(block)
        if b"\n" in block:
            body, _, remainder = frame.partition(b"\n")
            if remainder:
                break
            try:
                data = json.loads(body)
            except (ValueError, RecursionError):
                break
            if isinstance(data, dict):
                return data
            break
    raise ValueError("The other PC did not send a valid Desk to Desk pairing message.")


def identity(data, own_id):
    if not isinstance(data, dict) or data.get("protocol") != PROTOCOL:
        raise ValueError("The other PC needs the current version of Desk to Desk.")
    peer_id = data.get("device")
    name = data.get("name")
    if not isinstance(peer_id, str) or not DEVICE_ID.fullmatch(peer_id) or peer_id == own_id:
        raise ValueError("The other PC supplied an invalid or duplicate sync identity.")
    if not safe_component(name) or len(name) > 64:
        raise ValueError("The other PC supplied an invalid display name.")
    return peer_id, name


def exchange(local, address, request, own_id, *, timeout=4):
    try:
        with socket.create_connection((address, PAIR_PORT), timeout=timeout, source_address=(local, 0)) as connection:
            write_message(connection, request)
            return identity(read_message(connection), own_id)
    except (OSError, ValueError) as error:
        raise OSError("The other PC did not respond. Check that the current Desk to Desk is running there "
                      "and that Tailscale sync is enabled in Setup.") from error


class Pairing:
    def __init__(self, engine, settings, hostname, *, status_provider=None):
        self.engine = engine
        self.settings = Path(settings)
        self.hostname = hostname
        self.read_status = status_provider or (lambda: read_tailnet())
        self.lock = threading.Lock()
        try:
            data = json.loads(self.settings.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            data = {}
        self.settings_data = data if isinstance(data, dict) else {}
        if not isinstance(self.settings_data.get("peers"), dict):
            self.settings_data["peers"] = {}

    @property
    def name(self):
        name = self.settings_data.get("name")
        return name if safe_component(name) and len(name) <= 64 else self.hostname

    @property
    def library(self):
        value = self.settings_data.get("library")
        if isinstance(value, str) and value:
            path = Path(value)
            if path.is_absolute():
                return path
        return None

    def set_library(self, path):
        with self.lock:
            self.save({**self.settings_data, "library": str(path) if path is not None else ""})

    def save(self, data):
        self.settings.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.settings.with_suffix(".new")
        temporary.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        temporary.replace(self.settings)
        self.settings_data = data

    def rename(self, name):
        name = name.strip()
        if name and (not safe_component(name) or len(name) > 64):
            raise ValueError("Use up to 64 characters valid in a Windows folder name.")
        with self.lock:
            self.save({**self.settings_data, "name": name})

    def trust(self, own, peer, device_id, name):
        with self.lock:
            known = self.settings_data["peers"]
            binding = {"local": own["ID"], "user": own["UserID"], "device": device_id}
            previous = known.get(peer["ID"])
            self.engine.pair(device_id, name, exist_ok=True, update_name=binding == previous)
            if binding != previous:
                self.save({**self.settings_data, "peers": {**known, peer["ID"]: binding}})

    def forget(self, device_id):
        with self.lock:
            self.engine.call(f"config/devices/{device_id}", "DELETE")
            known = {node: binding for node, binding in self.settings_data["peers"].items()
                     if isinstance(binding, dict) and binding.get("device") != device_id}
            self.save({**self.settings_data, "peers": known})

    def known_devices(self):
        return {item.get("device") for item in self.settings_data["peers"].values() if isinstance(item, dict)}

    def stopped_transfers(self):
        stopped = self.settings_data.get("stopped", [])
        return {item for item in stopped if isinstance(item, str)} if isinstance(stopped, list) else set()

    def stop_transfer(self, share_id):
        with self.lock:
            stopped = self.stopped_transfers() | {share_id}
            self.save({**self.settings_data, "stopped": sorted(stopped)})
            self.engine.call(f"config/folders/{share_id}", "DELETE")

    def authorized_devices(self, status):
        _, own, peers = account_devices(status)
        known = self.settings_data["peers"]
        return {binding["device"] for peer in peers.values() if isinstance(binding := known.get(peer["ID"]), dict)
                and binding.get("local") == own["ID"] and binding.get("user") == own["UserID"]
                and isinstance(binding.get("device"), str)}

    def discover(self, own_id, *, status=None):
        local, own, peers = account_devices(self.read_status() if status is None else status)

        def mobile_binding(peer):
            binding = self.settings_data["peers"].get(peer["ID"])
            return (isinstance(binding, dict) and binding.get("local") == own["ID"]
                    and binding.get("user") == own["UserID"] and DEVICE_ID.fullmatch(binding.get("device") or ""))

        def probe(item):
            address, peer = item
            name = peer.get("HostName") or address
            remembered = self.settings_data["peers"].get(peer["ID"])
            peer_id = remembered.get("device") if isinstance(remembered, dict) else None
            if peer.get("Online") is not False and (peer.get("OS") or "").lower() != "android":
                try:
                    peer_id, name = exchange(local, address, {"protocol": PROTOCOL, "action": "identify"},
                                             own_id, timeout=.6)
                except OSError:
                    pass
            return f"{name}  ·  {address}", (address, peer["ID"], peer_id)

        devices = [(address, peer) for address, peer in peers.items()
                   if (peer.get("OS") or "windows").lower() in {"windows", "macos", "darwin"}
                   or ((peer.get("OS") or "").lower() == "android" and mobile_binding(peer))]
        with ThreadPoolExecutor(max_workers=8) as workers:
            result = list(workers.map(probe, devices))
        return dict(sorted(result, key=lambda item: item[0].casefold()))

    def pair(self, target, own_id):
        address, node, _ = target
        local, own, peers = account_devices(self.read_status())
        peer = peers.get(address)
        if not peer or peer["ID"] != node:
            raise ValueError("The selected PC’s Tailscale identity changed. Refresh the computer list.")
        if (peer.get("OS") or "").lower() == "android":
            binding = self.settings_data["peers"].get(node)
            if (not isinstance(binding, dict) or binding.get("local") != own["ID"]
                    or binding.get("user") != own["UserID"]
                    or not DEVICE_ID.fullmatch(binding.get("device") or "") or binding["device"] != target[2]):
                raise ValueError("Pair from Desk to Desk on the Android device first.")
            self.engine.pair(binding["device"], peer.get("HostName") or address, exist_ok=True)
            return binding["device"]
        device_id, name = exchange(local, address, {
            "protocol": PROTOCOL, "action": "pair", "device": own_id, "name": self.name,
        }, own_id)
        self.trust(own, peer, device_id, name)
        return device_id

    def receive(self, connection, source, own_id, local):
        current, own, peers = account_devices(self.read_status())
        if current != local or source not in peers:
            return
        request = read_message(connection)
        if request.get("protocol") != PROTOCOL:
            return
        action = request.get("action")
        if action == "pair":
            device_id, name = identity(request, own_id)
            self.trust(own, peers[source], device_id, name)
        elif action != "identify":
            return
        write_message(connection, {"protocol": PROTOCOL, "device": own_id, "name": self.name})

    def serve(self, own_id, stopping):
        while not stopping.is_set():
            try:
                local, _, _ = account_devices(self.read_status())
                with socket.socket() as listener:
                    if os.name == "nt":
                        listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
                    listener.bind((local, PAIR_PORT))
                    listener.listen(8)
                    listener.settimeout(.6)
                    refresh = time.monotonic() + 15
                    while not stopping.is_set():
                        if time.monotonic() >= refresh:
                            current, _, _ = account_devices(self.read_status())
                            if current != local:
                                break
                            refresh = time.monotonic() + 15
                        try:
                            connection, source = listener.accept()
                        except TimeoutError:
                            continue
                        with connection:
                            try:
                                self.receive(connection, source[0], own_id, local)
                            except (OSError, ValueError, KeyError, subprocess.SubprocessError):
                                pass
            except (OSError, ValueError, KeyError, subprocess.SubprocessError):
                stopping.wait(5)
