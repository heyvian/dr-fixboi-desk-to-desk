"""Install pin-verified sync dependencies into the Mac app bundle."""

from pathlib import Path
import shutil
import sys
import tarfile
from zipfile import ZipFile

from engine import ENGINE_VERSION
from package import download, SOURCE


PYTHON_RELEASE = "20261124"
PYTHON_ASSETS = {
    "arm64": ("aarch64", "296f0903cccda15a5c9d3d8393cd2204718aeffd9b095a00f812d75c7b1c0967"),
    "x86_64": ("x86_64", "bb16e167ec9e38368118ce3e43ba2c7852fea2cdba16e1852555a8997747f78a"),
}
SYNCTHING_NAME = f"syncthing-macos-universal-v{ENGINE_VERSION}"
SYNCTHING_SHA256 = "a98fb709c79412e5586c81a1586bfb256b6e5a97b067ddf7447155bcdf6aac3f"


def package_sync(resources):
    downloads = SOURCE / ".downloads"
    downloads.mkdir(exist_ok=True)
    sync = resources / "Sync"
    sync.mkdir()
    for architecture, (vendor_arch, digest) in PYTHON_ASSETS.items():
        asset = f"cpython-3.13.18+{PYTHON_RELEASE}-{vendor_arch}-apple-darwin-install_only_stripped.tar.gz"
        url = f"https://github.com/astral-sh/python-build-standalone/releases/download/{PYTHON_RELEASE}/"
        archive = download(url + asset.replace("+", "%2B"), digest, downloads / asset)
        with tarfile.open(archive) as zipped:
            zipped.extractall(resources / "Python" / architecture, filter="data")
    asset = SYNCTHING_NAME + ".zip"
    url = f"https://github.com/syncthing/syncthing/releases/download/v{ENGINE_VERSION}/{asset}"
    with ZipFile(download(url, SYNCTHING_SHA256, downloads / asset)) as zipped:
        (sync / "syncthing").write_bytes(zipped.read(f"{SYNCTHING_NAME}/syncthing"))
        (sync / "syncthing").chmod(0o755)
        (sync / "Syncthing-LICENSE.txt").write_bytes(zipped.read(f"{SYNCTHING_NAME}/LICENSE.txt"))
    for name in ("engine.py", "file_copy.py", "mirror.py", "paths.py", "receive_files.py",
                 "remote_desktop.py", "sync_pairing.py", "windows_setup.py"):
        shutil.copyfile(SOURCE / name, sync / name)
    shutil.copyfile(SOURCE / "macos" / "sync_worker.py", sync / "sync_worker.py")


if __name__ == "__main__":
    package_sync(Path(sys.argv[1]))
