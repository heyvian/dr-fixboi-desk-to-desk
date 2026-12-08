"""Install and initialize the Windows tools managed by Desk to Desk."""

import base64
import csv
import ctypes
from ctypes import wintypes
from hashlib import sha256
import json
import os
from pathlib import Path
from queue import SimpleQueue
import subprocess
import sys
import tempfile
import threading
import time
from urllib.parse import urlsplit
from urllib.request import Request, urlopen
import webbrowser

TAILSCALE_MSI = (
    "https://pkgs.tailscale.com/stable/tailscale-setup-1.104.7-amd64.msi",
    "676b5b32fdd1aeaee90d8e8f38e222635b216fbdfbf877bf01cb1d7cda330ec5",
)
RUSTDESK_MSI = (
    "https://github.com/rustdesk/rustdesk/releases/download/1.5.3/rustdesk-1.5.3-x86_64.msi",
    "27f6bfb48a93d524860dd7f4a79e349be14b6dc71295746cf132a060ba4869c8",
)


def installed_executable(app, name):
    for variable in ("ProgramW6432", "ProgramFiles", "ProgramFiles(x86)"):
        if directory := os.environ.get(variable):
            candidate = Path(directory) / app / name
            if candidate.is_file():
                return candidate
    return None


def system_binary(*parts):
    return Path(os.environ["SystemRoot"]) / "System32" / Path(*parts)


class ShellExecution(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD), ("fMask", wintypes.ULONG), ("hwnd", wintypes.HWND),
        ("lpVerb", wintypes.LPCWSTR), ("lpFile", wintypes.LPCWSTR), ("lpParameters", wintypes.LPCWSTR),
        ("lpDirectory", wintypes.LPCWSTR), ("nShow", ctypes.c_int), ("hInstApp", wintypes.HINSTANCE),
        ("lpIDList", ctypes.c_void_p), ("lpClass", wintypes.LPCWSTR), ("hkeyClass", wintypes.HKEY),
        ("dwHotKey", wintypes.DWORD), ("hIcon", wintypes.HANDLE), ("hProcess", wintypes.HANDLE),
    ]


def run_elevated(path, arguments):
    shell = ctypes.WinDLL("shell32", use_last_error=True)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    shell.ShellExecuteExW.argtypes = [ctypes.POINTER(ShellExecution)]
    shell.ShellExecuteExW.restype = wintypes.BOOL
    kernel.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    kernel.WaitForSingleObject.restype = wintypes.DWORD
    kernel.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    kernel.GetExitCodeProcess.restype = wintypes.BOOL
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    # NOCLOSEPROCESS and NOASYNC are needed for a worker thread waiting on the installer.
    info = ShellExecution(cbSize=ctypes.sizeof(ShellExecution), fMask=0x140,
                          lpVerb="runas", lpFile=str(path),
                          lpParameters=subprocess.list2cmdline(arguments), nShow=0)
    if not shell.ShellExecuteExW(ctypes.byref(info)):
        error = ctypes.get_last_error()
        if error == 1223:
            raise OSError("Windows administrator approval was cancelled.")
        raise ctypes.WinError(error)
    if not info.hProcess:
        raise OSError("Windows did not return an installer process.")
    try:
        if kernel.WaitForSingleObject(info.hProcess, 0xFFFFFFFF) != 0:
            raise ctypes.WinError(ctypes.get_last_error())
        exit_code = wintypes.DWORD()
        if not kernel.GetExitCodeProcess(info.hProcess, ctypes.byref(exit_code)):
            raise ctypes.WinError(ctypes.get_last_error())
        return exit_code.value
    finally:
        kernel.CloseHandle(info.hProcess)


def download_installer(source, destination):
    url, expected_digest = source
    digest = sha256()
    count = 0
    with urlopen(Request(url, headers={"User-Agent": "Dr-FixBoi-Desk-to-Desk"}), timeout=30) as response:
        with destination.open("xb") as target:
            while chunk := response.read(256 * 1024):
                count += len(chunk)
                if count > 150 * 1024**2:
                    raise ValueError("The installer download was larger than expected.")
                target.write(chunk)
                digest.update(chunk)
    if digest.hexdigest() != expected_digest:
        raise ValueError("The installer did not match the official release checksum.")


