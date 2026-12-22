"""Real-valued repeat diagnostics, runnable outside Blender."""
import json
import unittest

import numpy as np

from ..tiling.seams import analyze


class SeamTests(unittest.TestCase):
    def check(self, pixels, channel="base_color"):
        pixels.flags.writeable = False
        report = analyze(pixels, channel)
        json.dumps(report, allow_nan=False)
        self.assertEqual(report["flagged"], bool(report["reasons"]))
        return report

    def test_constant_and_small(self):
        for channel in ("base_color", "roughness", "height", "metallic", "ao", "mask_42"):
            for h, w in ((1, 1), (2, 3), (4, 4), (64, 32)):
                image = np.full((h, w, 3), .7, np.float32)
                self.assertFalse(self.check(image, channel)["flagged"])

    def test_periodic_without_duplicate_border(self):
        y, x = np.mgrid[:93, :128]
        field = .5 + .2 * np.sin(2 * np.pi * x / 128) + .2 * np.cos(4 * np.pi * y / 93)
        result = self.check(np.broadcast_to(field[:, :, None], (93, 128, 3)))
        self.assertFalse(result["flagged"])
        self.assertGreater(result["u"]["wrap"]["peak"], .005)

    def test_single_axis_ramp(self):
        image = np.zeros((71, 96, 4), np.float32)
        image[:, :, 1] = np.linspace(0, 1, 96)
        for axis, other, pixels in (("u", "v", image), ("v", "u", image.swapaxes(0, 1))):
            result = self.check(pixels[:, :, :3])
            self.assertIn(axis + ".mean_jump", result["reasons"])
            self.assertAlmostEqual(result[axis]["adjacent"]["mean"], 1 / 95)
            self.assertEqual(result[other]["reasons"], [])

    def test_local_spike(self):
        image = np.full((512, 128, 3), .25, np.float32)
        image[117, -1, 0] = .55
        result = self.check(image, "height")
        self.assertEqual(result["reasons"], ["u.local_jump"])
        self.assertEqual(result["u"]["local"]["worst_index"], 117)
        self.assertEqual(result["u"]["local"]["outliers"], 1)

    def test_grain_can_mask_shift_in_absolute_differences(self):
        grain = np.random.default_rng(17).normal(.5, .04, (256, 256, 3))
        self.assertFalse(self.check(grain, "roughness")["flagged"])
        shifted = grain + np.linspace(0, .1, 256)[None, :, None]
        self.assertIn("u.coherent_shift", self.check(shifted, "roughness")["reasons"])

    def test_corners(self):
        image = np.zeros((32, 48, 3))
        image[-1, 0] = 1
        corner = self.check(image)["corners"]
        self.assertIn("diagonal_jump", corner["reasons"])
        self.assertEqual(corner["inward_outliers"], ["top_left"])
        equal = np.zeros_like(image)
        equal[::31, ::47] = 1
        self.assertEqual(self.check(equal)["reasons"], ["corners.inward_jump"])

    def test_normal_length_and_angle(self):
        angles = np.linspace(-np.pi / 4, np.pi / 4, 128)
        line = np.stack((np.sin(angles), np.zeros_like(angles), np.cos(angles)), axis=1)
        report = self.check(np.broadcast_to(.5 + line * .5, (32, 128, 3)), "normal")
        self.assertEqual(report["normal_length"]["outside_tolerance"], 0)
        self.assertAlmostEqual(report["u"]["wrap"]["mean"], 90.)
        self.assertIn("u.mean_jump", report["reasons"])
        flat = np.full((139, 88, 3), [.5, .5, 1.], np.float32)
        self.assertFalse(self.check(flat, "normal")["flagged"])
        damaged = flat.copy()
        damaged[100, 27] = [.5, .5, .7]
        damaged[31, 0] = .5
        report = self.check(damaged, "normal")
        self.assertEqual(report["normal_length"]["outside_tolerance"], 2)
        self.assertEqual(report["u"]["undefined"], 1)
        self.assertIn("normal_length", report["reasons"])
        degenerate = self.check(np.full_like(flat, .5), "normal")
        self.assertIsNone(degenerate["u"]["wrap"]["mean"])
        self.assertTrue(degenerate["flagged"])

    def test_invalid_input(self):
        for bad in (np.empty((0, 4, 3)), np.ones((8, 8)), np.zeros((5, 7, 4)),
                    np.ones((4, 5, 3), np.uint8)):
            with self.assertRaises(ValueError):
                analyze(bad, "base_color")
        for value in (-.01, 1.01, np.nan, np.inf, -np.inf):
            image = np.zeros((200, 80, 3))
            image[97, 40, 2] = value
            with self.assertRaises(ValueError):
                analyze(image, "roughness")
