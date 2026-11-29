"""Start a RustDesk desktop session to a peer on the current tailnet."""

from ipaddress import IPv4Address, IPv4Network
import json
import os
from pathlib import Path
import re
import subprocess

TAILNET = IPv4Network("100.64.0.0/10")
DEFAULT_PORT = 21118
RUSTDESK_DOWNLOAD = "https://github.com/rustdesk/rustdesk/releases/latest"


def desktop_target(value):
    match = re.fullmatch(r"([0-9.]+)(?::([0-9]{1,5}))?", value.strip())
    if not match:
        raise ValueError("Enter the home PC’s Tailscale IPv4 address, with an optional port.")
    address = IPv4Address(match[1])
    port = int(match[2]) if match[2] else DEFAULT_PORT
    if address not in TAILNET or not 1 <= port <= 65535:
        raise ValueError("Enter a Tailscale IPv4 address and a port between 1 and 65535.")
    return str(address), port


def installed_executable(app, name):
    for variable in ("ProgramW6432", "ProgramFiles", "ProgramFiles(x86)"):
        if directory := os.environ.get(variable):
            candidate = Path(directory) / app / name
            if candidate.is_file():
                return candidate
    return None


def check_peer(status, address):
    if status.get("BackendState") != "Running":
        raise ValueError("Connect Tailscale on this PC before starting Remote Desktop.")
    if not any(address in (peer.get("TailscaleIPs") or ()) for peer in (status.get("Peer") or {}).values()):
        raise ValueError("That address is not listed as a peer on this PC’s Tailscale network.")


def connect(executable, target):
    address, port = desktop_target(target)
    if executable is None or not executable.is_file():
        raise ValueError("Install RustDesk, or select the RustDesk executable in this tab.")
    tailscale = installed_executable("Tailscale", "tailscale.exe")
    if tailscale is None:
        raise ValueError("Install Tailscale on both PCs before connecting.")
    result = subprocess.run([str(tailscale), "status", "--json"], capture_output=True, timeout=5,
                            creationflags=subprocess.CREATE_NO_WINDOW)
    if result.returncode:
        raise ValueError("Tailscale couldn’t report its status. Check that it is connected.")
    check_peer(json.loads(result.stdout), address)
    subprocess.Popen([str(executable), "--connect", f"{address}:{port}"], cwd=executable.parent)
    return f"{address}:{port}"
