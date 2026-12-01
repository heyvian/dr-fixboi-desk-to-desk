import argparse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import threading
import time
from functools import partial
from types import SimpleNamespace
from unittest.mock import patch
import xml.etree.ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from drive_link import Vian
from engine import Engine
from file_copy import copy_into, snapshot
from mirror import Mirror, drive_identity, save_job, seed
from paths import copy_label, decode_label, encode_label, mirror_path, private_unc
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
        left.pair = partial(left.pair, addresses=[address(right)])
        right.pair = partial(right.pair, addresses=[address(left)])
        left_pair = sync_pairing.Pairing(left, root / "left-pair.json", "SameName")
        right_pair = sync_pairing.Pairing(right, root / "right-pair.json", "SameName")
        right_pair.rename("Home desktop")
        left_node = {"ID": "node-left", "UserID": 51, "TailscaleIPs": ["100.64.0.1"]}
        right_node = {"ID": "node-right", "UserID": 51, "TailscaleIPs": ["100.64.0.2"]}

        def tailnet(own, peer):
            return {"BackendState": "Running", "Self": own, "TailscaleIPs": own["TailscaleIPs"],
                    "Peer": {peer["ID"]: peer}}

        connect = socket.create_connection
        with socket.socket() as listener, ThreadPoolExecutor(max_workers=1) as pool:
            listener.bind(("127.0.0.1", 0))
            listener.listen()
            listener.settimeout(5)
            loopback = listener.getsockname()

            def receive_pair():
                connection, _ = listener.accept()
                with connection:
                    right_pair.receive(connection, "100.64.0.1", right_id, "100.64.0.2")

            thread_id = threading.get_ident()
            with (
                patch.object(sync_pairing, "read_tailnet", side_effect=lambda: (
                    tailnet(left_node, right_node) if threading.get_ident() == thread_id
                    else tailnet(right_node, left_node)
                )),
                patch.object(socket, "create_connection", side_effect=lambda addr, *args, **kwargs: (
                    connect(loopback, 4) if addr[1] == sync_pairing.PAIR_PORT else connect(addr, *args, **kwargs)
                )),
            ):
                result = pool.submit(receive_pair)
                assert left_pair.pair(("100.64.0.2", "node-right", None), left_id) == right_id
                result.result(timeout=5)
        assert left_pair.authorized_devices(tailnet(left_node, right_node)) == {right_id}
        assert right_pair.authorized_devices(tailnet(right_node, left_node)) == {left_id}
        left.pair(right_id, "Ignore this new name", exist_ok=True)
        assert left.call(f"config/devices/{right_id}")["name"] == "Home desktop"
        until(lambda: left.call("system/connections")["connections"].get(right_id, {}).get("connected"))
        print("paired from the sending PC and kept existing peer settings", flush=True)
        file_name = "Model [new].3dm"
        label = encode_label("Laptop", "Projects (E)", ["Studio", file_name], True, automatic=True)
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
        right_pair.set_library(root / "library")
        dest = mirror_path(right_pair.library, parts, single)
        inbox = SimpleNamespace(
            engine=right, library=right_pair.library, pairing=right_pair, stopping=threading.Event(),
            receive_lock=threading.Lock(), receiving=False, file_operation=False, receive_errors={},
            offers={share: (left_id, label, parts, single)},
            background=lambda work, done: done(work(None), None),
        )
        inbox.receive_transfer = partial(Vian.receive_transfer, inbox)
        with patch("drive_link.windows_setup.read_tailnet", return_value=tailnet(right_node, left_node)):
            Vian.receive_same_account(inbox, right_pair.known_devices())
            assert "unavailable" in inbox.receive_errors[share]
            assert not inbox.library.exists()
            dest.mkdir(parents=True)
            (dest / "existing.txt").write_text("keep this file")
            Vian.receive_same_account(inbox, right_pair.known_devices())
        assert not inbox.receive_errors, inbox.receive_errors
        assert (dest / "existing.txt").read_text() == "keep this file"
        dest = dest.with_name(dest.name + " 2")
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
        right_reference = right_folder / "textures" / "reference.txt"
        until(lambda: right_file.exists() and right_file.read_text() == "original")
        until(lambda: right_reference.exists() and right_reference.read_text() == "reference")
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
        snapshot_label = encode_label("Laptop", "Projects (E)", ["Portfolio"], False, copy=True, automatic=True)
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
        assert copy_label(offered_label)
        parts, single = decode_label(offered_label)
        copies = root / "copies"
        copies.mkdir()
        right_pair.set_library(copies)
        inbox.library = copies
        target = mirror_path(inbox.library, parts, single, copy=True)
        inbox.offers = {snapshot_id: (left_id, offered_label, parts, single)}
        with patch("drive_link.windows_setup.read_tailnet", return_value=tailnet(right_node, left_node)):
            Vian.receive_same_account(inbox, right_pair.known_devices())
        assert not inbox.receive_errors, inbox.receive_errors
        until(lambda: (target / "Project.3dm").exists() and (target / "textures" / "asset.txt").exists())
        assert (target / "Project.3dm").read_text() == "initial snapshot"
        assert not (target / ".stignore").exists()
        (target / "Project.3dm").write_text("recipient edit")
        right.call("db/scan", "POST", folder=snapshot_id)
        assert (snapshot_stage / "Project.3dm").read_text() == "initial snapshot"
        assert (snapshot_source / "Project.3dm").read_text() == "later original edit"
        right_pair.stop_transfer(snapshot_id)
        with patch("drive_link.windows_setup.read_tailnet", return_value=tailnet(right_node, left_node)):
            Vian.receive_same_account(inbox, right_pair.known_devices())
        assert all(folder["id"] != snapshot_id for folder in right.call("config/folders"))
        left.call(f"config/folders/{snapshot_id}", "DELETE")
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
