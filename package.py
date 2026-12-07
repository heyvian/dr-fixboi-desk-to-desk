"""Build the portable Windows x64 ZIP using pinned upstream releases."""

import hashlib
from pathlib import Path
import shutil
import tarfile
import tempfile
from urllib.request import urlretrieve
from zipfile import ZipFile

from engine import ENGINE_VERSION

PYTHON_URL = (
    "https://github.com/astral-sh/python-build-standalone/releases/download/20261124/"
    "cpython-3.13.18%2B20261124-x86_64-pc-windows-msvc-install_only_stripped.tar.gz"
)
PYTHON_SHA256 = "a455077dd29dd8637b3ab6d745fc0a210d3504a0dd6bd31195ce1e11a81ec9ae"
SYNCTHING_NAME = f"syncthing-windows-amd64-v{ENGINE_VERSION}"
SYNCTHING_URL = f"https://github.com/syncthing/syncthing/releases/download/v{ENGINE_VERSION}/{SYNCTHING_NAME}.zip"
SYNCTHING_SHA256 = "3ce7da770f546a8d02b65b2e7ee31f2a3b8b7c3f990ede045590cca4172ecfe1"
QRCODE_URL = (
    "https://files.pythonhosted.org/packages/dd/b8/d2d6d731733f51684bbf76bf34dab3b70a9148e8f2cef2bb544fccec681a/"
    "qrcode-8.2-py3-none-any.whl"
)
QRCODE_SHA256 = "16e64e0716c14960108e85d853062c9e8bba5ca8252c0b4d0231b9df4060ff4f"
SOURCE = Path(__file__).resolve().parent


def download(url, digest, path):
    if not path.exists():
        urlretrieve(url, path)
    with path.open("rb") as archive:
        if hashlib.file_digest(archive, "sha256").hexdigest() != digest:
            raise ValueError(f"Checksum mismatch for {path.name}")
    return path


def build(downloads, output):
    downloads.mkdir(parents=True, exist_ok=True)
    python = download(PYTHON_URL, PYTHON_SHA256, downloads / "python.tar.gz")
    syncthing = download(SYNCTHING_URL, SYNCTHING_SHA256, downloads / "syncthing.zip")
    qrcode = download(QRCODE_URL, QRCODE_SHA256, downloads / "qrcode.whl")
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as temporary:
        application = Path(temporary) / "Dr. FixBoi Desk to Desk"
        application.mkdir()
        with tarfile.open(python) as archive:
            archive.extractall(application, filter="data")
        site_packages = application / "python" / "Lib" / "site-packages"
        shutil.rmtree(site_packages, ignore_errors=True)
        with ZipFile(qrcode) as archive:
            for name in archive.namelist():
                if name.startswith(("qrcode/", "qrcode-8.2.dist-info/")):
                    archive.extract(name, site_packages)
        with ZipFile(syncthing) as archive:
            for name in ["syncthing.exe", "LICENSE.txt"]:
                target = "Syncthing-LICENSE.txt" if name == "LICENSE.txt" else name
                (application / target).write_bytes(archive.read(f"{SYNCTHING_NAME}/{name}"))
        for name in ["README.md", "Launch.cmd", "LiveShare.ps1", "drive_link.py", "engine.py", "mirror.py", "paths.py",
                     "remote_desktop.py", "windows_setup.py", "file_copy.py", "ConfigureRustDesk.ps1",
                     "Install Desk to Desk.cmd", "install_vian.py", "updates.py",
                     "windows_startup.py", "windows_tray.py", "recovery.py", "recovery_ui.py",
                     "RecoveryWorker.ps1", "ConfigureWake.ps1", "recovery-relay.php", "RECOVERY.md",
                     "sync_pairing.py", "receive_files.py", "PairSync.ps1", "desktop_ui.py"]:
            shutil.copyfile(SOURCE / name, application / name)
        shutil.copyfile(SOURCE / "assets" / "desk-to-desk.ico", application / "desk-to-desk.ico")
        shutil.copyfile(SOURCE / "docs" / "desk-to-desk.png", application / "desk-to-desk.png")
        for filename in ("Launch.cmd", "Install Desk to Desk.cmd"):
            launcher = application / filename
            launcher.write_bytes(launcher.read_text().replace("\n", "\r\n").encode("ascii"))
        archive_name = shutil.make_archive(str(output.with_suffix("")), "zip", application.parent, application.name)
        print(archive_name)


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--downloads", type=Path, default=SOURCE / ".downloads")
    parser.add_argument("--output", type=Path, default=SOURCE / "dist" / "Desk-to-Desk-Windows-x64.zip")
    args = parser.parse_args()
    build(args.downloads, args.output)
