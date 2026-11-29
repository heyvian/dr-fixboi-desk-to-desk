"""Desk to Desk's signed recovery requests and Windows background worker."""

import base64
import binascii
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import secrets
import socket
import subprocess
import sys
import time
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

CODE_PREFIX = "DTD1."
HEX_KEY = re.compile(r"[a-f0-9]{64}")
REQUEST_LIFETIME = 120
POLL_INTERVAL = 12
MAX_REPLY = 4096


def compact(value):
    return json.dumps(value, separators=(",", ":"), ensure_ascii=True)


def validate_profile(profile):
    if not isinstance(profile, dict) or profile.get("role") not in ("services", "wake"):
        raise ValueError("Choose a Desk to Desk recovery pairing code.")
    relay = profile.get("relay", "")
    token = profile.get("token", "")
    key = profile.get("key", "")
    name = profile.get("name", "")
    if not isinstance(name, str) or not name or len(name) > 100:
        raise ValueError("The pairing code needs a device name.")
    if not isinstance(relay, str) or len(relay) > 500 or not isinstance(key, str) or not HEX_KEY.fullmatch(key):
        raise ValueError("The pairing code is invalid.")
    if relay:
        endpoint = urlsplit(relay)
        if (endpoint.scheme != "https" or not endpoint.hostname or endpoint.username is not None
                or endpoint.query or endpoint.fragment or not endpoint.path or not relay.isascii()
                or re.search(r"[\s\\]", relay)):
            raise ValueError("Enter the full HTTPS address of the recovery relay.")
        if not isinstance(token, str) or not HEX_KEY.fullmatch(token):
            raise ValueError("Enter the relay's 64-character access token.")
    elif profile["role"] != "wake" or token:
        raise ValueError("Service recovery needs an HTTPS relay.")
    if profile["role"] == "wake":
        magic_packet(profile.get("mac"))
    return profile


def new_profile(role, relay, token, *, mac=None):
    data = {"role": role, "relay": relay, "token": token, "key": secrets.token_hex(32), "name": socket.gethostname()}
    if role == "wake":
        data["mac"] = mac
    return validate_profile(data)


def pairing_code(profile):
    return CODE_PREFIX + base64.urlsafe_b64encode(compact(profile).encode("utf-8")).decode("ascii").rstrip("=")


def decode_code(code):
    code = code.strip()
    if not code.startswith(CODE_PREFIX) or len(code) > 2000:
        raise ValueError("Paste the pairing code copied from Desk to Desk.")
    payload = code[len(CODE_PREFIX):]
    try:
        raw = base64.b64decode(payload + "=" * (-len(payload) % 4), altchars=b"-_", validate=True)
        data = json.loads(raw)
    except (ValueError, binascii.Error):
        raise ValueError("The pairing code could not be read.") from None
    return validate_profile(data)


def magic_packet(mac):
    if not isinstance(mac, str) or not re.fullmatch(r"[0-9A-Fa-f]{2}(?:[:-]?[0-9A-Fa-f]{2}){5}", mac):
        raise ValueError("Select a valid Ethernet MAC address.")
    address = bytes.fromhex(mac.replace(":", "").replace("-", ""))
    if not any(address) or address[0] & 1:
        raise ValueError("Select a physical Ethernet adapter with a unicast MAC address.")
    return b"\xff" * 6 + address * 16


def send_wake(mac):
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as udp:
        udp.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        udp.sendto(magic_packet(mac), ("255.255.255.255", 9))


def sign(key, value):
    body = compact(value)
    mac = hmac.digest(bytes.fromhex(key), body.encode("ascii"), "sha256").hex()
    return {"body": body, "mac": mac}


def verified(key, envelope):
    if not isinstance(envelope, dict):
        return None
    body, mac = envelope.get("body"), envelope.get("mac")
    if (not isinstance(body, str) or not body.isascii() or len(body) > 1400
            or not isinstance(mac, str) or not HEX_KEY.fullmatch(mac)):
        return None
    expected = hmac.digest(bytes.fromhex(key), body.encode("ascii"), "sha256").hex()
    if not hmac.compare_digest(mac, expected):
        return None
    try:
        value = json.loads(body)
    except ValueError:
        return None
    return value if isinstance(value, dict) else None


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def exchange(profile, kind, *, envelope=None):
    mailbox = hashlib.sha256(bytes.fromhex(profile["key"])).hexdigest()
    data = {"token": profile["token"], "mailbox": mailbox, "kind": kind}
    if envelope is not None:
        data["message"] = envelope
    request = Request(profile["relay"], compact(data).encode("ascii"),
                      {"Content-Type": "application/json", "User-Agent": "Desk-to-Desk-Recovery"})
    opener = build_opener(ProxyHandler({}), NoRedirect())
    with opener.open(request, timeout=8) as response:
        raw = response.read(MAX_REPLY + 1)
    if len(raw) > MAX_REPLY:
        raise ValueError("The recovery relay returned too much data.")
    reply = json.loads(raw)
    if not isinstance(reply, dict) or reply.get("ok") is not True:
        raise ValueError("The recovery relay did not accept the request.")
    return reply.get("message")


