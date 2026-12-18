"""Contract for whole-asset evidence, independent of rendered pixel scores."""
from copy import deepcopy
import unittest

from ..inspection import pair
from ..jobs import Failure
from ..procedural import contract


class Delivery(unittest.TestCase):
    def setUp(self):
        self.selected = dict(whole="a",back="b",seam="c",close="d")
        self.proof = dict(domain="all_mesh_faces",has_whole_view=True,targets_without_check=[],
                          origin=dict(targets=[dict(object="Shell",slot=0)]))
        self.plan = dict(views=[dict(id=k,scope="whole" if k in "ab" else "detail",
                        engines=["CYCLES","BLENDER_EEVEE"],lights=["left","right"],
                        aim=[0,0,0],eye=[0,1 if k=="b" else -1,.4],span=1,
                        checks=[dict(object="Shell",slot=0)]) for k in "abcd"])

    def test_pair_binds_forward_slash_paths_before_worker_identity(self):
        from unittest.mock import patch
        from ..inspection import pair_sources as src
        from pathlib import Path
        item = dict(white="F:/d/white.blend", white_sha256="a"*64, manifest="F:/d/manifest.json",
                    manifest_sha256="c"*64, receiver=dict(file="F:/d/assembly.blend",
                    expected_sha256="b"*64, receipt="F:/d/receipt.json"), author={})
        receipt = dict(blend=str(Path(item["receiver"]["file"])),receipt=str(Path(item["receiver"]["receipt"])),
                        blend_sha256="b"*64,coverage={},stages={},targets=[])
        author = dict(kind="external",candidate_sha256="d"*64)
        manifest = dict(targets=[],author_sha256=author["candidate_sha256"])
        with patch.object(src,"_author",return_value=author),patch.object(src,"_package",return_value=manifest), \
                patch.object(src,"_receiver",return_value=(receipt,dict(geometry={}))):
            result,_ = src.bind(type("Pins",(),{"held":{}})(),item)
        self.assertEqual(result["white"],str(Path(item["white"])))
        self.assertEqual(result["receiver"]["file"],receipt["blend"])

    def test_matrix(self):
        def verify(plan):
            pair.delivery(plan,self.proof,dict(decision="pass"),self.selected)
        verify(self.plan)
        for i,values in [(1,dict(eye=[0,-1,0])),(0,dict(lights=["right"])),
                         (2,dict(scope="whole")),(3,dict(engines=["CYCLES"]))]:
            case = deepcopy(self.plan)
            case["views"][i].update(values)
            with self.assertRaises(Failure):
                verify(case)

    def test_scope(self):
        for changes in [dict(domain="partial"),dict(targets_without_check=[["Shell",1]]),
                        dict(has_whole_view=False)]:
            with self.assertRaises(Failure):
                pair.delivery(self.plan,dict(self.proof,**changes),dict(decision="pass"),self.selected)
        with self.assertRaises(Failure):
            pair.delivery(self.plan,self.proof,dict(decision="return"),self.selected)

    def test_uv_reuse_must_retarget_every_consumer(self):
        spec = dict(uv="old",normal=dict(basis_uv="old"),images=[dict(uv="old")])
        with self.assertRaises(Failure):
            contract.edit_recipe(spec,{},dict(op="reuse"),{})
        fit = dict(uv="actual",agent_confirmed=True,basis="test")
        changed, event = contract.edit_recipe(spec,{},dict(op="reuse",fit=fit),{})
        self.assertEqual([changed["uv"],changed["normal"]["basis_uv"],changed["images"][0]["uv"]],["actual"]*3)
        self.assertEqual(spec["uv"],"old")
        self.assertEqual(event["fit"],fit)
