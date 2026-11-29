import threading
import unittest
from unittest.mock import Mock, patch

import sync_pairing


def device_id(character):
    return "-".join([character * 7] * 8)


class SyncPairingTests(unittest.TestCase):
    def test_fixed_message_round_trip_and_self_id_rejection(self):
        sending = Mock()
        sync_pairing.write_identity(sending, device_id("A"))
        frame, = sending.sendall.call_args.args
        receiving = Mock()
        receiving.recv.side_effect = [frame[:7], frame[7:], frame]
        self.assertEqual(sync_pairing.read_identity(receiving, device_id("B")), device_id("A"))
        with self.assertRaisesRegex(ValueError, "duplicate sync ID"):
            sync_pairing.read_identity(receiving, device_id("A"))

    def test_revalidates_selected_peer_before_opening_network(self):
        status = {"BackendState": "Running", "TailscaleIPs": ["100.64.0.1"], "Peer": {}}
        with (
            patch.object(sync_pairing, "read_tailnet", return_value=status),
            patch.object(sync_pairing, "wait_for_peer") as listen,
        ):
            with self.assertRaisesRegex(ValueError, "not listed as a peer"):
                sync_pairing.pair("100.64.0.1", "100.64.0.2", device_id("A"),
                                  Mock(), Mock(), threading.Event(), Mock())
            listen.assert_not_called()

    def test_both_directions_use_the_same_listener(self):
        for local, peer, listens in (("100.64.0.8", "100.64.0.9", True), ("100.64.0.9", "100.64.0.8", False)):
            with (
                self.subTest(local=local),
                patch.object(sync_pairing, "read_tailnet") as read,
                patch.object(sync_pairing, "wait_for_peer", return_value=True) as listener,
                patch.object(sync_pairing, "connect_to_peer", return_value=True) as connecting,
            ):
                read.return_value = {"BackendState": "Running", "TailscaleIPs": [local],
                                     "Peer": {"selected": {"TailscaleIPs": [peer]}}}
                sync_pairing.pair(local, peer, device_id("A"), Mock(), Mock(), threading.Event(), Mock())
                self.assertEqual(listener.call_count, int(listens))
                self.assertEqual(connecting.call_count, int(not listens))
