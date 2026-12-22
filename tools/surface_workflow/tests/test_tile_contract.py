"""Tile validation: the output is a material, never a model delivery request."""
from unittest import TestCase

from ..jobs import Failure
from ..tiling.contract import validate, dimensions


def sample(**kwargs):
    p = dict(schema="surface.tile.v1", name="Mortar", mode="material",
             material="Source", source="F:/source.blend", expected_sha256="a"*64,
             size_m=[1,.5], resolution=1024)
    return {**p, **kwargs}


class TestTileContract(TestCase):
    def test_no_object_delivery(self):
        for k in ("mesh", "white", "target", "object", "slot", "modifier", "high", "cage",
                  "active_uv", "displace", "save_preview_scene", "accepted"):
            with self.subTest(key=k), self.assertRaises(Failure):
                validate(sample(**{k: "anything"}))

    def test_four_required_maps(self):
        channels = validate(sample())["channels"]
        self.assertEqual(set(channels), {"base_color","normal","metallic","roughness"})
        for key in channels:
            with self.assertRaises(Failure):
                validate(sample(channels=[k for k in channels if k != key]))

    def test_height_scale(self):
        channels = validate(sample())["channels"] + ["height"]
        for h in ({}, {"zero":1.1,"scale_m":.1}, {"zero":.5,"scale_m":0}):
            with self.assertRaises(Failure):
                validate(sample(channels=channels, height=h))

    def test_explicit_conventions(self):
        keys = validate(sample())["channels"]
        for wrong in [dict(channels=keys+["normal"]), dict(params={"ior":0}),
                      dict(channels=keys+["coat_weight"], params={"coat_weight":.5}),
                      dict(channels=keys+["directx"]), dict(engines=[]), dict(size_m=[0,1]),
                      dict(preview=True), dict(resolution=8192), dict(resolution=[512,512])]:
            with self.assertRaises(Failure):
                validate(sample(**wrong))

    def test_rectangular_maps(self):
        keys = validate(sample())["channels"]
        p = sample(mode="maps", maps=dict.fromkeys(keys), resolution=[8192,4096])
        for k in ("material","source","expected_sha256"):
            del p[k]
        self.assertEqual(dimensions(validate(p)["resolution"]), (8192,4096))
        p["resolution"] = [8192,8192]
        with self.assertRaises(Failure):
            validate(p)

    def test_clean_verify(self):
        request = dict(schema="surface.tile.v1", mode="verify", manifest="F:/manifest.json",
                       expected_sha256="b"*64, preview=0)
        self.assertEqual(validate(request)["preview"],0)
        with self.assertRaises(Failure):
            validate(dict(request, source="author.blend"))
