"""Check GitHub for newer Desk to Desk installers and verify their release digests."""

from dataclasses import dataclass
from hashlib import file_digest, sha256
import json
from pathlib import Path
import re
import tempfile
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

REPOSITORY = "heyvian/dr-fixboir-desk-to-desk"
RELEASES_URL = f"https://api.github.com/repos/{REPOSITORY}/releases?per_page=30"
SETUP_NAME = "Desk-to-Desk-Windows-x64-Setup.exe"
MAX_SETUP_BYTES = 150 * 1024**2
DIGEST = re.compile(r"sha256:([a-f0-9]{64})")
VERSION_PATTERN = re.compile(r"(?P<major>0|[1-9][0-9]{0,4})\.(?P<minor>0|[1-9][0-9]{0,4})\.(?P<patch>0|[1-9][0-9]{0,4})")


@dataclass(frozen=True)
class Update:
    version: str
    url: str
    digest: str
    size: int


def version_key(version):
    match = VERSION_PATTERN.fullmatch(version)
    if match is None:
        raise ValueError(f"Invalid Desk to Desk version: {version}")
    return tuple(map(int, match.groups()))


def select_update(releases, installed_version):
    if not isinstance(releases, list):
        raise ValueError("GitHub returned an unexpected release list.")
    latest = None
    latest_key = version_key(installed_version)
    for release in releases:
        tag = release.get("tag_name", "")
        if release.get("draft") or not tag.startswith("v") or not VERSION_PATTERN.fullmatch(tag[1:]):
            continue
        version = tag[1:]
        key = version_key(version)
        if key <= latest_key:
            continue
        expected_url = f"https://github.com/{REPOSITORY}/releases/download/{tag}/{SETUP_NAME}"
        for asset in release.get("assets", []):
            if (asset.get("name") != SETUP_NAME or asset.get("state") != "uploaded"
                    or asset.get("browser_download_url") != expected_url):
                continue
            digest = DIGEST.fullmatch(asset.get("digest") or "")
            size = asset.get("size")
            if digest and type(size) is int and 0 < size <= MAX_SETUP_BYTES:
                latest = Update(version, expected_url, digest[1], size)
                latest_key = key
                break
    return latest


def check(installed_version):
    request = Request(RELEASES_URL, headers={
        "Accept": "application/vnd.github+json",
        "User-Agent": "Dr-FixBoi-Desk-to-Desk",
    })
    with urlopen(request, timeout=8) as response:
        origin = urlsplit(response.geturl())
        if origin.hostname != "api.github.com" or origin.scheme != "https":
            raise ValueError("The update check was redirected away from the GitHub API.")
        data = response.read(2 * 1024**2 + 1)
    if len(data) > 2 * 1024**2:
        raise ValueError("GitHub returned a larger release list than expected.")
    return select_update(json.loads(data), installed_version)


def download(update, directory):
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / f"Desk-to-Desk-v{update.version}-Windows-x64-Setup.exe"
    if target.is_file() and target.stat().st_size == update.size:
        with target.open("rb") as existing:
            if file_digest(existing, "sha256").hexdigest() == update.digest:
                return target
    request = Request(update.url, headers={"User-Agent": "Dr-FixBoi-Desk-to-Desk"})
    with tempfile.TemporaryDirectory(prefix="download-", dir=directory) as temporary:
        partial = Path(temporary) / SETUP_NAME
        digest = sha256()
        total = 0
        with urlopen(request, timeout=30) as response, partial.open("xb") as file:
            if urlsplit(response.geturl()).scheme != "https":
                raise ValueError("The installer download requires HTTPS.")
            while chunk := response.read(256 * 1024):
                total += len(chunk)
                if total > update.size:
                    raise ValueError("The download is larger than the published installer.")
                file.write(chunk)
                digest.update(chunk)
        if total != update.size or digest.hexdigest() != update.digest:
            raise ValueError("The download does not match GitHub’s published installer checksum.")
        partial.replace(target)
    return target


def remove_finished_downloads(directory, installed_version):
    installed = version_key(installed_version)
    for path in directory.glob("Desk-to-Desk-v*-Windows-x64-Setup.exe"):
        candidate = path.name.removeprefix("Desk-to-Desk-v").removesuffix("-Windows-x64-Setup.exe")
        if VERSION_PATTERN.fullmatch(candidate) and version_key(candidate) <= installed:
            try:
                path.unlink()
            except OSError:
                pass  # Windows may still have the setup file open while starting Desk to Desk.
