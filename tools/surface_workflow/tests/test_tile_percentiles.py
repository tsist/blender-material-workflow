"""Check raw angular errors far below one hundredth of a degree."""
from unittest import TestCase

import numpy as np

from ..tiling.relief import reconstruction_stats


class ReliefPercentiles(TestCase):
    def test_rank_is_not_rounded_into_a_zero_bin(self):
        # Non-square, non-integral quantile ranks, and several input blocks.
        h, w = 103, 27
        z = np.full((h, w), .5, np.float32)
        up = np.stack((z, z, np.ones_like(z)), axis=2)
        detail = up.copy()
        t = np.linspace(0, .0015, h*w, dtype=np.float32)
        np.random.default_rng(731).shuffle(t)
        detail[..., 0] += .5*np.tan(np.radians(t.reshape(h,w)))
        actual = np.sort(np.degrees(np.arctan(2*detail[...,0]-1)).ravel())
        r = reconstruction_stats(z, up, detail, [1.,.5], .007)
        self.assertEqual(r["percentile_method"], "nearest_rank_float32")
        self.assertGreater(r["p50"], .0006)
        for p in (50,95,99):
            k = (p*h*w+99)//100-1
            self.assertAlmostEqual(float(actual[k]), r[f"p{p}"], 8)
        self.assertLessEqual(r["p99"],r["max"])
        self.assertLess(r["max"],.002)

    def test_invalid_normal_participates_as_maximum_error(self):
        up = np.array([[[.5,.5,1.],[.5,.5,1.]]], np.float32)
        detail = up.copy()
        detail[0,0] = .5
        r = reconstruction_stats(np.zeros((1,2),'f'), up, detail, [1.,.5], .007)
        self.assertEqual(r["invalid"],1)
        self.assertEqual(r["p50"],0.)
        self.assertEqual(r["p99"],180.)
        self.assertEqual(r["over_10"],1)
        self.assertEqual(r["mean"],90.)
        self.assertEqual(r["worst_xy_from_bottom"],[0,0])
