"""The optional axial tangent must never replace a generic UV recipe."""
from copy import deepcopy
from unittest import TestCase
from ..jobs import Failure
from ..tiling.contract import validate
from .test_tile_turning import request


class FrameTests(TestCase):
    def test_explicit_form_does_not_change_legacy(self):
        seed = request()
        self.assertNotIn("turn_frame", validate(deepcopy(seed))["end_projection"])
        for value in ("SURFACE", "TOOL"):
            for sample in ("SINGLE", "DUAL"):
                p = deepcopy(seed)
                p["end_projection"].update(turn_frame=value, turn_sampling=sample)
                with self.subTest(frame=value, sample=sample):
                    self.assertEqual(validate(p)["end_projection"]["turn_frame"], value)

    def test_must_be_a_turned_surface(self):
        p = request()
        p["end_projection"]["turn_frame"] = "TOOL"
        del p["end_projection"]["turn_radius"]
        with self.assertRaises(Failure):
            validate(p)
        for value in (True, 1, "TOOL ", "tool", "RADIAL_Z", [], {}, None):
            p = request()
            p["end_projection"]["turn_frame"] = value
            with self.subTest(frame=value), self.assertRaises(Failure):
                validate(p)
