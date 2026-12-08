from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from paths import automatic_label, copy_label, decode_label, encode_label
import sync_pairing


def device_id(character):
    return "-".join([character * 7] * 8)


def node(node_id, address, **extra):
    return {"ID": node_id, "UserID": 12, "HostName": "SameName", "OS": "windows",
            "TailscaleIPs": [address], **extra}


def tailnet(own, *peers):
    return {"BackendState": "Running", "Self": own, "TailscaleIPs": own["TailscaleIPs"],
            "Peer": {peer["ID"]: peer for peer in peers}}


class SyncPairingTests(unittest.TestCase):
    def setUp(self):
        self.own = node("local", "100.64.0.1")
        self.peer = node("peer", "100.64.0.2")

    def test_only_personal_devices_owned_by_the_same_user(self):
        foreign = node("foreign", "100.64.0.3", UserID=13)
        shared = node("shared", "100.64.0.4", ShareeNode=True)
        tagged = node("tagged", "100.64.0.5", Tags=["tag:server"])
        self.assertEqual(sync_pairing.account_devices(tailnet(self.own, self.peer, foreign, shared, tagged))[2],
                         {"100.64.0.2": self.peer})
        with self.assertRaisesRegex(ValueError, "personal device"):
            sync_pairing.account_devices(tailnet(tagged, self.peer))

    def test_lookup_distinguishes_duplicate_hostnames_and_checks_selected_node(self):
        other = node("other", "100.64.0.8", OS="macOS")
        phone = node("phone", "100.64.0.9", OS="ios")
        with (
            TemporaryDirectory() as directory,
            patch.object(sync_pairing, "read_tailnet", return_value=tailnet(self.own, self.peer, other, phone)),
            patch.object(sync_pairing, "exchange", side_effect=OSError) as exchange,
        ):
            pairing = sync_pairing.Pairing(Mock(), Path(directory) / "sync.json", "My PC")
            choices = pairing.discover(device_id("A"))
            self.assertEqual({choice[:2] for choice in choices.values()},
                             {("100.64.0.2", "peer"), ("100.64.0.8", "other")})
            exchange.reset_mock()
            with self.assertRaisesRegex(ValueError, "identity changed"):
                pairing.pair(("100.64.0.2", "old-node", None), device_id("A"))
            exchange.assert_not_called()

    def test_receiving_checks_source_before_reading_and_does_not_need_a_confirmation(self):
        engine = Mock()
        with TemporaryDirectory() as directory:
            settings = Path(directory) / "sync.json"
            pairing = sync_pairing.Pairing(engine, settings, "My PC")
            pairing.rename("Studio desktop")
            request = {"protocol": sync_pairing.PROTOCOL, "action": "pair", "device": device_id("B"), "name": "Laptop"}
            status = tailnet(self.own, self.peer)
            with (
                patch.object(sync_pairing, "read_tailnet", return_value=status),
                patch.object(sync_pairing, "read_message", return_value=request) as read,
                patch.object(sync_pairing, "write_message") as write,
            ):
                ignored = Mock()
                pairing.receive(ignored, "100.64.0.9", device_id("A"), "100.64.0.1")
                read.assert_not_called()
                engine.pair.assert_not_called()
                connection = Mock()
                pairing.receive(connection, "100.64.0.2", device_id("A"), "100.64.0.1")
                engine.pair.assert_called_once_with(device_id("B"), "Laptop", exist_ok=True, update_name=False)
                self.assertEqual(write.call_args.args[1]["name"], "Studio desktop")

            reopened = sync_pairing.Pairing(engine, settings, "My PC")
            self.assertEqual(reopened.name, "Studio desktop")
            self.assertEqual(reopened.authorized_devices(status), {device_id("B")})
            self.assertFalse(reopened.authorized_devices(tailnet(self.own, dict(self.peer, ID="new-node"))))
            share = "fixboi-" + "a" * 24
            reopened.stop_transfer(share)
            self.assertIn(share, sync_pairing.Pairing(engine, settings, "My PC").stopped_transfers())

    def test_sync_library_can_be_set_and_reset_independently_of_display_name(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            pairing = sync_pairing.Pairing(Mock(), root / "sync.json", "My PC")
            self.assertIsNone(pairing.library)
            pairing.set_library(root / "projects")
            pairing.rename("Studio desktop")
            reopened = sync_pairing.Pairing(Mock(), root / "sync.json", "My PC")
            self.assertEqual(reopened.library, root / "projects")
            self.assertEqual(reopened.name, "Studio desktop")
            reopened.set_library(None)
            self.assertIsNone(reopened.library)
            self.assertEqual(reopened.name, "Studio desktop")

    def test_android_can_receive_after_pairing_from_phone_without_an_inbound_connection(self):
        phone = node("phone", "100.64.0.9", OS="android")
        status = tailnet(self.own, phone)
        engine = Mock()
        with TemporaryDirectory() as directory, patch.object(sync_pairing, "exchange") as exchange:
            pairing = sync_pairing.Pairing(engine, Path(directory) / "sync.json", "My PC", status_provider=lambda: status)
            self.assertEqual(pairing.discover(device_id("A")), {})
            pairing.trust(self.own, phone, device_id("B"), "My phone")
            target, = pairing.discover(device_id("A")).values()
            self.assertEqual(pairing.pair(target, device_id("A")), device_id("B"))
            pairing.forget(device_id("B"))
            self.assertEqual(pairing.discover(device_id("A")), {})
            with self.assertRaisesRegex(ValueError, "Pair from"):
                pairing.pair(target, device_id("A"))
            exchange.assert_not_called()

    def test_new_auto_labels_keep_older_shares_readable(self):
        for automatic in (False, True):
            for copy in (False, True):
                label = encode_label("Studio PC", "Projects (E)", ["Models"], False,
                                     copy=copy, automatic=automatic)
                self.assertEqual(copy_label(label), copy)
                self.assertEqual(automatic_label(label), automatic)
                self.assertEqual(decode_label(label), (["Studio PC", "Projects (E)", "Models"], False))


if __name__ == "__main__":
    unittest.main()
