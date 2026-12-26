"""Candidate pack tests use two private, colliding fixtures and no Blender process."""
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import Mock, patch
import uuid

from .. import builtin_library
from ..jobs import Failure, sha, write
from ..tiling import retrieval


@skipUnless(os.name == "nt", "the production workflow uses NTFS read pins")
class RetrievalTests(TestCase):
    def setUp(self):
        self.work = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.a, self.b = self.work / "A", self.work / "B"
        self.first = self.pack(self.a, b"candidate A")
        self.second = self.pack(self.b, b"candidate B")
        self.rt = Mock(root=self.work / "jobs" / "surface", timings=[])
        self.default = self.enterContext(patch.object(builtin_library, "default_root",
                                                      side_effect=AssertionError("default pack fallback")))
        self.use_asset = self.enterContext(patch.object(builtin_library, "use_asset"))

    @staticmethod
    def pack(root, blob):
        root.mkdir()
        path = root / "same.blend"
        path.write_bytes(blob)
        row = dict(id="shared", category="test", name="Shared", version="1",
                   file=path.name, material="Test", sha256=sha(path))
        stamp = write(root / "index.json", dict(schema=builtin_library.SCHEMA, items=[row]))
        return dict(source=str(path), expected_sha256=row["sha256"],
                    candidate_root=str(root), index_sha256=stamp)

    def dispatch(self, q):
        request = self.work / (uuid.uuid4().hex + ".json")
        return retrieval.execute(self.rt, dict(request=str(request), expected_sha256=write(request, q)))

    def host(self, mode, source, stamp, **kw):
        # Check that the parent still holds both read pins during *both* host invocations.
        for file in (Path(self.first["source"]), self.a / "index.json"):
            with self.assertRaises(PermissionError):
                with file.open("r+b"):
                    pass
        if mode == "tile-retrieve":
            row, _ = retrieval.append(dict(token=dict(source=source, expected=stamp), **kw), self.obj)
            receiver = Path(kw["folder"]) / "receiver.blend"
            receiver.write_bytes(b"receiver test stub")
            return dict(file=str(receiver), sha256=sha(receiver), asset=row)
        self.assertEqual("tile-check-receiver", mode)
        self.assertEqual(kw["asset"]["sha256"], self.first["expected_sha256"])
        self.assertEqual(sha(source), stamp)
        return dict(restored=True)

    def test_success_explicit_root_and_no_reuse(self):
        self.obj = object()
        self.rt.host.side_effect = self.host
        proof = self.dispatch(self.first)["result"]
        self.assertTrue(proof["cold"]["restored"])
        self.assertEqual(proof["candidate_root"], str(self.a))
        self.assertEqual(proof["index_sha256"], self.first["index_sha256"])
        self.use_asset.assert_called_once_with("shared", root=self.a, obj=self.obj, reuse=False,
                                               expected_sha256=self.first["expected_sha256"])
        self.default.assert_not_called()
        # Handles must also close on success.
        with (self.a / "index.json").open("r+b"):
            pass

    def test_same_id_wrong_root_file_index_or_material_digest(self):
        for bad in (dict(candidate_root=str(self.b), index_sha256=self.second["index_sha256"]),
                    dict(index_sha256=self.second["index_sha256"]),
                    dict(source=self.second["source"]),
                    dict(expected_sha256=self.second["expected_sha256"]),
                    dict(candidate_root=""), dict(candidate_root=None), dict(candidate_root="."),
                    dict(candidate_root=str(self.a / ".." / "A")), dict(extra=True)):
            with self.subTest(bad=bad), self.assertRaises((Failure, ValueError)):
                self.dispatch(dict(self.first, **bad))
        for k in ("candidate_root","index_sha256"):
            with self.assertRaises(Failure):
                self.dispatch({a:b for a,b in self.first.items() if a != k})
        self.rt.host.assert_not_called()

    def test_replaced_missing_or_ambiguous_item(self):
        source = Path(self.first["source"])
        source.write_bytes(b"mutated material")
        with self.assertRaises(Failure):
            self.dispatch(self.first)
        source.write_bytes(b"candidate A")
        row, = builtin_library.list_assets(self.a)
        for items in ([], [row, dict(row, id="alias")]):
            stamp = write(self.a / "index.json", dict(schema=builtin_library.SCHEMA,items=items), replace=True)
            with self.assertRaises(Failure):
                self.dispatch(dict(self.first,index_sha256=stamp))
        self.rt.host.assert_not_called()

    def test_candidate_hardlinks_and_reserved_roots(self):
        for name in ("index.json","same.blend"):
            link = self.work / name
            link.hardlink_to(self.a / name)
            with self.assertRaises(Failure):
                self.dispatch(self.first)
            link.unlink()
        with patch.dict(os.environ, {"SURFACE_BUILTIN_LIBRARY": str(self.a)}), self.assertRaises(Failure):
            self.dispatch(self.first)
        self.rt.root = self.a / "jobs" / "surface"
        with self.assertRaises(Failure):
            self.dispatch(self.first)
        self.rt.host.assert_not_called()

    def test_host_rejects_incomplete_binding_and_changed_index(self):
        token = dict(source=self.first["source"], expected=self.first["expected_sha256"])
        for bad in (dict(candidate_root=str(self.a)), dict(index_sha256=self.first["index_sha256"]),
                    dict(candidate_root=str(self.a),index_sha256=self.second["index_sha256"])):
            with self.assertRaises(Failure):
                retrieval.append(dict(token=token, **bad),object())
        self.use_asset.assert_not_called()
        self.default.assert_not_called()

    def test_foreign_index_entry_rejected_even_with_matching_index_hash(self):
        row, = builtin_library.list_assets(self.a)
        stamp = write(self.a / "index.json", dict(schema=builtin_library.SCHEMA,
                      items=[dict(row, file="../B/same.blend")]), replace=True)
        with self.assertRaises(ValueError):
            self.dispatch(dict(self.first, index_sha256=stamp))
        self.rt.host.assert_not_called()

    def test_cross_pack_host_result_fails_before_reopen_and_releases_read_pins(self):
        wrong, = builtin_library.list_assets(self.b)
        self.rt.host.return_value = dict(asset=wrong)
        with self.assertRaisesRegex(Failure, "different candidate"):
            self.dispatch(self.first)
        self.rt.host.assert_called_once()
        for path in (self.a / "index.json", self.a / "same.blend"):
            with path.open("r+b"):
                pass

    def test_legacy_default_pack(self):
        self.default.side_effect = None
        self.default.return_value = self.b
        token = dict(source=self.second["source"], expected=self.second["expected_sha256"])
        obj = object()
        retrieval.append(dict(token=token),obj)
        self.default.assert_called_once_with()
        self.use_asset.assert_called_once_with("shared", root=self.b, obj=obj, reuse=True,
                                               expected_sha256=token["expected"])
