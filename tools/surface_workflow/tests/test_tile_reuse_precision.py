"""Contract tests for tangent coverage, old relief recipes and full precision."""
from copy import deepcopy
from unittest import TestCase

from ..jobs import Failure
from ..tiling.contract import validate, BASIC
from .test_tile_turning import request


class PrecisionTests(TestCase):
    def test_crossed_turning_only_at_a_valid_turn(self):
        for value in ("SINGLE", "DUAL"):
            p = request()
            p["end_projection"]["turn_sampling"] = value
            self.assertEqual(value, validate(deepcopy(p))["end_projection"]["turn_sampling"])
            del p["end_projection"]["turn_radius"]
            with self.assertRaises(Failure):
                validate(p)
        for value in (None, True, 0, "dual"):
            p = request()
            p["end_projection"]["turn_sampling"] = value
            with self.assertRaises(Failure):
                validate(p)

    def test_unmarked_and_full_precision_recipes(self):
        unit = dict(zero=.5, scale_m=.021)
        p = dict(schema="surface.tile.v1", name="Graded slope", mode="maps",
                 size_m=[.62,.31], resolution=[256,128], height=unit,
                 maps=dict.fromkeys(BASIC | {"height","displacement","detail_normal"}))
        for precision in ({}, {"full_precision": True}):
            relief = dict(unit, **precision)
            self.assertEqual(relief, validate(dict(p,relief=relief))["relief"])
        for invalid in (False, 1, "true", None):
            with self.assertRaises(Failure):
                validate(dict(p,relief=dict(unit,full_precision=invalid)))
