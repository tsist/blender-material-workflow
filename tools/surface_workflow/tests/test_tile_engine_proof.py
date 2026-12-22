"""Each photographic engine must use its own requested pixel filter."""
from copy import deepcopy
from unittest import TestCase

from ..jobs import Failure
from ..tiling.contract import pixel_filter_width, validate
from .test_tile_turning import request
from .test_tile_relief import explicit, auto, maps


class EngineProofTests(TestCase):
    def test_filters_reset_in_either_order(self):
        for order in (["BLENDER_EEVEE", "CYCLES"], ["CYCLES", "BLENDER_EEVEE"]):
            for studio, expected in (({}, (1.15, 1.15)), ({"filter_width": .71}, (.71, .71)),
                                     ({"eevee_filter_width": 2}, (1.15, 2)),
                                     ({"filter_width": 1.73, "eevee_filter_width": .5}, (1.73, .5))):
                q = dict(request(), engines=order, studio=deepcopy(studio), preview=256)
                proof = validate(q)
                actual = {e:pixel_filter_width(proof["studio"], e) for e in proof["engines"]}
                self.assertEqual(actual, dict(zip(("CYCLES","BLENDER_EEVEE"), expected)))
                self.assertEqual(proof["studio"],studio)

    def test_pixel_filter_rejects_invalid_values(self):
        for key in ("filter_width", "eevee_filter_width"):
            for width in (True, float("inf"), float("nan"), .4999, 2.001, "1", None, {}):
                with self.subTest(key=key, width=width), self.assertRaises(Failure):
                    validate(dict(request(), studio={key:width}, preview=256))

    def test_eevee_shadow_pool_presets(self):
        for x in (16,32,64,128,256,512,1024,1536,2048):
            q = dict(request(), preview=128, studio={"eevee_shadow_pool_mb":x})
            self.assertEqual(validate(q)["studio"]["eevee_shadow_pool_mb"],x)
        for x in (False, 512., "512", -32, 0, 384, 8192, None):
            with self.subTest(pool=x),self.assertRaises(Failure):
                validate(dict(request(), preview=128, studio={"eevee_shadow_pool_mb":x}))

    def test_coating_pair_requires_an_explicit_displacement(self):
        for fn in (auto, maps):
            q = fn()
            q["maps"].update(coat_normal=None, coat_normal_full=None)
            with self.assertRaises(Failure):
                validate(q)
        q = explicit()
        q["maps"]["coat_normal_full"] = None
        with self.assertRaises(Failure):
            validate(deepcopy(q))
        q["maps"]["coat_normal"] = None
        self.assertIn("coat_normal_full",validate(deepcopy(q))["maps"])
        del q["maps"]["coat_normal_full"]
        self.assertIn("coat_normal",validate(q)["maps"])
