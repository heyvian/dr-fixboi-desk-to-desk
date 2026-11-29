"""Exchange sync identities after both users select each other on Tailscale."""

from ipaddress import IPv4Address
import os
from queue import SimpleQueue
import socket
import threading
import time

from engine import DEVICE_ID
from remote_desktop import check_peer, tailnet_addresses, tailnet_peers
from windows_setup import read_tailnet


PAIR_PORT = 22278
PAIR_SECONDS = 120
HEADER = b"Desk to Desk pairing 1\n"
FRAME_SIZE = len(HEADER) + 64


def choices():
    status = read_tailnet()
    listed = {key: device for key, device in (status.get("Peer") or {}).items()
              if (device.get("OS") or "windows").lower() == "windows"}
    peers = tailnet_peers({**status, "Peer": listed})
    own = next(tailnet_addresses(status.get("TailscaleIPs")), None)
    if not own:
        raise ValueError("This PC does not have a Tailscale IPv4 address yet.")
    if not peers:
        raise ValueError("No other Windows PCs found. Check that both are connected to the same Tailscale network.")
    return own, peers


def write_identity(connection, device_id):
    if not DEVICE_ID.fullmatch(device_id):
        raise ValueError("The local sync engine has not supplied a device ID.")
    connection.sendall(HEADER + device_id.encode("ascii") + b"\n")


def read_identity(connection, own_id):
    frame = bytearray()
    deadline = time.monotonic() + 3
    while len(frame) < FRAME_SIZE:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError("The other PC did not finish the pairing exchange.")
        connection.settimeout(remaining)
        data = connection.recv(FRAME_SIZE - len(frame))
        if not data:
            raise ConnectionError("The other PC closed the pairing connection.")
        frame.extend(data)
    if not frame.startswith(HEADER) or not frame.endswith(b"\n"):
        raise ValueError("The selected PC did not respond with a Desk to Desk sync ID.")
    device_id = frame[len(HEADER):-1].decode("ascii", errors="replace")
    if device_id == own_id or not DEVICE_ID.fullmatch(device_id):
        raise ValueError("The selected PC supplied an invalid or duplicate sync ID.")
    return device_id


def wait_for_peer(local, peer, device_id, save, permit, cancelled, deadline):
    result = SimpleQueue()

    def enable_firewall():
        try:
            permit(local, peer, PAIR_PORT)
        except OSError as error:
            result.put(str(error))
        else:
            result.put("Windows stopped allowing the pairing connection.")

    with socket.socket() as listener:
        if os.name == "nt":
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        listener.bind((local, PAIR_PORT))
        listener.listen(4)
        listener.settimeout(.4)
        threading.Thread(target=enable_firewall, daemon=True).start()
        while not cancelled.is_set() and time.monotonic() < deadline:
            if not result.empty():
                raise OSError(result.get_nowait())
            try:
                connection, source = listener.accept()
            except TimeoutError:
                continue
            with connection:
                if source[0] != peer:
                    continue
                try:
                    peer_id = read_identity(connection, device_id)
                except (OSError, ValueError):
                    continue
                if cancelled.is_set():
                    break
                save(peer_id)
                write_identity(connection, device_id)
                return True


def connect_to_peer(local, peer, device_id, save, cancelled, deadline):
    while not cancelled.is_set() and time.monotonic() < deadline:
        try:
            with socket.create_connection((peer, PAIR_PORT), timeout=1.5, source_address=(local, 0)) as connection:
                write_identity(connection, device_id)
                peer_id = read_identity(connection, device_id)
        except OSError:
            cancelled.wait(.8)
            continue
        if not cancelled.is_set():
            save(peer_id)
            return True
        break


def pair(local, peer, device_id, save, permit, cancelled, report):
    # Refresh before opening a socket, so a stale or changed tailnet selection cannot receive an identity.
    status = read_tailnet()
    check_peer(status, peer)
    if local not in tailnet_addresses(status.get("TailscaleIPs")) or peer == local:
        raise ValueError("The Tailscale address changed. Select the other computer again.")
    deadline = time.monotonic() + PAIR_SECONDS
    if IPv4Address(local) < IPv4Address(peer):
        report("Approve the Windows firewall prompt on this PC. Select this computer on the other PC too.")
        outcome = wait_for_peer(local, peer, device_id, save, permit, cancelled, deadline)
    else:
        report("Waiting for the other PC. Open Pair a computer there and select this PC.")
        outcome = connect_to_peer(local, peer, device_id, save, cancelled, deadline)
    if outcome:
        return
    if cancelled.is_set():
        raise ValueError("Pairing cancelled.")
    raise ValueError("No pairing response. Check that both PCs selected each other and approved the Windows prompt.")
