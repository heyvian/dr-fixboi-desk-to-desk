"""Share labels and Windows-safe mirrored paths."""

import ctypes
import json
import ntpath
from pathlib import Path
import re

PREFIX = "Drive Link "
COPY_PREFIX = "VIAN Copy "
AUTO_PREFIX = "Desk to Desk Sync "
AUTO_COPY_PREFIX = "Desk to Desk Copy "
FORBIDDEN = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
RESERVED = re.compile(r"(?:CON|PRN|AUX|NUL|COM[0-9¹²³]|LPT[0-9¹²³])(?:\..*)?$", re.I)


def safe_component(value):
    return (isinstance(value, str) and 0 < len(value) <= 255
            and not FORBIDDEN.search(value) and not value.endswith((" ", "."))
            and not RESERVED.fullmatch(value) and value not in {".", ".."}
            and not value.lower().startswith((".stfolder", ".stignore", ".stversions", ".syncthing.")))


def volume_name(path):
    drive = Path(path.anchor)
    if len(drive.anchor) != 3 or drive.anchor[1:3] != ":\\":
        raise ValueError("Select a folder or file on a local Windows drive.")
    label = ctypes.create_unicode_buffer(261)
    if ctypes.windll.kernel32.GetVolumeInformationW(str(drive), label, len(label), None, None, None, None, 0):
        name = FORBIDDEN.sub("_", label.value).strip(" .")
    else:
        name = ""
    return f"{name or 'Drive'} ({drive.anchor[0]})"


def encode_label(computer, volume, components, single, *, copy=False, automatic=False):
    parts = (computer, volume, *components)
    if len(parts) < 3 or not all(map(safe_component, parts)):
        raise ValueError("Choose a file or folder with a Windows-compatible name below the drive root.")
    if automatic:
        prefix = AUTO_COPY_PREFIX if copy else AUTO_PREFIX
    else:
        prefix = COPY_PREFIX if copy else PREFIX
    return prefix + json.dumps([*parts, single], ensure_ascii=False, separators=(",", ":"))


def copy_label(label):
    return label.startswith((COPY_PREFIX, AUTO_COPY_PREFIX))


def automatic_label(label):
    return label.startswith((AUTO_PREFIX, AUTO_COPY_PREFIX))


def decode_label(label):
    prefixes = (COPY_PREFIX, PREFIX, AUTO_PREFIX, AUTO_COPY_PREFIX)
    prefix = next((item for item in prefixes if isinstance(label, str) and label.startswith(item)), None)
    if prefix is None:
        raise ValueError("Only folders offered by Desk to Desk are supported.")
    values = json.loads(label[len(prefix):])
    if not isinstance(values, list) or len(values) < 4 or type(values[-1]) is not bool:
        raise ValueError("Invalid share label.")
    if not all(map(safe_component, values[:-1])):
        raise ValueError("This share contains an unsupported Windows path.")
    return values[:-1], values[-1]


def mirror_path(base, components, single, *, copy=False):
    # Existing parents may redirect outside the library on Windows via a junction.
    base = Path(base).resolve()
    parent = base.joinpath(*(components[:-1] if single else components))
    if single:
        parent /= components[-1] + (" - copy" if copy else " - sync")
    if parent.resolve() != parent or base not in parent.parents:
        raise ValueError("The mirrored path would leave the sync library or traverse a link.")
    return parent


def private_unc(value):
    host, tail = ntpath.splitdrive(value.strip())
    if not host.startswith("\\\\") or tail not in {"", "\\"}:
        raise ValueError("Enter a share root such as \\\\100.64.0.1\\Project.")
    parts = host[2:].split("\\")
    if len(parts) != 2 or not safe_component(parts[1]) or not re.fullmatch(r"100\.\d{1,3}\.\d{1,3}\.\d{1,3}", parts[0]):
        raise ValueError("Use the share’s Tailscale IPv4 address and name.")
    _, second, third, fourth = map(int, parts[0].split("."))
    if not 64 <= second <= 127 or max(third, fourth) > 255:
        raise ValueError("Use an address in the Tailscale IPv4 range.")
    return "\\\\" + "\\".join(parts)
