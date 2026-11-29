"""Start a RustDesk desktop session to a peer on the current tailnet."""

from ipaddress import IPv4Address, IPv4Network
import re
import subprocess

from windows_setup import installed_executable, read_tailnet

TAILNET = IPv4Network("100.64.0.0/10")
DEFAULT_PORT = 21118


def desktop_target(value):
    match = re.fullmatch(r"([0-9.]+)(?::([0-9]{1,5}))?", value.strip())
    if not match:
        raise ValueError("Enter the home PC’s Tailscale IPv4 address, with an optional port.")
    address = IPv4Address(match[1])
    port = int(match[2]) if match[2] else DEFAULT_PORT
    if address not in TAILNET or not 1 <= port <= 65535:
        raise ValueError("Enter a Tailscale IPv4 address and a port between 1 and 65535.")
    return str(address), port


def check_peer(status, address):
    if status.get("BackendState") != "Running":
        raise ValueError("Connect Tailscale on this PC before starting Remote Desktop.")
    if not any(address in (peer.get("TailscaleIPs") or ()) for peer in (status.get("Peer") or {}).values()):
        raise ValueError("That address is not listed as a peer on this PC’s Tailscale network.")


def connect(executable, target):
    address, port = desktop_target(target)
    if executable is None or not executable.is_file():
        raise ValueError("Install RustDesk, or select the RustDesk executable in this tab.")
    check_peer(read_tailnet(), address)
    subprocess.Popen([str(executable), "--connect", f"{address}:{port}"], cwd=executable.parent)
    return f"{address}:{port}"



def tailnet_addresses(items):
    for value in items or ():
        try:
            address = IPv4Address(value)
        except ValueError:
            continue
        if address in TAILNET:
            yield str(address)


def tailnet_peers(status):
    if status.get("BackendState") != "Running":
        raise ValueError("Use Install and connect in Setup to sign into Tailscale.")
    peers = {}
    for device in (status.get("Peer") or {}).values():
        if address := next(tailnet_addresses(device.get("TailscaleIPs")), None):
            name = device.get("HostName") or address
            peers[f"{name}  ·  {address}"] = address
    return dict(sorted(peers.items(), key=lambda item: item[0].casefold()))
