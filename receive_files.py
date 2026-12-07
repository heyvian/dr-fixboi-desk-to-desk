"""Create a local working copy for a trusted Desk to Desk transfer."""

from file_copy import next_copy_path
from paths import copy_label, mirror_path


def receive_transfer(engine, pairing, library, share_id, peer, label, parts, single, *,
                     destination=None, automatic=False):
    if share_id in pairing.stopped_transfers():
        return
    if automatic and peer not in pairing.known_devices():
        return
    if not any(device["deviceID"] == peer for device in engine.call("config/devices")):
        return
    if any(folder["id"] == share_id for folder in engine.call("config/folders")):
        return
    copy = copy_label(label)
    if destination is None:
        if pairing.library is not None and not library.is_dir():
            raise OSError("The incoming folder is unavailable. Reconnect its drive or choose another folder.")
        base = mirror_path(library, parts, single, copy=copy)
        destination = next_copy_path(base, single, suffix=" - copy" if copy else " - sync")
    engine.share(share_id, label, destination, [peer], parts[-1] if single else None,
                 mode="receiveonly" if copy else "sendreceive", create_new=True)