def install_tools(update):
    packages = [
        ("Tailscale", "tailscale.exe", TAILSCALE_MSI, ["TS_NOLAUNCH=1"]),
        ("RustDesk", "rustdesk.exe", RUSTDESK_MSI, []),
    ]
    for app, binary, source, options in packages:
        if installed_executable(app, binary):
            continue
        with tempfile.TemporaryDirectory(prefix="vian-install-") as temporary:
            installer = Path(temporary) / (app + ".msi")
            update(f"Downloading {app} from its publisher…")
            download_installer(source, installer)
            update(f"Installing {app} · approve the Windows administrator prompt")
            code = run_elevated(system_binary("msiexec.exe"),
                                ["/i", str(installer), "/qn", "/norestart", *options])
            if code in (1641, 3010):
                raise OSError(f"{app} installed. Restart Windows, then reopen Desk to Desk to continue setup.")
            if code != 0:
                raise OSError(f"{app} installer returned Windows error {code}. Reopen setup to retry.")
        if not installed_executable(app, binary):
            raise OSError(f"Desk to Desk could not find {app} after installation.")


def read_tailnet():
    binary = installed_executable("Tailscale", "tailscale.exe")
    if binary is None:
        raise ValueError("Tailscale is missing. Choose Install and connect in Setup.")
    result = subprocess.run([str(binary), "status", "--json"], capture_output=True, timeout=8,
                            creationflags=subprocess.CREATE_NO_WINDOW)
    if not result.stdout:
        raise ValueError("The Tailscale service isn’t responding. Open Tailscale from Setup, then retry.")
    try:
        status = json.loads(result.stdout)
    except ValueError as error:
        raise ValueError("Tailscale returned an unexpected status. Open Tailscale to check its connection.") from error
    if not isinstance(status, dict) or not isinstance(status.get("BackendState"), str):
        raise ValueError("Tailscale returned an unexpected status. Open Tailscale to check its connection.")
    return status


def official_login_url(line):
    for word in line.split():
        try:
            address = urlsplit(word)
        except ValueError:
            continue
        if address.scheme == "https" and address.netloc == "login.tailscale.com" and address.path.startswith("/a/"):
            return word
    return None


def tailnet_message(status):
    state = status.get("BackendState")
    if state == "NeedsMachineAuth":
        return ("Browser sign-in is complete. This PC is waiting for device approval in Tailscale. "
                "After it’s approved, choose Refresh devices.")
    if state == "NeedsLogin":
        return ("Tailscale hasn’t signed in this PC yet. Choose Sign in to Tailscale, then finish "
                "connecting this device in the browser.")
    if state == "Stopped":
        return "Tailscale is disconnected on this PC. Choose Sign in to Tailscale to reconnect."
    if state == "Starting":
        return "Tailscale is starting. If it stays here, open Tailscale to check its connection."
    return "Tailscale hasn’t connected on this PC. Open Tailscale to check its status."


