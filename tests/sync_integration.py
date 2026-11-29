import argparse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import threading
import time
from unittest.mock import patch
import xml.etree.ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from engine import Engine
from file_copy import copy_into, snapshot
from mirror import Mirror, drive_identity, save_job, seed
from paths import decode_label, encode_label, mirror_path, private_unc
import sync_pairing

def until(check):
    for _ in range(150):
        value = check()
        if value:
            return value
        time.sleep(.2)
    raise AssertionError('condition timed out')

parser = argparse.ArgumentParser(description="Run an isolated two-peer Syncthing integration test.")
parser.add_argument("syncthing", type=Path)
args = parser.parse_args()

with tempfile.TemporaryDirectory() as directory:
    root = Path(directory).resolve()
    executable = args.syncthing.resolve()
    left, right = (Engine(root / name, executable) for name in ["left", "right"])
    try:
        left_id = left.start(isolated=True)
        right_id = right.start(isolated=True)
        def address(engine):
            return ET.parse(engine.home / "config.xml").findtext("options/listenAddress")
        with socket.socket() as reserved:
            reserved.bind(("127.0.0.1", 0))
            port = reserved.getsockname()[1]
        ready = threading.Event()
        done = threading.Event()
        deadline = time.monotonic() + 12

        def permit(*_):
            ready.set()
            done.wait(12)

        with patch.object(sync_pairing, "PAIR_PORT", port), ThreadPoolExecutor(max_workers=1) as pool:
            listener = pool.submit(
                sync_pairing.wait_for_peer, "127.0.0.1", "127.0.0.1", right_id,
                lambda device_id: right.pair(device_id, "Laptop", [address(left)]), permit, done, deadline,
            )
            try:
                assert ready.wait(5)
                assert sync_pairing.connect_to_peer(
                    "127.0.0.1", "127.0.0.1", left_id,
                    lambda device_id: left.pair(device_id, "Home", [address(right)]), done, deadline,
                )
                assert listener.result(timeout=5)
            finally:
                done.set()
        left.pair(right_id, "Ignore this new name", exist_ok=True)
        assert left.call(f"config/devices/{right_id}")["name"] == "Home"
        until(lambda: left.call("system/connections")["connections"].get(right_id, {}).get("connected"))
        print("paired by exchanging IDs over TCP and kept existing peer settings", flush=True)
        file_name = "Model [new].3dm"
        label = encode_label("Laptop", "Projects (E)", ["Studio", file_name], True)
        source = root / "source"
        source.mkdir()
        original = source / file_name
        original.write_text("initial")
        stage = root / "stage"
        stage.mkdir()
        staged = stage / file_name
        baseline = seed(original, staged)
        (stage / "private.txt").write_text("should never be shared")
        share = "fixboi-" + "a" * 24
        left.share(share, label, stage, [right_id], file_name)
        invitation = until(lambda: (right.call("cluster/pending/folders") or {}).get(share))
        parts, single = decode_label(invitation["offeredBy"][left_id]["label"])
        dest = mirror_path(root / "library", parts, single)
        right.share(share, label, dest, [left_id], file_name)
        incoming = dest / file_name
        until(lambda: incoming.exists() and incoming.read_text() == "initial")
        assert not (dest / "private.txt").exists()
        print("single file transfers without its neighbor", flush=True)
        job = root / "job.json"
        save_job(job, {"original": str(original), "stage": str(staged), "baseline": baseline,
                       "volume": drive_identity(original.anchor)})
        mirror = Mirror()
        incoming.write_text("home pc save")
        until(lambda: staged.read_text() == "home pc save")
        assert mirror.check(job) == "Waiting for save to finish"
        assert mirror.check(job) == "Original and sync folder match"
        assert original.read_text() == "home pc save"
        original.write_text("laptop save")
        mirror.check(job)
        mirror.check(job)
        until(lambda: incoming.read_text() == "laptop save")
        original.write_text("changed local")
        staged.write_text("changed remote")
        mirror.check(job)
        assert "Conflict" in mirror.check(job)
        assert original.read_text() == "changed local"
        assert staged.read_text() == "changed remote"
        assert private_unc(r"\\100.64.0.1\Example") == r"\\100.64.0.1\Example"
        print("two-way saves, path safety, and preserving local conflict passed", flush=True)
        folder_id = "fixboi-" + "b" * 24
        folder_label = encode_label("Laptop", "Projects (E)", ["Portfolio"], False)
        left_folder, right_folder = root / "portfolio-left", root / "portfolio-right"
        (left_folder / "textures").mkdir(parents=True)
        (left_folder / "textures" / "reference.txt").write_text("reference")
        (left_folder / "Portfolio.3dm").write_text("original")
        left.share(folder_id, folder_label, left_folder, [right_id])
        until(lambda: folder_id in (right.call("cluster/pending/folders") or {}))
        assert left.call("db/completion", folder=folder_id, device=right_id)["remoteState"] == "unknown"
        right.share(folder_id, folder_label, right_folder, [left_id])
        right_file = right_folder / "Portfolio.3dm"
        left_file = left_folder / "Portfolio.3dm"
        until(lambda: right_file.exists() and right_file.read_text() == "original")
        assert (right_folder / "textures" / "reference.txt").read_text() == "reference"
        until(lambda: left.call("db/completion", folder=folder_id, device=right_id)["remoteState"] == "valid")
        right.call(f"config/devices/{left_id}", "PATCH", {"paused": True})
        until(lambda: not left.call("system/connections")["connections"][right_id]["connected"])
        left_file.write_text("left edit")
        right_file.write_text("right edit")
        left.call("db/scan", "POST", folder=folder_id)
        right.call("db/scan", "POST", folder=folder_id)
        right.call(f"config/devices/{left_id}", "PATCH", {"paused": False})
        until(lambda: list(left_folder.glob("*.sync-conflict-*")) or list(right_folder.glob("*.sync-conflict-*")))
        assert left_file.read_text() in {"left edit", "right edit"}
        conflict_copies = list(left_folder.glob("*.sync-conflict-*")) + list(right_folder.glob("*.sync-conflict-*"))
        assert {left_file.read_text(), conflict_copies[0].read_text()} == {"left edit", "right edit"}
        print("folder structure, reconnect and simultaneous save conflict passed", flush=True)

        snapshot_id = "fixboi-" + "c" * 24
        snapshot_label = encode_label("Laptop", "Projects (E)", ["Portfolio"], False, copy=True)
        snapshot_source, snapshot_stage = root / "copy-project", root / "copy-stage"
        (snapshot_source / "textures").mkdir(parents=True)
        (snapshot_source / "textures" / "asset.txt").write_text("original texture")
        (snapshot_source / "Project.3dm").write_text("initial snapshot")
        (snapshot_source / ".stignore").write_text("local app metadata")
        snapshot(snapshot_source, snapshot_stage)
        (snapshot_source / "Project.3dm").write_text("later original edit")
        left.share(snapshot_id, snapshot_label, snapshot_stage, [right_id], mode="sendonly")
        offered = until(lambda: (right.call("cluster/pending/folders") or {}).get(snapshot_id))
        offered_label = offered["offeredBy"][left_id]["label"]
        assert offered_label.startswith("VIAN Copy ")
        parts, single = decode_label(offered_label)
        target = mirror_path(root / "copies", parts, single, copy=True)
        right.share(snapshot_id, offered_label, target, [left_id], mode="receiveonly")
        until(lambda: (target / "Project.3dm").exists() and (target / "textures" / "asset.txt").exists())
        assert (target / "Project.3dm").read_text() == "initial snapshot"
        assert not (target / ".stignore").exists()
        (target / "Project.3dm").write_text("recipient edit")
        right.call("db/scan", "POST", folder=snapshot_id)
        assert (snapshot_stage / "Project.3dm").read_text() == "initial snapshot"
        assert (snapshot_source / "Project.3dm").read_text() == "later original edit"
        left.call(f"config/folders/{snapshot_id}", "DELETE")
        right.call(f"config/folders/{snapshot_id}", "DELETE")
        assert (target / "Project.3dm").read_text() == "recipient edit"
        local = root / "local-copy"
        local.mkdir()
        saved = copy_into(target / "Project.3dm", local)
        assert saved.read_text() == "recipient edit"
        try:
            copy_into(snapshot_source / "Project.3dm", local)
        except ValueError:
            assert saved.read_text() == "recipient edit"
        else:
            raise AssertionError("Copy overwrote the destination")
        print("one-time folder copy, independent edits, finishing, and no-clobber local copies passed", flush=True)
    finally:
        for engine in (left, right):
            if engine.process and engine.process.poll() is None:
                try:
                    engine.call("system/shutdown", "POST")
                    engine.process.wait(timeout=15)
                except (OSError, ValueError, subprocess.TimeoutExpired):
                    # The assertions above already exercised peer behavior. Contain test processes
                    # even when Syncthing is still flushing its database on a busy runner.
                    if engine.process.poll() is None:
                        engine.process.kill()
                        engine.process.wait(timeout=5)
