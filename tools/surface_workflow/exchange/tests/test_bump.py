"""Regression tests for the two mutually exclusive normal encodings."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from surface_workflow.exchange.assembly_export import _codec, _request
from surface_workflow.exchange.assembly_receive import contract


class Bump(unittest.TestCase):
    def setUp(self):
        self.maps = {k:dict(path=f"t000_{k}.png", sha256="a"*64)
                     for k in contract.REQUIRED | contract.SHEEN | {"height","normal"}}
        self.maps["height"].update(resolution=64, zero=.5, metres_per_unit=.005)
        self.maps["normal"].update(resolution=128, stage="pre_bump")
        self.package = dict(schema="surface.assembly.v1", host=contract.HOST, white_sha256="b"*64,
                            author_sha256="c"*64, targets=[
                                dict(object="Panel", slot=0, uv="Paint", resolution=256, maps=self.maps)])

    def validate(self):
        contract.validate(self.package, "b"*64)

    def test_bump_and_legacy(self):
        self.validate()
        self.assertEqual(_codec("height"), "roughness")
        del self.maps["height"]
        with self.assertRaisesRegex(ValueError, "UNEXPECTED_FIELDS"):
            self.validate()
        for key in ("resolution","stage"):
            del self.maps["normal"][key]
        self.validate()

    def test_missing_normal(self):
        del self.maps["normal"]
        with self.assertRaisesRegex(ValueError, "MISSING_PRE_BUMP_NORMAL"):
            self.validate()

    def test_errors(self):
        for role, key, bad in (("normal","stage","combined"), ("height","metres_per_unit",0),
                               ("normal","resolution",2049), ("height","resolution",True),
                               ("height","path","t000_ao.png"), ("height","zero",1.01),
                               ("height","zero",False), ("normal","path","wrong.png")):
            with self.subTest(role=role, key=key, bad=bad):
                old = self.maps[role][key]
                self.maps[role][key] = bad
                with self.assertRaises(ValueError):
                    self.validate()
                self.maps[role][key] = old

    def test_unknown_mode(self):
        with self.assertRaisesRegex(ValueError,"INVALID_HEIGHT_MODE"):
            _request(dict(file="", white="", white_sha256="", expected_sha256="", resolution=64,
                          targets=[dict(object="P", slot=0, uv="UV", height_mode="guess")]), None)


if __name__ == "__main__":
    unittest.main()
