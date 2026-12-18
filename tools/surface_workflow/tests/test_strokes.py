"""After build.ps1 run python -B -m unittest surface_workflow.tests.test_strokes from tools/."""
from pathlib import Path
import struct
import tempfile
import unittest
import zlib

from ..jobs import Failure, read, sha
from ..strokes import SCHEMA, execute


def png(path, width, height, bits, color, values):
    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag+data))
    header = struct.pack(">IIBBBBB", width, height, bits, color, 0, 0, 0)
    scanlines = (b"\0" + values*width)*height
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) +
                     chunk(b"IDAT", zlib.compress(scanlines)) + chunk(b"IEND", b""))
    return dict(path=str(path), sha256=sha(path))


class Strokes(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.source = png(self.root/"a.png", 9, 5, 16, 0, b"\x03\xaa")
        self.stroke = dict(id="dot", mode="add", amount=1024, points=[[0, 0]], radius=1)
        self.p = dict(schema=SCHEMA, op="paint", image="mask", source=self.source,
                      strokes=[self.stroke], undo=[])

    def invoke(self, **args):
        return execute(args, blender=None, jobs_dir=self.root)

    def test_replay_without_external_file_and_exact_undo(self):
        first = self.invoke(**self.p)
        self.assertEqual(3, first["report"]["raised"])
        Path(self.source["path"]).rename(self.root/"moved.png")
        self.invoke(**read(first["verify"]["path"]))
        self.assertEqual(first["output"]["sha256"], self.invoke(**read(first["replay"]["path"]))["output"]["sha256"])
        restored = self.invoke(schema=SCHEMA, op="undo", receipt=first["receipt"], ids=["dot"])
        self.assertEqual(self.source["sha256"], restored["output"]["sha256"])
        self.assertEqual(first["output"]["sha256"], restored["change"]["expected_sha256"])
        with self.assertRaises(Failure):
            self.invoke(schema=SCHEMA, op="undo", receipt=restored["receipt"], ids=["dot"])
        Path(first["output"]["path"]).write_bytes(b"invalid")
        with self.assertRaises(Failure):
            self.invoke(**read(first["verify"]["path"]))

    def test_reject_invalid_without_output(self):
        for changes in (dict(source=dict(self.source, sha256="0"*64)), dict(undo=["unknown"]),
                        dict(strokes=[self.stroke]*2), dict(strokes=[dict(self.stroke, points=[[9,1]])]),
                        dict(strokes=[dict(self.stroke, mode="other")]), dict(strokes=[]),
                        dict(strokes=[dict(self.stroke, radius=-1)]), dict(accept=True),
                        dict(source=png(self.root/"rgb.png", 9, 5, 8, 2, b"\x00"*3)),
                        dict(protect=png(self.root/"size.png", 8, 5, 8, 0, b"\x01")),
                        dict(protect=png(self.root/"empty.png", 9, 5, 8, 0, b"\x00"))):
            with self.subTest(changes=changes), self.assertRaises(Failure):
                self.invoke(**dict(self.p, **changes))
        self.assertFalse((self.root/"strokes").exists())

    def test_all_protected(self):
        result = self.invoke(**dict(self.p, protect=png(self.root/"guard.png", 9, 5, 16, 0, b"\x00\x01")))
        self.assertEqual(self.source["sha256"], result["output"]["sha256"])
        self.assertEqual(3, result["report"]["history"][0]["blocked"])
        self.assertNotIn("change", result)
