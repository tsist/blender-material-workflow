# SPDX-License-Identifier: GPL-3.0-or-later
"""Run offline, no Blender or Rust runtime needed."""
import hashlib
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
from surface_workflow import builtin_library as lib, jobs
from surface_workflow.builtin_library import linux_snapshot


@unittest.skipUnless(sys.platform == "linux", "Linux extension")
class CatalogTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.src = self.root / "材质.blend"
        self.src.write_bytes(b"local material fixture")
        self.digest = hashlib.sha256(self.src.read_bytes()).hexdigest()

    def test_snapshot(self):
        with lib._verified(self.src, self.digest) as path:
            self.assertNotEqual(path, self.src)
            self.assertEqual(path.parent.stat().st_mode & 0o777, 0o700)
            self.assertEqual(path.stat().st_mode & 0o777, 0o400)
            self.src.write_bytes(b"source updated")
            self.assertEqual(path.read_bytes(), b"local material fixture")
        self.assertFalse(path.exists())

    def test_digest(self):
        with self.assertRaisesRegex(ValueError, "变化"), lib._verified(self.src, "0"*64):
            self.fail("Wrong digest yielded data")

    def test_local_paths(self):
        self.assertEqual(lib._root(self.root), self.root)
        self.assertEqual(lib._path(self.root, self.src.name, {".blend"}), self.src)
        with self.assertRaises(ValueError):
            lib._root(Path("relative"))

    def test_default_path(self):
        with patch.dict(os.environ, {"XDG_CONFIG_HOME": str(self.root)}, clear=True):
            self.assertEqual(lib.default_root(), self.root / "blender/5.3/datafiles/surface_workflow/builtin_library")

    def test_links(self):
        folder = self.root / "link"
        folder.symlink_to(self.root, target_is_directory=True)
        with self.assertRaises(ValueError):
            lib._root(folder)
        with self.assertRaises(OSError), lib._verified(folder / self.src.name, self.digest):
            self.fail("Indirect source accepted")

    def test_catalog_limits(self):
        index = self.root / "index.json"
        preview = self.root / "preview.png"
        for path, factory in ((index, linux_snapshot.catalog_index),
                              (preview, lambda p: linux_snapshot.thumbnail(p, 32 << 20))):
            with path.open("xb") as stream:
                stream.truncate((8 << 20) + 1)
            with self.assertRaises(ValueError), factory(path):
                self.fail("Oversized source yielded a copy")
        with self.assertRaisesRegex(ValueError, "大小上限"):
            lib.list_assets(self.root)

    def test_catalog_regular_only(self):
        for name, factory in (("index.json", linux_snapshot.catalog_index),
                              ("thumb.png", lambda p: linux_snapshot.thumbnail(p, 8 << 20))):
            path = self.root / name
            os.mkfifo(path)
            with self.assertRaises(ValueError), factory(path):
                self.fail("A FIFO is not a catalog file")
            path.unlink()
            path.symlink_to(self.src)
            with self.assertRaises(OSError), factory(path):
                self.fail("A symlink is not a direct catalog file")

    def test_published_edits_do_not_change_private_snapshot(self):
        # Model a separate content editor publishing a newer version while the
        # Blender preview owns the original; there is no racing access to the live path.
        for name, factory in (("index.json", linux_snapshot.catalog_index),
                              ("thumb.png", lambda p: linux_snapshot.thumbnail(p, 8 << 20))):
            original = self.root / name
            original.write_bytes(b"version one")
            with factory(original) as snapshot:
                newer = self.root / "new"
                newer.write_bytes(b"version two")
                newer.replace(original)
                self.assertEqual(snapshot.read_bytes(), b"version one")
            with factory(original) as fresh:
                self.assertEqual(fresh.read_bytes(), b"version two")

    def test_thumbnail_budget(self):
        preview = self.root / "thumb.png"
        preview.write_bytes(b"0123456789")
        with self.assertRaises(ValueError), linux_snapshot.thumbnail(preview, 9):
            self.fail("Cumulative preview budget exceeded")

    def test_write_no_clobber(self):
        path = self.root / "record.json"
        jobs.write(path, {"n": 1})
        with self.assertRaises(FileExistsError):
            jobs.write(path, {"n": 2})
        self.assertEqual(jobs.read(path), {"n": 1})
        jobs.write(path, {"n": 2}, replace=True)
        self.assertEqual(jobs.read(path), {"n": 2})
        self.assertEqual(list(self.root.glob("*.tmp")), [])

    def test_unsupported_offline_worker(self):
        with self.assertRaises(jobs.Failure) as refused:
            jobs.Runtime("/not/run", self.root, 1)
        self.assertEqual(refused.exception.code, "UNSUPPORTED")
        self.assertFalse((self.root / "surface").exists())


if __name__ == "__main__":
    unittest.main()
