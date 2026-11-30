"""Stage a one-time transfer without enrolling the original in ongoing sync."""

import os
from pathlib import Path
import stat
import tempfile

from mirror import replace_copy, stamp


def snapshot(source, destination):
    def is_reparse(path):
        return bool(getattr(path.lstat(), "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)

    def copy_file(original, replica):
        if original.is_symlink() or is_reparse(original) or not original.is_file():
            raise ValueError(f"Can’t copy a linked or special file: {original}")
        before = stamp(original)
        if before is None or not replace_copy(original, replica, before, None):
            raise ValueError(f"A file changed during the copy. Save and retry: {original}")

    if source.is_symlink() or is_reparse(source):
        raise ValueError(f"Choose an ordinary file or folder: {source}")
    if not source.is_dir():
        destination.mkdir()
        copy_file(source, destination / source.name)
        return
    for folder, directories, files in os.walk(source, onerror=_walk_error, followlinks=False):
        folder = Path(folder)
        directory = destination / folder.relative_to(source)
        directory.mkdir()
        directories[:] = [name for name in directories if not _sync_metadata(name)]
        for name in directories:
            child = folder / name
            if child.is_symlink() or is_reparse(child):
                raise ValueError(f"Can’t include a linked folder in a copy: {child}")
        for name in files:
            if not _sync_metadata(name):
                copy_file(folder / name, directory / name)


def _sync_metadata(name):
    return name.casefold() in {".stfolder", ".stignore", ".stversions"} or name.casefold().startswith(".syncthing.")


def _walk_error(error):
    raise error


def next_copy_path(path, single, *, suffix=" - copy"):
    if not path.exists():
        return path
    base = path.name.removesuffix(suffix) if single else path.name
    for number in range(2, 1000):
        candidate = path.with_name(f"{base}{suffix} {number}")
        if not candidate.exists():
            return candidate
    raise ValueError("There are too many transfers at this location. Choose another destination.")


def copy_into(source, parent):
    """Publish a complete copy in the chosen folder without overwriting an existing item."""
    parent = parent.resolve(strict=True)
    original = source.resolve(strict=True)
    target = parent / source.name
    if target.exists() or original == target or original in target.parents:
        raise ValueError("Choose a different destination. Desk to Desk leaves existing files in place.")
    with tempfile.TemporaryDirectory(prefix="vian-copy-", dir=parent) as temporary:
        stage = Path(temporary) / "managed-copy"
        snapshot(source, stage)
        prepared = stage if source.is_dir() else stage / source.name
        # Windows rename refuses to overwrite an entry created while the copy was running.
        if target.exists():
            raise FileExistsError(target)
        prepared.rename(target)
    return target
