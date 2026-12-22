"""Contract controls for directional finishing on turned stock."""
from copy import deepcopy
from unittest import TestCase

from ..jobs import Failure
from ..tiling.contract import validate, BASIC


def request():
    return dict(schema="surface.tile.v1", name="Turned stock", mode="maps",
                size_m=[.32,.16], resolution=[256,128],
                maps=dict.fromkeys(BASIC | {"anisotropy"}), tangent="RADIAL_Z",
                end_projection=dict(start=.94, end=.99, centre=[.2,1.],
                                    scale=[.32,.64], turn_radius=.012))


class TurningTests(TestCase):
    def test_core_guard(self):
        p = request()
        self.assertEqual(.012,validate(deepcopy(p))["end_projection"]["turn_radius"])
        for value in (0., .0001, .16, -1, True, None, float("nan")):
            case=deepcopy(p)
            case["end_projection"]["turn_radius"]=value
            with self.subTest(core=value),self.assertRaises(Failure):
                validate(case)
        for edits in (dict(tangent="UV_MAP"),dict(relief={}),
                      dict(maps=dict.fromkeys(BASIC),params=dict(anisotropy=.55))):
            with self.subTest(edits=edits),self.assertRaises(Failure):
                validate(dict(p,**edits))

    def test_original_uv_and_planar_forms_still_accept(self):
        p = request()
        del p["end_projection"]["turn_radius"]
        del p["tangent"]
        self.assertIn("centre",validate(p)["end_projection"])
        del p["end_projection"]
        self.assertNotIn("end_projection",validate(p))
