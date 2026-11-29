"""Keep a selected original in step with its isolated single-file sync folder."""

import ctypes
import hashlib
import json
import os
from pathlib import Path
import shutil
import tempfile


def drive_identity(anchor):
    if os.name != "nt":
        return anchor
    result = ctypes.create_unicode_buffer(128)
    if not ctypes.windll.kernel32.GetVolumeNameForVolumeMountPointW(anchor, result, len(result)):
        raise ValueError("Windows could not identify this drive. Choose a local or USB drive.")
    return result.value


def find_original(job):
    original = Path(job["original"])
    if os.name != "nt":
        return original
    suffix = original.relative_to(original.anchor)
    drives = ctypes.windll.kernel32.GetLogicalDrives()
    for index in range(26):
        if drives & (1 << index):
            anchor = f"{chr(65 + index)}:\\"
            try:
                volume = drive_identity(anchor)
            except ValueError:
                continue
            if volume == job["volume"]:
                candidate = Path(anchor) / suffix
                if candidate.resolve() != candidate:
                    raise ValueError("The selected file path now traverses a link.")
                return candidate
    return None


def stamp(path):
    try:
        info = path.stat()
        return info.st_size, info.st_mtime_ns, info.st_ctime_ns, info.st_ino
    except FileNotFoundError:
        return None


def digest(path):
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def replace_copy(source, destination, source_stamp, destination_stamp):
    fd, name = tempfile.mkstemp(prefix=".syncthing.drive-link-", suffix=".tmp", dir=destination.parent)
    temp = Path(name)
    try:
        with os.fdopen(fd, "wb") as stream, source.open("rb") as original:
            shutil.copyfileobj(original, stream, length=1024 * 1024)
            stream.flush()
            os.fsync(stream.fileno())
        if stamp(source) != source_stamp or stamp(destination) != destination_stamp:
            return False
        os.replace(temp, destination)
        return True
    finally:
        temp.unlink(missing_ok=True)


def seed(original, stage):
    original_stamp = stamp(original)
    if original_stamp is None or not replace_copy(original, stage, original_stamp, None):
        raise ValueError("The file changed while it was being prepared. Try again after the save finishes.")
    return digest(stage)


def save_job(path, job):
    temp = path.with_suffix(".new")
    temp.write_text(json.dumps(job, ensure_ascii=False), encoding="utf-8")
    temp.replace(path)


class Mirror:
    def __init__(self):
        self.samples = {}
        self.hashes = {}

    def check(self, job_path):
        job = json.loads(job_path.read_text(encoding="utf-8"))
        original, staged = find_original(job), Path(job["stage"])
        if original is None or not original.exists():
            self.samples.pop(job_path, None)
            return "Waiting for original drive or file"
        if not staged.exists():
            self.samples.pop(job_path, None)
            return "Waiting for synced copy"
        stamps = (original, stamp(original), stamp(staged))
        if self.samples.get(job_path) != stamps:
            self.samples[job_path] = stamps
            return "Waiting for save to finish"
        current = []
        for path, fingerprint in ((original, stamps[1]), (staged, stamps[2])):
            cached = self.hashes.get(path)
            if cached is None or cached[0] != fingerprint:
                value = digest(path)
                if stamp(path) != fingerprint:
                    return "Waiting for save to finish"
                self.hashes[path] = (fingerprint, value)
            current.append(self.hashes[path][1])
        left, right = current
        baseline = job["baseline"]
        if left == right:
            common = left
        elif left == baseline and replace_copy(staged, original, stamps[2], stamps[1]):
            common = right
        elif right == baseline and replace_copy(original, staged, stamps[1], stamps[2]):
            common = left
        elif left != baseline and right != baseline:
            return "Conflict · both copies changed"
        else:
            return "Waiting for save to finish"
        if common != baseline:
            job["baseline"] = common
            save_job(job_path, job)
        return "Original and sync folder match"
