from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

import recovery


class RecoveryTests(unittest.TestCase):
    def test_pairing_code_and_packet(self):
        profile = recovery.new_profile("wake", "", "", mac="02-11-22-33-44-55")
        self.assertEqual(recovery.decode_code(recovery.pairing_code(profile)), profile)
        self.assertEqual(recovery.magic_packet(profile["mac"]), bytes.fromhex("ff" * 6 + "021122334455" * 16))
        with self.assertRaisesRegex(ValueError, "HTTPS"):
            recovery.new_profile("services", "http://example.com/relay.php", "a" * 64)
        with self.assertRaises(ValueError):
            recovery.magic_packet("ff:ff:ff:ff:ff:ff")

    def test_signed_requests_are_role_bound_fresh_and_single_use(self):
        profile = recovery.new_profile("services", "https://example.com/relay.php", "a" * 64)
        request = {"type": "request", "role": "services", "id": "a" * 32, "issued": 100}
        key = profile["key"]
        action = Mock(return_value="Services are running.")

        with TemporaryDirectory() as directory:
            path = Path(directory) / "state.json"
            state = {}

            def process(envelope, *, now=110):
                return recovery.process_request(profile, path, state, envelope, now=now, action=action)

            valid = recovery.sign(key, request)
            self.assertIsNone(process({**valid, "body": valid["body"].replace("services", "wake")}))
            self.assertIsNone(process(recovery.sign("c" * 64, request)))
            self.assertIsNone(process(recovery.sign(key, dict(request, role="wake"))))
            self.assertIsNone(process(valid, now=221))
            self.assertIsNone(process(valid, now=89))
            action.assert_not_called()
            self.assertFalse(path.exists())

            reply = process(valid)
            self.assertEqual(recovery.verified(key, reply)["detail"], "Services are running.")
            self.assertEqual(process(valid), reply)
            action.assert_called_once_with(profile)
            self.assertTrue(path.exists())

            check = recovery.sign(key, dict(request, check=True, id="b" * 32))
            self.assertIn("replied", recovery.verified(key, process(check))["detail"])
            action.assert_called_once_with(profile)

    def test_request_reports_only_response_for_current_request(self):
        profile = recovery.new_profile("services", "https://example.com/relay.php", "a" * 64)
        messages = {}

        def relay(config, kind, *, envelope=None):
            self.assertEqual(config, profile)
            if kind == "request":
                messages["job"] = recovery.verified(profile["key"], envelope)
                return None
            reply_id = messages["job"]["id"]
            if "old" not in messages:
                messages["old"] = True
                reply_id = "b" * 32
            return recovery.sign(profile["key"], {"type": "result", "id": reply_id, "detail": "Ready."})

        with patch.object(recovery, "exchange", side_effect=relay), patch.object(recovery.time, "sleep"):
            self.assertEqual(recovery.submit(profile, check=True), "Ready.")
        self.assertIs(messages["job"]["check"], True)


if __name__ == "__main__":
    unittest.main()
