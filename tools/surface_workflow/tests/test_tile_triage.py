"""Synthetic controls for the advisory review. No geometry or visual scoring."""
import unittest
import numpy as np

from ..tiling.seams import analyze, band_profiles, triage


class TestTriage(unittest.TestCase):
    def setUp(self):
        self.y,self.x = (np.indices((256,512))+.5)/np.array([256,512])[:,None,None]

    def rgb(self, a):
        return np.repeat(a[...,None],3,axis=2).astype('f')

    def test_smooth_periodic_band_vs_fine_brush(self):
        for axis, grid in (("u",self.x),("v",self.y)):
            broad = self.rgb(.45+.33*np.cos(2*np.pi*grid))
            self.assertFalse(analyze(broad,"anisotropy")["flagged"])
            self.assertEqual(band_profiles(broad,"anisotropy")[axis]["cycles"],1)
            fine = self.rgb(.45+.33*np.cos(64*np.pi*grid))
            self.assertFalse(band_profiles(fine,"anisotropy"))
            self.assertFalse(band_profiles(np.full_like(fine,.78),"anisotropy"))

    def test_legal_repeat_and_limit(self):
        grid = self.rgb(.5+.22*np.sin(24*np.pi*self.x)*np.cos(12*np.pi*self.y))
        self.assertFalse(band_profiles(grid,"mask"))
        self.assertFalse(analyze(grid,"mask")["flagged"])
        stripe = self.rgb(.5+.25*np.cos(4*np.pi*self.y))
        review = analyze(stripe,"mask")
        review["bands"] = band_profiles(stripe,"mask")
        self.assertTrue(triage({"mask":review},{})["bands"])
        self.assertFalse(review["flagged"])
        self.assertFalse(triage({"mask":review},{})["accepted"])

    def test_joint_index_separate_from_shift(self):
        data = self.rgb(np.full_like(self.y,.5))
        data[17,0] = .9
        reviews = {key:analyze(data,key) for key in ("height","coat_weight")}
        other = data.copy()
        other[29,0] = 1.
        reviews["roughness"] = analyze(other,"roughness")
        edges = triage(reviews,{})["edges"]
        self.assertEqual([(row["index"],row["channels"]) for row in edges],
                         [(17,["coat_weight","height"]),(29,["roughness"])])

    def test_normal_and_small_skipped(self):
        self.assertFalse(band_profiles(self.rgb(self.x),"normal"))
        self.assertFalse(band_profiles(self.rgb(self.x)[:4],"height"))

    def test_joint_modulation_without_strong_single_band(self):
        rng = np.random.default_rng(72)
        reviews = {}
        for k, cycles in (("coat_weight",1),("roughness",1),("height",2)):
            image = self.rgb(.5+.093*np.cos(2*np.pi*cycles*self.y)+rng.uniform(-.16,.16,self.y.shape))
            report = analyze(image,k)
            self.assertFalse(band_profiles(image,k))
            report["profiles"] = band_profiles(image,k,candidates=True)
            reviews[k] = report
        groups = triage(reviews,{})["joint_bands"]
        self.assertEqual(len(groups),1)
        self.assertEqual(set(groups[0]["profiles"]),{"coat_weight","roughness"})
        self.assertEqual(groups[0]["axis"],"v")

    def test_byte_albedo_decodes_once_without_modifying_alpha(self):
        from ..tiling.seams import linearize_byte_color
        arr = np.array([[[0., .04, 68/255., .9],[1., .5, .25, .8]]],dtype='f')
        orig = arr.copy()
        linearize_byte_color(arr[..., :3])
        np.testing.assert_allclose(arr[0,0,:3], [0.,.04/12.92,.05780543],rtol=1e-5)
        np.testing.assert_array_equal(orig[...,3],arr[...,3])
        rgb = arr[...,:3]
        encoded = np.where(rgb<=.0031308,12.92*rgb,1.055*rgb**(1/2.4)-.055)
        np.testing.assert_allclose(encoded,orig[...,:3],atol=1e-6)
