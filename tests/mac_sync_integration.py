"""Test the packaged Mac worker with two isolated Syncthing peers."""

from functools import partial
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
from unittest.mock import patch
import xml.etree.ElementTree as ET


resources = Path(sys.argv[1]).resolve()
syncthing = Path(sys.argv[2]).resolve() if len(sys.argv) > 2 else resources / "syncthing"
sys.path.insert(0, str(resources))

from engine import Engine
from paths import decode_label, encode_label
from receive_files import receive_transfer
from sync_pairing import Pairing

try:
    from sync_worker import SyncWorker
except ModuleNotFoundError:
    # A source checkout keeps the worker in the macos directory.
    from macos.sync_worker import SyncWorker


def until(check):
    for _ in range(200):
        result = check()
        if result:
            return result
        time.sleep(.2)
    raise AssertionError("Timed out waiting for a sync operation.")


def network(own, peer):
    return {"BackendState": "Running", "Self": own, "TailscaleIPs": own["TailscaleIPs"], "Peer": {peer["ID"]: peer}}


def listen_address(engine):
    return ET.parse(engine.home / "config.xml").findtext("options/listenAddress")


with TemporaryDirectory() as temporary:
    root = Path(temporary).resolve()
    mac_node = {"ID": "mac-node", "UserID": 1, "OS": "macOS", "TailscaleIPs": ["100.64.0.1"]}
    pc_node = {"ID": "pc-node", "UserID": 1, "OS": "windows", "TailscaleIPs": ["100.64.0.2"]}
    mac = SyncWorker(root / "mac", syncthing, lambda: network(mac_node, pc_node))
    pc = Engine(root / "pc", syncthing)
    try:
        mac.device_id = mac.engine.start(isolated=True)
        pc_id = pc.start(isolated=True)
        mac.engine.pair = partial(mac.engine.pair, addresses=[listen_address(pc)])
        pc.pair = partial(pc.pair, addresses=[listen_address(mac.engine)])
        pc_pairing = Pairing(pc, root / "pc" / "pairing.json", "Tower", status_provider=lambda: network(pc_node, mac_node))
        pc_pairing.trust(pc_node, mac_node, mac.device_id, "Mac")
        library = root / "incoming"
        library.mkdir()
        mac.request({"action": "library", "path": str(library)})

        original = root / "Mac folder"
        (original / "Subfolder").mkdir(parents=True)
        (original / "Subfolder" / "project.txt").write_text("from Mac")
        with patch("sync_pairing.exchange", return_value=(pc_id, "Tower")):
            result = mac.request({"action": "share", "path": str(original), "address": "100.64.0.2", "node": "pc-node"})
        key = result["transfers"][0]["id"]
        offer = until(lambda: (pc.call("cluster/pending/folders") or {}).get(key))
        label = offer["offeredBy"][mac.device_id]["label"]
        path_parts, single = decode_label(label)
        assert path_parts[-1] == original.name and not single
        destination = root / "pc-files"
        receive_transfer(pc, pc_pairing, destination, key, mac.device_id, label, path_parts, single, automatic=True)
        replica = destination.joinpath(*path_parts, "Subfolder", "project.txt")
        until(lambda: replica.is_file() and replica.read_text() == "from Mac")
        replica.write_text("edited on Windows")
        pc.call("db/scan", "POST", folder=key)
        until(lambda: (original / "Subfolder" / "project.txt").read_text() == "edited on Windows")

        pc_folder = root / "pc-source"
        (pc_folder / "Subfolder").mkdir(parents=True)
        (pc_folder / "Subfolder" / "incoming.txt").write_text("from Windows")
        incoming_key = "fixboi-" + "d" * 24
        incoming_label = encode_label("Tower", "Projects (D)", ["Windows folder"], False, automatic=True)
        pc.share(incoming_key, incoming_label, pc_folder, [mac.device_id])
        until(lambda: any(row["id"] == incoming_key for row in mac.snapshot()["transfers"]))
        incoming = library / "Tower" / "Projects (D)" / "Windows folder" / "Subfolder" / "incoming.txt"
        until(lambda: incoming.is_file() and incoming.read_text() == "from Windows")
        stopped = mac.request({"action": "stop", "id": incoming_key})
        assert all(item["id"] != incoming_key for item in stopped["transfers"])
        assert incoming.read_text() == "from Windows"
        print("Mac folder offer, nested files, two-way edits, automatic Windows receipt, and stopping passed.", flush=True)
    finally:
        for engine in (mac.engine, pc):
            if engine.process and engine.process.poll() is None:
                try:
                    engine.call("system/shutdown", "POST")
                    engine.process.wait(timeout=15)
                except (OSError, ValueError, subprocess.TimeoutExpired):
                    if engine.process.poll() is None:
                        engine.process.kill()
                        engine.process.wait(timeout=5)
