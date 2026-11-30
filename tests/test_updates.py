from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import updates


def release(version, repo="dr-fixboir-desk-to-desk", **asset_overrides):
    payload = b"VIAN installer for the update test"
    asset = {
        "name": updates.SETUP_NAME,
        "state": "uploaded",
        "size": len(payload),
        "digest": "sha256:" + sha256(payload).hexdigest(),
        "browser_download_url": (
            f"https://github.com/heyvian/{repo}/releases/download/v{version}/{updates.SETUP_NAME}"
        ),
    }
    asset.update(asset_overrides)
    return {"tag_name": "v" + version, "draft": False, "prerelease": True, "assets": [asset]}


class Download(BytesIO):
    def geturl(self):
        return "https://release-assets.githubusercontent.com/installer"


class ReleaseFeed(BytesIO):
    def geturl(self):
        return "https://api.github.com/repositories/1476924815/releases?per_page=30"


class UpdateTests(unittest.TestCase):
    def test_selects_newest_preview_with_an_official_installer(self):
        releases = [release("0.3.0"), release("0.3.9"), release("0.3.10"), release("v1")]
        releases += [release("0.4.0", digest=None), release("0.4.1", browser_download_url="https://example.com"),
                     dict(release("0.5.0"), draft=True)]
        self.assertEqual(updates.select_update(releases, "0.3.1").version, "0.3.10")
        self.assertIsNone(updates.select_update(releases, "0.4.1"))
        with self.assertRaisesRegex(ValueError, "download details could not be verified"):
            updates.select_update(releases, "0.3.10")

    def test_finds_a_new_release_after_the_repository_name_changes(self):
        releases = [release("0.3.7", repo="dr-fixboir-VIAN"), release("0.4.1", repo="desk-to-desk-renamed")]
        feed = ReleaseFeed(json.dumps(releases).encode())
        with patch.object(updates, "urlopen", return_value=feed) as fetch:
            update = updates.check("0.3.7")
        self.assertEqual(fetch.call_args.args[0].full_url, feed.geturl())
        self.assertEqual(update.version, "0.4.1")
        self.assertEqual(update.url, releases[1]["assets"][0]["browser_download_url"])

    def test_rejects_a_valid_github_url_for_the_wrong_release(self):
        asset_url = release("0.4.2")["assets"][0]["browser_download_url"]
        releases = [release("0.4.1", browser_download_url=asset_url)]
        with self.assertRaisesRegex(ValueError, "download details could not be verified"):
            updates.select_update(releases, "0.4.0")

    def test_validates_download_and_reuses_matching_cache(self):
        update = updates.select_update([release("0.3.2")], "0.3.1")
        payload = b"VIAN installer for the update test"
        with TemporaryDirectory() as directory, patch.object(updates, "urlopen", return_value=Download(payload)) as fetch:
            root = Path(directory)
            target = updates.download(update, root)
            self.assertEqual(target.read_bytes(), payload)
            self.assertEqual(updates.download(update, root), target)
            fetch.assert_called_once()
            updates.remove_finished_downloads(root, update.version)
            self.assertFalse(target.exists())

    def test_rejects_corrupt_payload_without_leaving_an_executable(self):
        update = updates.select_update([release("0.3.2")], "0.3.1")
        with TemporaryDirectory() as directory, patch.object(updates, "urlopen", return_value=Download(b"corrupt")):
            root = Path(directory)
            with self.assertRaisesRegex(ValueError, "published installer checksum"):
                updates.download(update, root)
            self.assertEqual(list(root.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
