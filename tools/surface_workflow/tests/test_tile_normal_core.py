"""Coverage of opt-in central normals for received axial relief."""
from copy import deepcopy
from unittest import TestCase

from ..jobs import Failure
from ..tiling.contract import validate, BASIC, SPLIT


def recipe():
    return dict(schema="surface.tile.v1", name="Glazed relief", mode="maps",
                size_m=[1.,.5], resolution=[256,128],
                maps=dict.fromkeys(BASIC | SPLIT | {"height"}),
                height=dict(zero=.5, scale_m=.02), relief=dict(zero=.5, scale_m=.02),
                end_projection=dict(scale=[.32,.64], centre=[.5,.4], start=.85, end=.89,
                                    normal_core=[.012,.027]),
                params=dict(normal_strength=1., coat_normal_strength=.25))


class CoreTests(TestCase):
    def test_central_relief_and_legacy(self):
        self.assertEqual(validate(recipe())["end_projection"]["normal_core"], [.012,.027])
        p=recipe()
        del p["end_projection"]["normal_core"]
        self.assertNotIn("normal_core",validate(p)["end_projection"])

    def test_unsafe_extents(self):
        for v in ([-.1,.1],[.07,.151],[.06,.02],[.03,.03],[0,.00001],[False,.1],[],None):
            p=recipe()
            p["end_projection"]["normal_core"]=v
            with self.subTest(value=v), self.assertRaises(Failure):
                validate(p)

    def test_matching_full_and_macro_slope(self):
        p=recipe()
        for q in (dict(p,params={"normal_strength":1.11}),dict(p,params={"coat_normal_strength":1.05}),
                  dict(p,maps=dict(p["maps"],coat_normal={})),dict(p,maps=dict.fromkeys(BASIC))):
            with self.assertRaises(Failure):
                validate(deepcopy(q))
        p.pop("relief")
        p["maps"]=dict.fromkeys(BASIC|{"height"})
        with self.assertRaises(Failure):
            validate(p)

    def test_independent_coating_has_its_own_full_direction(self):
        p=recipe()
        p["maps"].update(coat_normal=None,coat_normal_full=None)
        for gain in (0.,.25,1.):
            with self.subTest(gain=gain):
                p["params"]["coat_normal_strength"]=gain
                self.assertEqual(validate(deepcopy(p))["maps"],p["maps"])
        del p["params"]["coat_normal_strength"]
        self.assertEqual(validate(deepcopy(p))["maps"],p["maps"])

    def test_independent_directions_require_registered_maps(self):
        p=recipe()
        p["maps"].update(coat_normal=None,coat_normal_full=None)
        for k in ("displacement","detail_normal","normal","coat_normal","coat_normal_full"):
            q=deepcopy(p)
            del q["maps"][k]
            with self.subTest(missing=k),self.assertRaises(Failure):
                validate(q)
        for k in ("normal_strength","coat_normal_strength"):
            q=deepcopy(p)
            q["params"][k]=1.001
            with self.subTest(over=k),self.assertRaises(Failure):
                validate(q)
