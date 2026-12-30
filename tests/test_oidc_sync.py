"""Run with python3 -B tests/test_oidc_sync.py on Linux."""
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1] / "suzunaan" / "oidc-sync"
sys.path.insert(0, str(ROOT))
import sync


class SyncTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        for key in ("SOURCE", "TARGET", "BACKUP", "READY"):
            p = patch.object(sync, key, Path(folder.name) / key)
            p.start()
            self.addCleanup(p.stop)
        sync.SOURCE.write_bytes(b"new\n")
        sync.TARGET.write_bytes(b"old longer\n")
        self.old = sync.digest(sync.TARGET.read_bytes())
        self.new = sync.digest(sync.SOURCE.read_bytes())
        os.environ["CONFIG_SHA256"] = self.new

    def test_update_and_noop(self):
        with patch.object(sync, "loaded", side_effect=[self.old, self.new, self.new]), patch("time.sleep"):
            sync.reconcile()
            self.assertEqual(sync.BACKUP.read_bytes(), b"old longer\n")
            self.assertEqual(sync.TARGET.read_bytes(), b"new\n")
            with patch.object(sync, "write_file", side_effect=AssertionError):
                sync.reconcile()

    def test_bad_input(self):
        sync.SOURCE.write_bytes(b"tampered")
        with self.assertRaises(ValueError):
            sync.reconcile()
        self.assertEqual(sync.TARGET.read_bytes(), b"old longer\n")

    def test_rollback(self):
        with patch.object(sync, "loaded", return_value=self.old), self.assertRaises(TimeoutError):
            sync.reconcile(timeout=0)
        self.assertEqual(sync.TARGET.read_bytes(), b"old longer\n")

    def test_unavailable(self):
        with patch.object(sync, "loaded", side_effect=OSError), self.assertRaises(OSError):
            sync.reconcile()
        self.assertEqual(sync.TARGET.read_bytes(), b"old longer\n")

    def test_manifest(self):
        import yaml
        ds = next(doc for doc in yaml.safe_load_all((ROOT / "sync.yaml").read_text()) if doc["kind"] == "DaemonSet")
        container = ds["spec"]["template"]["spec"]["containers"][0]
        data = (ROOT / "authentication.yaml").read_bytes()
        self.assertEqual(next(e["value"] for e in container["env"] if e["name"] == "CONFIG_SHA256"), sync.digest(data))
        conf = yaml.safe_load(data)
        self.assertEqual(conf["kind"], "AuthenticationConfiguration")
        jwt, = conf["jwt"]
        self.assertEqual(jwt["issuer"]["url"], "https://oidc.suzunaan.internal/")
        self.assertEqual(jwt["issuer"]["audiences"], ["headlamp"])
        self.assertEqual(jwt["claimMappings"], {
            "username": {"claim": "sub", "prefix": "ory:"},
            "groups": {"claim": "groups", "prefix": "ory:"}})
        sync.ssl.create_default_context(cadata=jwt["issuer"]["certificateAuthority"])


if __name__ == "__main__":
    unittest.main()
