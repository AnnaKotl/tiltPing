"""Offline packaging regressions using synthetic files, without executing a build."""

import hashlib
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from desktop import distribution as dist
from desktop import sources


class DistributionChecks(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.app = self.root / "app"
        self.app.mkdir()

    def test_release_identity(self):
        self.assertIsNone(dist.revision(None)["tag"])
        with self.assertRaises(ValueError):
            dist.revision("../tag")
        commit = "a" * 40
        for ref, change in (("b" * 40, ""), (commit, " M desktop/package.py")):
            with (
                patch("subprocess.check_output", side_effect=[commit, ref, change]),
                self.assertRaises(ValueError),
            ):
                dist.revision("v1.2.3")
        with patch("subprocess.check_output", side_effect=[commit, commit, ""]):
            self.assertTrue(dist.revision("v1.2.3")["source"].endswith(commit))

    def test_embedded_private_data(self):
        for path in (
            ".env.local",
            "watch.json",
            "a.session-journal",
            "state/item",
            "searches.sqlite3",
            "id.pem",
            "user.key",
            "secrets/foo",
        ):
            file = self.app / path
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_bytes(b"fixture")
            with self.subTest(path=path), self.assertRaises(ValueError):
                dist.inventory(self.app)
            file.unlink()
        file = self.app / "_internal/certifi/cacert.pem"
        file.parent.mkdir(parents=True)
        file.write_bytes(b"fixture")
        self.assertEqual(
            list(dist.inventory(self.app)), ["_internal/certifi/cacert.pem"]
        )

    def test_escaping_link(self):
        target = self.root / "external"
        target.touch()
        try:
            (self.app / "link").symlink_to(target)
        except OSError:
            self.skipTest("Symlinks unavailable")
        with self.assertRaises(ValueError):
            dist.inventory(self.app)

    def test_wrong_architecture(self):
        file = self.app / "program"
        pe = b"MZ" + bytes(58) + (64).to_bytes(4, "little") + b"PE\0\0"
        file.write_bytes(pe + b"\x64\x86")
        dist.check_binary(file, dist.WINDOWS)
        file.write_bytes(pe + b"\x4c\x01")
        with self.assertRaises(ValueError):
            dist.check_binary(file, dist.WINDOWS)
        file.write_bytes(bytes.fromhex("cffaedfe0c000001"))
        dist.check_binary(file, dist.MAC)
        with self.assertRaises(ValueError):
            dist.check_binary(file, dist.WINDOWS)
        file.write_bytes(bytes.fromhex("cffaedfe07000001"))
        with self.assertRaises(ValueError):
            dist.check_binary(file, dist.MAC)

    def test_sources_fail_closed(self):
        file = self.root / "example.tar.gz"
        expected = hashlib.sha256(b"sample").hexdigest()
        with (
            patch.object(sources, "CACHE", self.root),
            patch.object(
                sources, "SOURCES", {"https://example.com/example.tar.gz": expected}
            ),
            patch("urllib.request.urlopen") as request,
        ):
            with self.assertRaises(ValueError):
                list(sources.archives())
            file.write_bytes(b"corrupt")
            with self.assertRaises(ValueError):
                list(sources.archives(fetch=True))
            request.assert_not_called()
            file.write_bytes(b"sample")
            self.assertEqual(list(sources.archives()), [file])

    def test_notices_required(self):
        with self.assertRaisesRegex(ValueError, "LGPL-3.0-only"):
            dist.notices(self.root, dist.revision(None), dist.WINDOWS)
        self.assertIn(
            "GNU AFFERO GENERAL PUBLIC LICENSE", (self.root / "LICENSE").read_text()
        )
        self.assertIn(
            "AGPL-3.0-only", (self.root / "NOTICE.md").read_text(encoding="utf-8")
        )
