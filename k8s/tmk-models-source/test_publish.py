"""Local, synthetic staging contract tests. No network/cluster needed."""
import importlib.util
import json
import tempfile
import subprocess
import unittest
from pathlib import Path
from unittest.mock import patch

spec = importlib.util.spec_from_file_location("tmk_publish", Path(__file__).with_name("publish.py"))
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

class PublishTests(unittest.TestCase):
    def setUp(self):
        self.files = {path: path.encode() for path in mod.ALLOWED}
        self.spec = {"commit": "a" * 40, "prefix": "tools/tmk-models",
                     "files": {path: mod.digest(data) for path, data in self.files.items()}}
        self.raw = json.dumps(self.spec, sort_keys=True).encode()

    def test_idempotent_tamper_and_read_permissions(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            dst = mod.publish(self.raw, self.files, root)
            self.assertEqual(dst, mod.publish(self.raw, self.files, root))
            self.assertEqual([], list(root.glob(".stage-*")))
            for p in dst.rglob("*"):
                self.assertEqual(0o755 if p.is_dir() else 0o644, p.stat().st_mode & 0o777)
            (dst / "frontend/app.js").write_bytes(b"tampered")
            with self.assertRaises(ValueError):
                mod.publish(self.raw, self.files, root)

    def test_failure_leaves_no_release_or_tmp(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.files["frontend/app.js"] = b"incorrect bytes"
            with self.assertRaises(ValueError):
                mod.publish(self.raw, self.files, root)
            self.assertFalse(list(root.iterdir()))

    def test_no_placeholder_extra_traversal_or_missing(self):
        invalid = (
            dict(self.spec, commit="UNVERIFIED_DO_NOT_MERGE"),
            dict(self.spec, prefix="../private"),
            dict(self.spec, files={**self.spec["files"], "../../secret": "a"*64}),
            dict(self.spec, files={}),
        )
        for spec in invalid:
            with self.subTest(spec=spec), self.assertRaises(ValueError):
                mod.load_spec(json.dumps(spec).encode())

    def test_real_local_git_fetch_and_blob_identity(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo = root / "source"
            repo.mkdir()
            def git(*args):
                return subprocess.check_output(["git", "-C", str(repo), *args], stderr=subprocess.DEVNULL)
            git("init", "-q")
            for name, data in self.files.items():
                p = repo / self.spec["prefix"] / name
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_bytes(data)
            # Unrelated private-tree fixture must never enter the release.
            (repo / "not-for-runtime.txt").write_text("not staged")
            git("add", ".")
            git("-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid", "commit", "-qm", "fixture")
            self.spec["commit"] = git("rev-parse", "HEAD").decode().strip()
            work = root / "work"
            work.mkdir()
            with patch.object(mod, "REPO", str(repo)):
                actual = mod.read_blobs(work, self.spec)
            self.assertEqual(self.files, actual)
            release = root / "runtime"
            release.mkdir()
            dst = mod.publish(json.dumps(self.spec, sort_keys=True).encode(), actual, release)
            self.assertFalse((dst / "not-for-runtime.txt").exists())

    def test_fetch_rejects_wrong_commit(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(mod, "git", side_effect=[b"", b"", b"", b"b"*40]):
            with self.assertRaisesRegex(ValueError, "Fetched SHA"):
                mod.read_blobs(Path(tmp), self.spec)

    def test_fetch_rejects_symlink_git_blob(self):
        path = self.spec["prefix"] + "/" + sorted(mod.ALLOWED)[0]
        responses = [b"", b"", b"", (self.spec["commit"]+"\n").encode(),
                     ("120000 blob "+ "b"*40+"\t"+path+"\x00").encode()]
        with tempfile.TemporaryDirectory() as tmp, patch.object(mod, "git", side_effect=responses):
            with self.assertRaisesRegex(ValueError, "Not a regular"):
                mod.read_blobs(Path(tmp), self.spec)

if __name__ == "__main__":
    unittest.main()
