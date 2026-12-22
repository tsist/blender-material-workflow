"""Numerical and request-level controls independent of Blender's shader implementation."""
import hashlib
from pathlib import Path
import tempfile
from unittest import TestCase
from unittest.mock import Mock

import numpy as np

from ..jobs import Failure
from ..tiling.contract import BASIC, validate, validate_maps
from ..tiling.cycles_png import write_png
from ..tiling.ends import normal_affine
from ..tiling.relief import filter_periodic, reconstruction_stats, residual_normal
from ..tiling.seams import analyze


def maps(**kwargs):
    p=dict(schema="surface.tile.v1", name="Surface", mode="maps",size_m=[.24,.12], resolution=[256,128],
           maps=dict.fromkeys(BASIC | {"height"}), height=dict(zero=.5,scale_m=.003))
    return dict(p,**kwargs)


def auto(**kw):
    return maps(relief={**dict(scale_m=.003,zero=.5,subdivision=3,split_sigma_px=2),**kw})


def explicit():
    p=auto()
    del p["relief"]["split_sigma_px"]
    p["maps"].update(detail_normal=None,displacement=None)
    return p


class TileReliefTests(TestCase):
    def test_invalid_frequency_combinations(self):
        for field in ("detail_normal","displacement"):
            p=explicit()
            del p["maps"][field]
            with self.assertRaises(Failure):
                validate(p)
        for p in [maps(relief={}), maps(maps=dict.fromkeys(BASIC | {"displacement","height"})),
                  {**explicit(),"relief":auto()["relief"]},auto(zero=.4),auto(scale_m=.0003),
                  auto(subdivision=False),auto(subdivision=0),auto(subdivision=7),
                  auto(units_per_metre=0.),auto(method="BUMP"),auto(split_sigma_px=.19),
                  auto(unknown=1),dict(auto(),studio=dict(subdivision=2))]:
            with self.subTest(request=p),self.assertRaises(Failure):
                validate(p)
        for p in (auto(),explicit(),auto(units_per_metre=3.5,method="BOTH",subdivision=6)):
            self.assertEqual(validate(p)["relief"],p["relief"])

    def test_physical_properties_and_opaque_normal_layers(self):
        coat=maps()
        coat["maps"]["coat_normal"]=None
        coat["params"]=dict(coat_ior=1.55,coat_normal_strength=.25,subsurface_radius=[1,.65,.31],
                            subsurface_scale=.0007,anisotropy=.46)
        self.assertEqual(validate(dict(coat,tangent="RADIAL_Z"))["params"],coat["params"])
        for key,value in (("coat_ior",.2),("coat_normal_strength",-1),("subsurface_scale",0),
                          ("subsurface_radius",[1,.02]),("subsurface_radius",[1,0,2]),
                          ("normal_strength",11),("roughness",.2)):
            with self.subTest(key=key),self.assertRaises(Failure):
                validate(maps(params={key:value}))
        with self.assertRaises(Failure):
            validate(maps(tangent="RADIAL_Z"))
        with self.assertRaises(Failure):
            validate(dict(coat,tangent="object_name"))

    def test_studio_and_end_control(self):
        ends=dict(start=.71,end=.945,scale=[.33,.66],centre=[.21,.53],bottom_centre=[.73,.065])
        studio=dict(roll=11,tilt=-12,uv_smooth="PRESERVE_BOUNDARIES",proof=True,
                    lights=[[[2,2,1],300,3,.4,[1,.95,.84]]])
        p=validate(dict(auto(),studio=studio,end_projection=dict(ends,height_priority=.65)))
        self.assertEqual(p["end_projection"]["bottom_centre"],[.73,.065])
        for kw in (dict(end=.702),dict(bottom_centre=[0]),dict(height_priority=.6),
                   dict(centre=[0.,float("nan")]),dict(custom_uv="UVMap"),dict(scale=[1,0])):
            with self.subTest(kw=kw),self.assertRaises(Failure):
                validate(maps(end_projection={**ends,**kw}))
        for kw in (dict(subdivision=-1),dict(roll=182),dict(samples=True),dict(lights=[]),
                   dict(lights=[[[0,0,0],300,2,1,[.5,.5,.5]]]),dict(uv_smooth="ALL"),
                   dict(mesh="override"),dict(proof=1),dict(focus=[1.5,.4])):
            with self.subTest(kw=kw),self.assertRaises(Failure):
                validate(maps(studio=kw))
        req=dict(schema="surface.tile.v1",mode="verify",manifest="F:/manifest.json",
                 expected_sha256="a"*64,studio=studio)
        self.assertTrue(validate(req)["studio"]["proof"])
        for k in ("relief","params","mapping","end_projection","maps"):
            with self.assertRaises(Failure):
                validate(dict(req,**{k:{}}))

    def test_encoded_normals_have_full_angle(self):
        for gain,ideal in [(0,(0,0,1)),(.5,(.3,0,.9)),(1,(.6,0,.8))]:
            mult,bias=normal_affine(gain)
            decoded=np.array([.8,.5,.9])*mult+bias
            np.testing.assert_allclose(decoded,ideal,rtol=1e-6)
            np.testing.assert_allclose(np.array([.5,.5,1])*mult+bias,[0,0,1],atol=1e-6)
        self.assertAlmostEqual(float(np.degrees(np.arctan2(decoded[0],decoded[2]))),36.86989765,6)

    def test_periodic_filter_translation_and_energy(self):
        field=np.zeros((139,247),np.float32)
        field[0,0]=1.
        filtered=filter_periodic(field,2.5)
        self.assertGreater(filtered[-1,-1],0)
        self.assertAlmostEqual(float(filtered.sum()),1.,6)
        shifted=np.roll(field,(94,-118),axis=(0,1))
        np.testing.assert_allclose(filter_periodic(shifted,2.5),np.roll(filtered,(94,-118),axis=(0,1)),atol=1e-7)
        np.testing.assert_allclose(filter_periodic(np.ones((127,147))*.29,7.2),.29,atol=1e-6)

    def test_physical_recomposition_and_duplicate_detail(self):
        height,width=123,218
        y,x=np.mgrid[:height,:width]
        low=(.5+.245*np.sin(8*np.pi*x/width)+.19*np.cos(12*np.pi*y/height)).astype(np.float32)
        span=[.67,.133]
        scale=.018
        dx=(np.roll(low,-1,1)-np.roll(low,1,1))*scale*width/(2*span[0])
        dy=(np.roll(low,-1,0)-np.roll(low,1,0))*scale*height/(2*span[1])
        def encode(a,b):
            n=np.stack([-a,-b,np.ones_like(a)],axis=2)
            return .5+.5*n/np.linalg.norm(n,axis=2,keepdims=True)
        same=encode(dx,dy)
        flat,count=residual_normal(low,same,span,scale)
        self.assertEqual(count,0)
        np.testing.assert_allclose(flat,np.broadcast_to([.5,.5,1.],flat.shape),atol=2e-7)
        full=encode(dx+.048*np.sin(.2*y),dy+.155*np.cos(.42*x))
        detail,count=residual_normal(low,full,span,scale)
        self.assertEqual(count,0)
        stats=reconstruction_stats(low,full,detail,span,scale)
        self.assertLess(stats["max"],.001)
        self.assertEqual(stats["over_3"],0)
        bad=reconstruction_stats(low,full,full,span,scale)
        self.assertGreater(bad["p95"],10.)
        self.assertGreater(bad["over_3"],width*height//2)
        inverted=detail.copy()
        inverted[...,1]=1-inverted[...,1]
        self.assertGreater(reconstruction_stats(low,full,inverted,span,scale)["p95"],5.)

    def test_folded_and_invalid_records_are_visible(self):
        slab=np.zeros((64,64),np.float32)
        back=np.full((64,64,3),.5,np.float32)
        back[...,2]=0.
        _,clipped=residual_normal(slab,back,[1,1],.1)
        self.assertEqual(clipped,4096)
        for k in ("normal","detail_normal","coat_normal"):
            self.assertIn("normal_backfacing",analyze(back,k)["reasons"])
        zero=np.full_like(back,.5)
        self.assertEqual(reconstruction_stats(slab,zero,back,[1,1],.1)["invalid"],4096)

    def test_sixteen_bit_displacement_and_encoded_normal(self):
        gray=np.full((64,96,3),.15,np.float32)
        rgb=np.full_like(gray,.5)
        rgb[...,2]=1
        with tempfile.TemporaryDirectory() as name:
            for k in ("detail_normal","coat_normal","displacement"):
                path=Path(name,k+".png").resolve()
                write_png(path,k,gray if k=="displacement" else rgb)
                raw=path.read_bytes()
                self.assertEqual(raw[24:26],bytes([16,0 if k=="displacement" else 2]))
                data={k:dict(path=str(path),sha256=hashlib.sha256(raw).hexdigest())}
                validate_maps(data,[96,64],Mock())
                if k=="displacement":
                    path.write_bytes(raw[:24]+bytes([8])+raw[25:])
                    data[k]["sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
                    with self.assertRaisesRegex(Failure,"16-bit"):
                        validate_maps(data,[96,64],Mock())