def submit(profile, *, check=False):
    if not profile["relay"]:
        raise ValueError("This pairing code only supports Wake-on-LAN on the local network.")
    job = {"type": "request", "role": profile["role"], "check": check,
           "id": secrets.token_hex(16), "issued": int(time.time())}
    exchange(profile, "request", envelope=sign(profile["key"], job))
    deadline = time.monotonic() + 65
    while time.monotonic() < deadline:
        result = verified(profile["key"], exchange(profile, "result"))
        if (result and result.get("type") == "result" and result.get("id") == job["id"]
                and isinstance(result.get("detail"), str)):
            return result["detail"]
        time.sleep(3)
    return "Request sent. No reply yet. Check that the home PC or wake sender is online."


def run_service(name):
    if name not in {"Tailscale", "RustDesk"}:
        raise ValueError("Unsupported service.")
    powershell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    start = (
        "$ErrorActionPreference='Stop'; "
        f"$service=Get-Service -Name '{name}'; "
        "if ($service.Status -ne 'Running') { Start-Service -InputObject $service; "
        "$service.WaitForStatus('Running', [TimeSpan]::FromSeconds(10)) }"
    )
    try:
        result = subprocess.run([str(powershell), "-NoProfile", "-NonInteractive", "-Command", start],
                                capture_output=True, timeout=25, creationflags=subprocess.CREATE_NO_WINDOW)
    except (OSError, subprocess.TimeoutExpired):
        return f"{name} did not respond"
    return f"{name} is running" if result.returncode == 0 else f"{name} could not start"


def restore_tailscale():
    service = run_service("Tailscale")
    if service != "Tailscale is running":
        return service
    executable = Path(os.environ["ProgramFiles"]) / "Tailscale/tailscale.exe"
    if not executable.is_file():
        return service

    def status():
        result = subprocess.run([str(executable), "status", "--json"], capture_output=True,
                                timeout=5, creationflags=subprocess.CREATE_NO_WINDOW)
        return json.loads(result.stdout).get("BackendState")

    try:
        state = status()
        if state == "Stopped":
            try:
                subprocess.run([str(executable), "up"], capture_output=True,
                               timeout=13, creationflags=subprocess.CREATE_NO_WINDOW)
            except subprocess.TimeoutExpired:
                pass
            state = status()
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return service
    if state == "Running":
        return "Tailscale connected"
    if state in ("NeedsLogin", "NeedsMachineAuth"):
        return "Tailscale needs sign-in or device approval"
    return "Tailscale service is running. The network connection is still unavailable"


def perform(profile):
    if profile["role"] == "wake":
        try:
            send_wake(profile["mac"])
        except OSError:
            return "Wake sender could not send a packet. Check its home network connection."
        return "Magic packet sent. Check the home PC after it has had time to boot."
    rustdesk = run_service("RustDesk")
    return f"{restore_tailscale()}. {rustdesk}."


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".new")
    temporary.write_text(compact(value), encoding="utf-8")
    temporary.replace(path)


def process_request(profile, state_path, state, envelope, *, now=None, action=perform):
    now = int(time.time()) if now is None else now
    job = verified(profile["key"], envelope)
    if not job or job.get("type") != "request" or job.get("role") != profile["role"]:
        return None
    job_id, issued = job.get("id"), job.get("issued")
    if (not isinstance(job_id, str) or not re.fullmatch(r"[a-f0-9]{32}", job_id)
            or type(issued) is not int or not -10 <= now - issued <= REQUEST_LIFETIME):
        return None
    recent = {key: entry for key, entry in state.items() if entry["issued"] + REQUEST_LIFETIME >= now}
    if job_id in recent:
        return recent[job_id].get("result")
    if len(recent) >= 64:
        return None
    recent[job_id] = {"issued": issued}
    write_json(state_path, recent)
    state.clear()
    state.update(recent)
    detail = "The paired background task replied over HTTPS." if job.get("check") is True else action(profile)
    result = sign(profile["key"], {"type": "result", "id": job_id, "detail": detail})
    state[job_id]["result"] = result
    write_json(state_path, state)
    return result


def agent(directory):
    profile = validate_profile(json.loads((directory / "pairing.json").read_text(encoding="utf-8-sig")))
    state_path = directory / "seen.json"
    try:
        state = json.loads(state_path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        state = {}
    reported = None
    while True:
        try:
            request = exchange(profile, "request")
            reply = process_request(profile, state_path, state, request)
            if reply is not None and reply != reported:
                exchange(profile, "result", envelope=reply)
                reported = reply
        except (OSError, ValueError):
            pass
        time.sleep(POLL_INTERVAL)


if __name__ == "__main__" and len(sys.argv) == 3:
    directory = Path(sys.argv[2])
    if sys.argv[1] == "--agent":
        agent(directory)
    elif sys.argv[1] == "--pair-wake-sender":
        from getpass import getpass

        profile = decode_code(getpass("Wake-on-LAN setup code: "))
        if profile["role"] != "wake" or not profile["relay"]:
            sys.exit("Use a Wake-on-LAN setup code with an HTTPS relay.")
        exchange(profile, "request")
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        if os.name != "nt":
            directory.chmod(0o700)
        write_json(directory / "pairing.json", profile)
        print("Wake sender paired.")
