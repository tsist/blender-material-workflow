"""Wet tile CPU oracle. Uses the canonical unfiltered PNG16 output directly."""
import json
from pathlib import Path
import struct
from tempfile import TemporaryDirectory
from unittest import TestCase
import zlib

import numpy as np

from ..jobs import Failure
from ..tiling.author import wet


SPAN = [.24, .12]
HEIGHT = dict(zero=.5, scale_m=.018)
SETTINGS = dict(film_m=.00018, radius_px=5, sigma_px=1.5)
RGB = {"base_color", "normal", "detail_normal"}


def wave():
    y, x = np.mgrid[:128, :256]
    return (.5 + .20*np.sin(8*np.pi*x/256) + .14*np.cos(6*np.pi*y/128)).astype("f")


def sample(z):
    rgb = np.broadcast_to(np.array([.30, .15, .04], "f"), (*z.shape, 3))
    return dict(height=z, base_color=rgb, metallic=np.full_like(z, .2),
                roughness=np.full_like(z, .48))


def plane(path):
    """Check the encoder's format and return decoded unsigned codes in Blender order."""
    payload = bytearray()
    with path.open("rb") as stream:
        if stream.read(8) != b"\x89PNG\r\n\x1a\n":
            raise AssertionError("signature")
        while True:
            n, tag = struct.unpack(">I4s", stream.read(8))
            data = stream.read(n)
            if struct.unpack(">I", stream.read(4))[0] != zlib.crc32(tag + data):
                raise AssertionError("CRC")
            if tag == b"IHDR":
                w, h, d, c, a, f, i = struct.unpack(">IIBBBBB", data)
                if (d, c, a, f, i) != (16, 2 if path.stem in RGB else 0, 0, 0, 0):
                    raise AssertionError("PNG type or bit depth")
            if tag == b"IDAT":
                payload.extend(data)
            if tag == b"IEND":
                break
    raw = np.frombuffer(zlib.decompress(payload), dtype=np.uint8).reshape(h, -1)
    if raw[:, 0].any():
        raise AssertionError("unexpected PNG filter")
    shape = (h, w, 3) if path.stem in RGB else (h, w)
    return raw[::-1, 1:].copy().view(">u2").reshape(shape).astype(np.uint16)


def render(inputs, **override):
    settings = dict(SETTINGS, **override)
    with TemporaryDirectory() as folder:
        stats = wet.solve(inputs, SPAN, HEIGHT, settings, Path(folder))
        json.dumps(stats, allow_nan=False)
        maps = {p.stem: plane(p) for p in Path(folder).glob("*.png")}
        if maps.keys() != wet.radii(settings).keys() or len(maps) != 10:
            raise AssertionError("incomplete wet export")
        return maps, stats