def tailscale_tray_running():
    session = wintypes.DWORD()
    if not ctypes.windll.kernel32.ProcessIdToSessionId(os.getpid(), ctypes.byref(session)):
        return False
    try:
        output = subprocess.run(
            [str(system_binary("tasklist.exe")), "/FI", "IMAGENAME eq tailscale-ipn.exe",
             "/FI", f"SESSION eq {session.value}", "/FO", "CSV", "/NH"],
            capture_output=True, text=True, errors="replace", timeout=5, creationflags=subprocess.CREATE_NO_WINDOW,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return any(row and row[0].casefold() == "tailscale-ipn.exe"
               for row in csv.reader(output.stdout.splitlines()))


def open_tailscale(*, only_if_closed=False):
    tray = installed_executable("Tailscale", "tailscale-ipn.exe")
    if tray is None:
        raise ValueError("The Tailscale app is missing. Choose Install and connect in Setup.")
    if not only_if_closed or not tailscale_tray_running():
        subprocess.Popen([str(tray)], cwd=tray.parent)


def connect_tailscale(update):
    binary = installed_executable("Tailscale", "tailscale.exe")
    if binary is None:
        raise ValueError("Tailscale is missing. Choose Install and connect in Setup.")
    open_tailscale(only_if_closed=True)
    update("Checking the Tailscale connection on this PC…")
    for attempt in range(4):
        try:
            status = read_tailnet()
            break
        except (OSError, ValueError, subprocess.TimeoutExpired):
            if attempt == 3:
                raise
            time.sleep(1)
    if status["BackendState"] in {"Running", "NeedsMachineAuth"}:
        return status

    update("Connecting Tailscale on this PC…")
    with subprocess.Popen([str(binary), "up", "--timeout=3m"], stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, text=True, errors="replace",
                          creationflags=subprocess.CREATE_NO_WINDOW) as command:
        try:
            return wait_for_tailscale(command, status, update)
        finally:
            # End only the local CLI waiter. The Windows Tailscale service owns the connection.
            if command.poll() is None:
                command.terminate()


def wait_for_tailscale(command, status, update):
    urls = SimpleQueue()

    def read_login_urls():
        for line in command.stdout:
            if url := official_login_url(line):
                urls.put(url)

    threading.Thread(target=read_login_urls, daemon=True).start()
    deadline = time.monotonic() + 185
    last_url = None
    last_progress = None
    while time.monotonic() < deadline:
        state = status.get("BackendState")
        if state in {"Running", "NeedsMachineAuth"}:
            return status

        url = None
        while not urls.empty():
            url = urls.get()
        if state == "NeedsLogin":
            url = url or official_login_url(status.get("AuthURL") or "")
        if url and url != last_url:
            last_url = url
            try:
                browser_opened = webbrowser.open(url)
            except (OSError, webbrowser.Error):
                browser_opened = False
            progress = ("Finish connecting this PC in the browser · waiting for Tailscale"
                        if browser_opened else "Open Tailscale to finish signing in on this PC")
        elif state == "Starting":
            progress = "Waiting for Tailscale to finish starting on this PC…"
        else:
            progress = last_progress
        if progress != last_progress:
            update(progress)
            last_progress = progress
        if command.poll() is not None:
            # Windows can still be applying the connection after the CLI returns.
            deadline = min(deadline, time.monotonic() + 6)
        time.sleep(1)
        try:
            status = read_tailnet()
        except (OSError, ValueError, subprocess.TimeoutExpired):
            # Retain the last meaningful status through a transient service restart.
            continue
    return status


def start_rustdesk():
    binary = installed_executable("RustDesk", "rustdesk.exe")
    if binary is None:
        raise ValueError("Install RustDesk from the Setup tab first.")
    subprocess.Popen([str(binary)], cwd=binary.parent)


def powershell_arguments(source, values):
    quoted = ["'" + str(value).replace("'", "''") + "'" for value in values]
    command = "& {\n" + source + "\n} " + " ".join(quoted)
    encoded = base64.b64encode(command.encode("utf-16-le")).decode("ascii")
    return ["-NoLogo", "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded]


def elevated_script(name, values):
    script = Path(__file__).with_name(name).read_text(encoding="utf-8")
    return run_elevated(system_binary("WindowsPowerShell", "v1.0", "powershell.exe"),
                        powershell_arguments(script, values))


def elevated_script_result(name, values):
    with tempfile.TemporaryDirectory(prefix="desk-to-desk-setup-") as temporary:
        result = Path(temporary) / "result.txt"
        # Keep ownership with this Windows user, even if elevation uses a different owner.
        result.touch(exist_ok=False)
        code = elevated_script(name, [*values, result])
        return code, result.read_text(encoding="utf-8-sig").strip()


def sync_firewall_enabled(*, current=True):
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\DrFixBoi\DeskToDesk") as key:
            return winreg.QueryValueEx(key, "TailscaleSync")[0] >= (2 if current else 1)
    except OSError:
        return False


def enable_sync_firewall(*, force=False):
    if not force and sync_firewall_enabled():
        return
    engine = Path(__file__).resolve().with_name("syncthing.exe")
    if elevated_script("PairSync.ps1", ["allow", engine]):
        raise OSError("Windows could not allow Desk to Desk on the Tailscale interface. Connect Tailscale, then retry.")


if __name__ == "__main__":
    try:
        if sys.argv[1:] == ["--enable-sync"]:
            if installed_executable("Tailscale", "tailscale.exe") and read_tailnet()["BackendState"] == "Running":
                enable_sync_firewall()
        elif sys.argv[1:] == ["--disable-sync"] and sync_firewall_enabled(current=False):
            sys.exit(elevated_script("PairSync.ps1", ["remove"]))
    except (OSError, ValueError, subprocess.SubprocessError):
        sys.exit(1)
