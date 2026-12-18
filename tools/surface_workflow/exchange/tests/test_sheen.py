"""Run with python -B tools/surface_workflow/exchange/tests/test_sheen.py."""
import struct
import sys
import unittest
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from surface_workflow.exchange.assembly_export import SHEEN, _codec
from surface_workflow.exchange.assembly_receive import contract
from surface_workflow.exchange.common import spec


def png(rgb, tag):
    def chunk(name, body):
        return struct.pack(">I", len(body)) + name + body + struct.pack(">I", zlib.crc32(name+body))
    size = 64
    header = struct.pack(">IIBBBBB", size, size, 16, 2 if rgb else 0, 0, 0, 0)
    pixels = bytes(size * (1 + size * (6 if rgb else 2)))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + (chunk(*tag) if tag else b"")
            + chunk(b"IDAT", zlib.compress(pixels)) + chunk(b"IEND", b""))


class Sheen(unittest.TestCase):
    def setUp(self):
        self.maps = {k: dict(path=f"t000_{k}.png", sha256="a"*64)
                     for k in contract.REQUIRED | set(SHEEN)}
        self.package = dict(schema="surface.assembly.v1", host=contract.HOST, white_sha256="b"*64,
                            author_sha256="c"*64, targets=[
                                dict(object="Cloth", slot=0, uv="Weave", resolution=64, maps=self.maps)])

    def validate(self):
        contract.validate(self.package, "b"*64)

    def test_legacy_no_sheen(self):
        self.validate()
        for role in SHEEN:
            del self.maps[role]
        self.maps["base_color"]["path"] = "old-velvet.png"
        self.validate()

    def test_incomplete(self):
        for role in SHEEN:
            desc = self.maps.pop(role)
            with self.assertRaisesRegex(ValueError, "INCOMPLETE_SHEEN"):
                self.validate()
            self.maps[role] = desc

    def test_gray_swap_and_unknown(self):
        a,b = "sheen_weight","sheen_roughness"
        self.maps[a],self.maps[b] = self.maps[b],self.maps[a]
        with self.assertRaisesRegex(ValueError, "SHEEN_ROLE_PATH"):
            self.validate()
        self.maps["sheen_extra"] = dict(path="unexpected.png", sha256="a"*64)
        with self.assertRaisesRegex(ValueError, "MAP_ROLES"):
            self.validate()
        with self.assertRaisesRegex(ValueError, "BAD_CODEC_ROLE"):
            _codec("sheen_extra")

    def test_codecs_and_profiles(self):
        self.assertEqual(set(SHEEN), contract.SHEEN)
        tag = (b"sRGB", b"\0")
        for role in SHEEN:
            tint = role == "sheen_tint"
            self.assertEqual(_codec(role), "base_color" if tint else "roughness")
            self.assertEqual(spec(role)["space"], "sRGB" if tint else "Non-Color")
            self.assertEqual(spec(role)["components"], "RGB" if tint else "Y")
            contract.png(png(tint, tag if tint else None), role, 64)
            for wrong in (png(not tint,None), png(tint,None if tint else tag),
                          png(tint,(b"gAMA",struct.pack(">I",100000 if tint else 45455)))):
                with self.assertRaises(ValueError):
                    contract.png(wrong, role, 64)


if __name__ == "__main__":
    unittest.main()