class WetFinishTests(TestCase):
    def test_flat_wet_dry_and_metal(self):
        dry = sample(np.full((65, 121), .5, "f"))
        dry["metallic"][:, 61:] = 1.
        copy = {k: a.copy() for k, a in dry.items()}
        off, report = render(dry, film_m=0)
        self.assertEqual(report["film_m"], [0., 0.])
        self.assertEqual(report["scale_check"]["x"]["direction_cosine"], None)
        self.assertEqual(report["scale_check"]["zero"], "unknown")
        self.assertFalse(off["coat_weight"].any())
        on, report = render(dry)
        self.assertTrue((on["coat_weight"] > 0).all())
        self.assertTrue((on["height"] > off["height"]).all())
        self.assertTrue((on["roughness"] < off["roughness"]).all())
        self.assertTrue((on["base_color"][:, :61] < off["base_color"][:, :61]).all())
        self.assertTrue((on["ao"] == 65535).all())
        self.assertTrue((on["normal"] == (32768, 32768, 65535)).all())
        np.testing.assert_array_equal(on["metallic"], off["metallic"])
        np.testing.assert_array_equal(on["base_color"][:, 61:], off["base_color"][:, 61:])
        for key in dry:
            np.testing.assert_array_equal(dry[key], copy[key])

    def test_pocket_horizon_and_response(self):
        z = np.full((99, 165), .5, "f")
        z[50, 30] = .38
        z[50, 80] = .62
        on, report = render(sample(z))
        off, _ = render(sample(z), film_m=0)
        self.assertLess(on["ao"][50, 30], on["ao"][10, 10])
        self.assertGreater(on["coat_weight"][50, 30], on["coat_weight"][10, 10])
        self.assertLess(on["coat_weight"][50, 80], on["coat_weight"][10, 10])
        self.assertLess(on["coat_roughness"][50, 30], on["coat_roughness"][10, 10])
        mm = ((int(on["height"][50, 30]) - int(off["height"][50, 30])) *
              1000 * HEIGHT["scale_m"] / 65535)
        self.assertAlmostEqual(mm, .18, delta=.0003)
        self.assertAlmostEqual(report["film_m"][1], .00018, places=8)

    def test_predicted_support_wraps_across_both_axes(self):
        z = np.full((101, 175), .5, "f")
        y, x = np.indices(z.shape)
        radius = np.maximum(np.minimum(x, z.shape[1] - x), np.minimum(y, z.shape[0] - y))
        for settings in (SETTINGS, dict(film_m=0, radius_px=12, sigma_px=4),
                         dict(film_m=.0008, radius_px=1, sigma_px=.5)):
            predicted = wet.radii(settings)
            original = sample(z.copy())
            edited = sample(z.copy())
            edited["height"][0, 0] += .08
            edited["metallic"][0, 0] = 1.
            ref, _ = render(original, **settings)
            new, _ = render(edited, **settings)
            shifted, _ = render({k: np.roll(a, (39, 53), axis=(0, 1))
                                 for k, a in edited.items()}, **settings)
            self.assertTrue(np.any(new["normal"][-1, 0] != ref["normal"][-1, 0]))
            self.assertTrue(np.any(new["normal"][0, -1] != ref["normal"][0, -1]))
            for key, limit in predicted.items():
                with self.subTest(key=key, settings=settings):
                    np.testing.assert_array_equal(new[key][radius > limit], ref[key][radius > limit])
                    np.testing.assert_array_equal(shifted[key], np.roll(new[key], (39, 53), axis=(0, 1)))

    def test_height_and_normals_with_independent_reference(self):
        z = wave()
        a, stats = render(sample(z), film_m=0)
        q = a["height"].astype(np.float64)/65535
        full = a["normal"].astype(np.float64)/65535
        np.testing.assert_array_equal(a["height"], np.rint(z * 65535))
        self.assertEqual(stats["clipped_backfaces"], 0)
        self.assertEqual(stats["reconstruction"]["invalid"], 0)
        self.assertLess(stats["reconstruction"]["max"], .005)
        anchor = dict(xy_from_bottom=[10, 20], z_m=(float(z[20, 10])-.5)*.018,
                      tolerance_m=.018 / 65535)
        original = wet.check_scale(q, full, SPAN, HEIGHT, anchor)
        self.assertTrue(original["consistent"])
        self.assertEqual(original["zero"], "match")
        wrong = wet.check_scale(q, full, SPAN, dict(HEIGHT, scale_m=.036))
        self.assertFalse(wrong["consistent"])
        self.assertAlmostEqual(wrong["x"]["slope_ratio"], 2., places=4)
        self.assertGreater(wrong["x"]["direction_cosine"], .99999)
        dx = wet.check_scale(q, np.roll(full, 1, 1), SPAN, HEIGHT)
        self.assertFalse(dx["consistent"])
        self.assertGreater(dx["mismatched"], 30000)
        inverted = full.copy()
        inverted[..., 1] = 1. - full[..., 1]
        flip = wet.check_scale(q, inverted, SPAN, HEIGHT)
        self.assertFalse(flip["consistent"])
        self.assertLess(flip["y"]["direction_cosine"], -.99999)
        self.assertGreater(flip["x"]["direction_cosine"], .99999)
        unknown = wet.check_scale(q, full, SPAN, dict(HEIGHT, zero=.6))
        self.assertEqual(unknown["zero"], "unknown")
        offset = wet.check_scale(q, full, SPAN, dict(HEIGHT, zero=.6), anchor)
        self.assertEqual(offset["mismatched"], 0)
        self.assertEqual(offset["zero"], "mismatch")
        self.assertFalse(offset["consistent"])
        self.assertAlmostEqual(offset["anchor_error_m"], -.0018, places=6)

    def test_reject_bad_inputs_and_overflow_before_writing(self):
        for kwargs in (dict(radius_px=True), dict(radius_px=0), dict(radius_px=13),
                       dict(film_m=-1), dict(film_m=.0011), dict(sigma_px=.49),
                       dict(sigma_px=4.01), dict(sigma_px=np.nan), dict(hidden=1)):
            with self.subTest(kwargs=kwargs), self.assertRaises(Failure):
                wet.radii(dict(SETTINGS, **kwargs))
        z = np.full((65, 130), .5, "f")
        with TemporaryDirectory() as directory:
            folder = Path(directory)
            for bad in (dict(height=z + 2), dict(height=z * np.nan),
                        dict(base_color=z), dict(roughness=z[:1]), dict(extra=z)):
                with self.assertRaises(Failure):
                    wet.solve(dict(sample(z), **bad), SPAN, HEIGHT, SETTINGS, folder)
            with self.assertRaisesRegex(Failure, "overflow at xy_from_bottom=.* m exceeds"):
                wet.solve(sample(np.ones_like(z)), SPAN, HEIGHT, SETTINGS, folder)
            with self.assertRaisesRegex(Failure, "overflow at xy_from_bottom=.* m exceeds"):
                wet.solve(sample(np.ones_like(z)), SPAN, HEIGHT, dict(SETTINGS, film_m=1e-10), folder)
            marker = z.copy()
            marker[64, 21] = -.125
            with self.assertRaisesRegex(Failure, r"xy_from_bottom=\(21,64\): -0.01125 m"):
                wet.solve(sample(marker), SPAN, HEIGHT, SETTINGS, folder)
            self.assertEqual(list(folder.iterdir()), [])
            (folder / "reserved").touch()
            with self.assertRaises(Failure):
                wet.solve(sample(z), SPAN, HEIGHT, SETTINGS, folder)

    def test_foldback_is_visible_even_when_full_normals_are_consistent(self):
        z = np.random.default_rng(551).uniform(.15, .85, (96, 224)).astype("f")
        with TemporaryDirectory() as folder:
            report = wet.solve(sample(z), [.048, .024], dict(zero=.35, scale_m=.03),
                               SETTINGS, folder)
        self.assertTrue(report["scale_check"]["consistent"])
        self.assertGreater(report["clipped_backfaces"], 0)
        self.assertGreater(report["reconstruction"]["over_10"], 0)
