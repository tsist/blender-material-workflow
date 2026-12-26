"""Author transactions, precommitted selection and precision of the import boundary."""
from contextlib import ExitStack
from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

import numpy as np

from ..jobs import Failure, digest, lock, read, sha, write
from ..tiling.author import contract, masks, engine, runtime
from ..tiling.finish import full_recipe
from ..tiling.seams import linearize_byte_color


def spec():
    def img(i):
        return dict(path="input.png", sha256="%064x"%i)
    recipe=dict(schema="surface.tile.v1",mode="maps",name="A",size_m=[.24,.12],
                resolution=[128,64],params={},
                maps={k:img(i) for i,k in enumerate(("base_color","roughness","metallic","normal"))})
    grid=dict(rows=2,columns=2,shift_px=[-32,-16],cells=[
        dict(id="p"+str(i),row=i//2,col=i%2,mould="shape",quarter=i) for i in range(4)])
    return dict(recipe=recipe,seed=0,grid=grid,layers=[
        dict(id="p0",label="砖",kind="tint",gain=[1,1,1],mask=img(9)),
        dict(id="p1",label="层",kind="cover",enabled=True,mask=img(10),maps={"base_color":img(11)})])


class Contract(TestCase):
    def test_relabel_shuffle_and_wrap_in_both_axes(self):
        s=spec()
        s["layers"][0]["label"]="改名"
        s["grid"]["cells"].reverse()
        s["layers"].reverse()
        contract.validate_spec(s)
        self.assertEqual(contract.cell_rect(s,"p0"),[96,48,64,32])
        for u,v in ((.003,.002),(-.003,.002),(.003,1.99),(2.99,-.01),(0,0),(.75,.75)):
            self.assertEqual(contract.cell_at(s,u,v)["id"],"p0")
        self.assertEqual(contract.cell_at(s,.25,.25)["id"],"p3")
        self.assertEqual(contract.cell_at(s,.5,.5)["quarter"],3)

    def test_private_inputs_and_immutable_parent(self):
        src=spec()
        before=deepcopy(src)
        parent=contract.new_record("p",src)
        record,part=contract.change(parent,dict(id="p1",enabled=False))
        self.assertEqual(src,before)
        self.assertTrue(parent["spec"]["layers"][1]["enabled"])
        self.assertFalse(part["enabled"])
        self.assertEqual(record["parent"],digest(parent))
        self.assertNotIn("input.png",json.dumps(contract.check_record(record)))
        self.assertEqual(record["revision"],1)
        self.assertEqual(record["spec"]["grid"],src["grid"])
        with self.assertRaises(Failure):contract.check_record(dict(record,schema="unknown"))
        with self.assertRaises(Failure):contract.check_record(dict(record,spec=src))
        for edit in (dict(id="p1",enabled=False),dict(id="p0",gain=[float("inf"),1,1]),
                     dict(id="p1",enabled=True,path="x"),dict(id="p2",enabled=False),
                     dict(id="p1",enabled="true"),dict(id="p0",gain=[1,1,5])):
            with self.assertRaises(Failure):contract.change(record,edit)

    def test_closed_shape_and_sampling(self):
        for mutate in (
            lambda s:s.update(script="untrusted"),
            lambda s:s["grid"]["cells"][0].update(id="p1"),
            lambda s:s["grid"]["cells"][0].update(col=1),
            lambda s:s["grid"].update(columns=3),
            lambda s:s["grid"].update(shift_px=[0.,0]),
            lambda s:s["grid"]["cells"][0].update(quarter=True),
            lambda s:s["layers"][1].update(id="p0"),
            lambda s:s["layers"][1].update(maps={"normal":s["layers"][0]["mask"]}),
            lambda s:s.update(placements=[dict(id="p",uv=[1,.2],radius_m=.1)]),
            lambda s:s["recipe"].update(preview=384),
            lambda s:s["layers"][0]["mask"].update(sha256="bad"),
            lambda s:s.update(seed=-1),lambda s:s.update(layers=[])):
            s=spec()
            mutate(s)
            with self.assertRaises(Failure): contract.validate_spec(s)

    def test_full_packages_only(self):
        recipe=spec()["recipe"]
        base=dict(schema="surface.finish.maps.v1",normal="+Y",
                  colorspace="base_color sRGB; data Non-Color",recipe=recipe)
        self.assertEqual(full_recipe(base),recipe)
        for patchset in (dict(schema="surface.finish.delta.v1"),dict(schema="other"),
                         dict(normal="-Y"),dict(colorspace="sRGB")):
            with self.assertRaises(Failure):full_recipe(dict(base,**patchset))
        legacy=dict(recipe=recipe,schema="surface.tile.package.v1",colorspace="base_color sRGB, data Non-Color",
                    sampling="active UV; REPEAT both axes; normal tangent +Y; scalar microheight x8 after normals")
        self.assertEqual(full_recipe(legacy),recipe)
        with self.assertRaises(Failure):full_recipe(dict(legacy,sampling="normal tangent -Y"))

    def test_srgb_raw_codes_round_trip_including_low_byte(self):
        a=np.arange(65536,dtype="f").reshape(256,256,1)/65535
        linearize_byte_color(a)
        out=np.where(a<=.0031308,12.92*a,1.055*a**(1/2.4)-.055)
        self.assertTrue(np.array_equal(np.rint(out.ravel()*65535),np.arange(65536)))


class Support(TestCase):
    def test_channel_specific_occlusion_and_hidden_layer(self):
        low=dict(id="low",kind="cover",maps={"base_color":0,"roughness":0},enabled=True)
        top=dict(id="top",kind="cover",maps={"base_color":0},enabled=True)
        target=np.zeros((64,128),bool)
        target[:6,:9]=True
        upper=np.zeros_like(target)
        upper[1:4,:3]=True
        s=dict(layers=[low,top])
        def load(row):return target if row is low else upper
        radius={"base_color":0,"roughness":0}
        groups,united=masks.visible(s,low,radius,load)
        with TemporaryDirectory() as tmp:
            a=masks.influence(Path(tmp),groups,radius)
            self.assertEqual([a[k]["pixels"] for k in radius],[45,54])
            self.assertTrue(np.array_equal(united,target))
        upper[:6,:9]=True
        self.assertEqual(masks.visible(s,low,radius,load)[0][0][0],["roughness"])
        top["maps"]["roughness"]=1
        with self.assertRaises(Failure):masks.visible(s,low,radius,load)
        top["enabled"]=False
        self.assertTrue(np.array_equal(masks.visible(s,low,radius,load)[1],target))

    def test_wet_overlapping_support_before_filter(self):
        layers=spec()["layers"]
        lower,top=layers
        a=np.zeros((64,128),bool)
        a[0,0]=a[16,17]=True
        b=np.zeros_like(a)
        b[16,17]=True
        radii={"normal":1,"height":0,"detail_normal":4}
        groups,union=masks.visible(dict(layers=layers,wet={}),lower,radii,lambda p:a if p is lower else b)
        self.assertEqual(int(union.sum()),1)
        with TemporaryDirectory() as tmp:
            supports=masks.influence(Path(tmp),groups,radii)
            self.assertEqual([supports[k]["pixels"] for k in radii],[9,1,81])
        for rad in range(16):
            yy,xx=np.ogrid[:64,:128]
            want=(np.minimum(yy,64-yy)<=rad)&(np.minimum(xx,128-xx)<=rad)
            self.assertTrue(np.array_equal(masks.dilate(union,rad),want))
        with TemporaryDirectory() as tmp:
            with self.assertRaises(Failure):masks.influence(Path(tmp),[(["height"],a)],dict(height=128))

    def test_no_single_pixel_success_and_predeclared_witness(self):
        folder=Path(self.enterContext(TemporaryDirectory())).resolve(strict=True)
        orig=folder/"a"
        dest=folder/"b"
        allow={"base_color":dict(name="a.png",sha256="a"*64,pixels=15)}
        def setup(d):
            d.mkdir()
            path=d/"base_color.png"
            path.write_bytes(d.name.encode())
            return dict(resolution=[128,64],maps=dict(base_color=dict(sha256=sha(path))))
        before,after=setup(orig),setup(dest)
        rt=Mock()
        def verify(n,rules=None):
            rt.native.return_value=dict(changed=n,violations=0,first_violation=None)
            return engine.compare(rt,before,after,orig,dest,allow,folder,rules)
        for n in [0,1]:
            with self.assertRaises(Failure):verify(n)
        for row in [[0,0,0,0],[7,-1,1,1],[128,0,0,1],[0,0,0,True],[0,0,0,65536]]:
            with self.assertRaises(Failure):verify(7,dict(base_color=dict(min_pixels=5,samples=[row])))
        want=dict(base_color=dict(min_pixels=10,samples=[[0,2,0,-2]]))
        with self.assertRaises(Failure):verify(7,want)
        self.assertEqual(verify(11,want)["base_color"]["verified_samples"],1)
        with self.assertRaises(Failure):engine.compare(rt,before,before,orig,orig,allow,folder,want)


class Transaction(TestCase):
    def test_failed_commit_does_not_publish(self):
        base=Path(self.enterContext(TemporaryDirectory())).resolve(strict=True)
        stage=base/"stage"
        stage.mkdir()
        head=base/"head.json"
        write(head,dict(revision=7))
        info=dict(revision=8,record_sha256="a",author_sha256="b",wet=None)
        def fail(p,*a,**kw):
            if p==head:raise OSError("simulated disk full")
            return write(p,*a,**kw)
        with patch.object(runtime,"write",side_effect=fail):
            with self.assertRaises(OSError):
                runtime._publish(base,Mock(timings=[]),base,stage,info,"impl","main",head)
        self.assertEqual(read(head),dict(revision=7))
        self.assertEqual(list((base/"candidates").iterdir()),[])

    def test_branch_and_implementation_change(self):
        base=Path(self.enterContext(TemporaryDirectory())).resolve(strict=True)
        record=contract.new_record("id",spec())
        head=runtime._claim(base,record,"main")
        write(head,dict(record_sha256=digest(record),revision=0))
        runtime._current(head,record)
        with self.assertRaises(Failure):runtime._current(head,dict(record,revision=1))
        runtime._current(runtime._claim(base,record,"other"),record)
        with lock(head.with_suffix(".lock")):
            with self.assertRaises(Failure):
                with lock(head.with_suffix(".lock")):pass
        with lock(head.with_suffix(".lock")):pass
        pins=Mock()
        stamps={}
        pins.pin.side_effect=lambda p:stamps.get(p,"initial")
        rt=Mock(blender=base/"blender.exe")
        initial=engine.implementation(pins,rt)
        for module in ["tiling/author/host.py","tiling/author/masks.py","tiling/author/contract.py",
                       "tiling/author/wet.py","tiling/relief.py","tiling/cycles_png.py",
                       "tiling/controls.py","tiling/usage.py","tiling/author/engine.py",engine.CORE,rt.blender]:
            stamps[engine.HERE/module]="different"
            self.assertNotEqual(engine.implementation(pins,rt),initial,module)
            stamps.clear()
