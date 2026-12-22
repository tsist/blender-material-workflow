"""Backward-compatible coverage of projection boundaries and diagnostic budgets."""
from copy import deepcopy
from unittest import TestCase

from ..jobs import Failure
from ..tiling.contract import validate
from .test_tile_turning import request


class CornerProofTests(TestCase):
    def test_box_weight_is_planar_only(self):
        for value in (0, .85, 1):
            p = request()
            p["end_projection"]["corner_bias"] = value
            with self.assertRaises(Failure):
                validate(deepcopy(p))
            del p["end_projection"]["turn_radius"]
            del p["tangent"]
            self.assertEqual(validate(p)["end_projection"]["corner_bias"],value)

    def test_reject_invalid_corner_bias(self):
        for value in (-.001, 1.01, None, "1", True, float("nan")):
            p = request()
            del p["end_projection"]["turn_radius"]
            del p["tangent"]
            p["end_projection"]["corner_bias"] = value
            with self.subTest(value=value),self.assertRaises(Failure):
                validate(p)

    def test_secondary_views_are_opt_in(self):
        for key, lo, hi in (("proof_size",128,2048), ("proof_samples",1,512)):
            for value in (lo, hi):
                studio = dict(proof=True, **{key:value})
                p = dict(request(), preview=2048, studio=studio)
                self.assertEqual(validate(deepcopy(p))["studio"][key],value)
                for missing in ({key:value}, dict(studio,proof=False)):
                    with self.assertRaises(Failure):
                        validate(dict(p,studio=missing))
            for value in (lo-1, hi+1, float(lo), str(hi), None, True):
                with self.subTest(key=key, value=value),self.assertRaises(Failure):
                    validate(dict(request(), preview=2048, studio=dict(proof=True, **{key:value})))
