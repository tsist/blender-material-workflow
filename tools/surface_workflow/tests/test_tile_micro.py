"""The optional fine bump must remain independent of displacement and normal maps."""
import hashlib
import copy
import struct
from tempfile import TemporaryDirectory
from pathlib import Path
from unittest.mock import Mock
from types import SimpleNamespace
from unittest import TestCase

from ..jobs import Failure, require
from ..tiling import contract, grain

spec = dict(resolution=[2048, 1024], repeat=9, depth_m=.000207, coat_depth_m=.000039,
            roughness=[.14, .54], minimum=.19)
recipe = dict(schema="surface.tile.v1", mode="maps", name="Grain", resolution=[4096, 2048],
              maps=dict.fromkeys(contract.BASIC | contract.SPLIT | {"height", "microheight"}),
              params={"coat_normal_strength":.7}, micro=spec, size_m=[1.,.5],
              height={"zero":.5,"scale_m":.01}, relief={"zero":.5,"scale_m":.01,"units_per_metre":4.76})


class Inputs(TestCase):
    def test_valid(self):
        contract.validate(recipe)
        contract.validate(dict(recipe, end_projection=dict(scale=[.3,.6], centre=[.5,.5],
                                                           start=.85, end=.9, height_priority=.65)))
        contract.validate(dict(recipe, params={}, maps=dict(recipe["maps"], coat_normal={})))
        contract.validate(dict(recipe, params={}, micro=dict(spec, coat_depth_m=0, resolution=[64,4096], repeat=64)))
        legacy = copy.deepcopy(recipe)
        del legacy["micro"], legacy["maps"]["microheight"]
        contract.validate(legacy)
        split = copy.deepcopy(recipe)
        for k in contract.SPLIT:
            del split["maps"][k]
        split["relief"]["split_sigma_px"] = 2.
        contract.validate(split)

    def test_pairs(self):
        for key in ("micro", "relief"):
            bad = copy.deepcopy(recipe)
            del bad[key]
            self.assertRaises(Failure, contract.validate, bad)
        for key in ("microheight", "roughness"):
            bad = copy.deepcopy(recipe)
            del bad["maps"][key]
            self.assertRaises(Failure, contract.validate, bad)
        self.assertRaises(Failure, contract.validate, dict(recipe, params={}))
        self.assertRaises(Failure, contract.validate, dict(recipe, end_projection=dict(
            scale=[.3,.6], centre=[.5,.5], start=.85, end=.9, turn_radius=.05)))
        for key in spec:
            bad = copy.deepcopy(recipe)
            del bad["micro"][key]
            self.assertRaises(Failure, contract.validate, bad)

    def test_ranges(self):
        for key, values in dict(resolution=[32,[63,64],[64,4097],[64,64.],[True,64],[64,64,64]],
                                repeat=[0,65,1.], depth_m=[0,-1,1e4], coat_depth_m=[-1,1e4],
                                roughness=[[0],[0,1.1],[.4,.4],[.6,.4],[.5,.5+1e-12],[True,1],[0,float("nan")]],
                                minimum=[-.01,1.01], unknown=[]).items():
            for value in values + [False, True, None, float("nan"), float("inf"), "1"]:
                with self.subTest(key=key, value=value):
                    self.assertRaises(Failure, contract.validate, dict(recipe, micro=dict(spec, **{key:value})))


    def test_gray16_independent_resolution(self):
        with TemporaryDirectory() as work:
            # Windows runners can expose TEMP via an alias. Supply a canonical input.
            path = Path(work).resolve(strict=True) / 'plate.png'
            payload={"microheight":dict(path=str(path),sha256='4'*64)}
            def validate(width, height, depth, channels):
                raw=b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR"+struct.pack(">IIBBBBB",width,height,depth,channels,0,0,0)
                path.write_bytes(raw)
                payload["microheight"]["sha256"] = hashlib.sha256(raw).hexdigest()
                contract.validate_maps(payload,recipe["resolution"],Mock(),spec)
            validate(2048,1024,16,0)
            for bad in [(2048,1024,16,2),(4096,2048,16,0),(2048,1024,8,0)]:
                self.assertRaises(Failure,validate,*bad)


class Pin:
    def __init__(self, node, key):
        self.node, self.name, self.links = node, str(key), []
    @property
    def is_linked(self):
        return bool(self.links)
    @property
    def default_value(self):
        return self.float32
    @default_value.setter
    def default_value(self, value):
        self.float32 = struct.unpack("f",struct.pack("f",value))[0]


class Nodes(list):
    def new(self, kind):
        node = type("Node", (), {})()
        node.bl_idname, node.name, node.mute = kind, kind, False
        node.location, node.image = (0.,0.), object()
        node.inputs = {k:Pin(node,k) for k in [0,1,2,"Scale","Value","From Min","From Max","To Min","To Max",
                                              "Normal","Coat Normal","Height","Distance","Strength","Filter Width","Roughness"]}
        node.outputs = [Pin(node,0)]
        self.append(node)
        return node
    def get(self, name):
        return next((n for n in self if n.name == name), None)
    __getitem__ = get


class Graph(TestCase):
    def test_graph(self):
        for capped in (True, False):
            for coating in (0., spec["coat_depth_m"]):
                with self.subTest(capped=capped, coating=coating):
                    self.run_graph(capped, coating)

    def run_graph(self, capped, coating):
        nodes = Nodes()
        def link(src, dst):
            self.assertFalse(dst.is_linked)
            dst.links.append(SimpleNamespace(from_socket=src))
        def verify(dst, src):
            require(len(dst.links)==1 and dst.links[0].from_socket is src,"wire")
        tree = SimpleNamespace(nodes=nodes, links=SimpleNamespace(new=link))
        side, mapping, shader = nodes.new("microheight"), nodes.new("mapping"), nodes.new("shader")
        link(object(), shader.inputs["Roughness"])
        ends = SimpleNamespace(vector=object(), weight=object(), priority=0.) if capped else None
        setup = dict(recipe, micro=dict(spec, coat_depth_m=coating))
        def declare(check=None):
            g = grain.Grain(tree, setup, mapping, ends, shader, check)
            for pin in ("Normal", "Coat Normal"):
                g.target(shader, pin)
            return g
        built = declare()
        self.assertEqual(declare(verify).nodes, built.nodes)
        self.assertEqual(len(built.nodes), 3 + 3*int(capped) + int(bool(coating)))
        self.assertEqual(side.inputs[0].links[0].from_socket.node.operation, "SCALE")
        bump = nodes["Micro | Normal"]
        self.assertAlmostEqual(bump.inputs["Distance"].default_value, .000207*4.76)
        self.assertEqual(shader.inputs["Coat Normal"].is_linked, bool(coating))
        if capped:
            verify(nodes["Micro | Height"].inputs[0], ends.weight)
            self.assertIs(nodes["Micro | End height"].image, side.image)
        for obj, field, wrong in ((bump, "invert", True), (bump.inputs["Distance"], "default_value", 0.),
                (nodes["Micro | UV repeat"].inputs["Scale"],"default_value", 10.),
                (nodes["Micro | Roughness"],"clamp", False), (nodes["Micro | Roughness"],"mute", True),
                (bump.inputs["Strength"].links[0],"from_socket", object())):
            old = getattr(obj, field)
            setattr(obj, field, wrong)
            self.assertRaises(Failure, declare, verify)
            setattr(obj, field, old)
