"""Run with Blender's Python, -B -m unittest surface_workflow.tests.test_inspection_pair."""
from copy import deepcopy
import unittest

from ..inspection import _request, contract, pair, pair_sources
from ..jobs import Failure


class Contract(unittest.TestCase):
    def setUp(self):
        self.target = dict(object="Case", slot=0, uv="Finish")
        self.check = dict(id="seam", object="Case", slot=0, question="两侧有无漏底？", area=[.4,.2,.6,.8])
        view = dict(id="back", scope="detail", eye=[0,4,.3], aim=[0,0,0], span=.02,
                    width=256, height=160, lights=["left","right"], engines=["CYCLES","BLENDER_EEVEE"],
                    checks=[self.check])
        self.plan = dict(schema="surface.inspection.plan.v1", scene="Scene", context=[],
                         samples=4, exposure=-1, views=[view])
        self.images = [dict(index=i, view=v["id"], light=l, engine=e, author_sha256=str(i)*64,
                            receiver_sha256=str(i+4)*64)
                       for i,(v,l,e) in enumerate(contract.shots(self.plan))]
        self.controls = dict(seam=self.images)
        rows = [dict(author="橙色窄亮带",receiver="白线跨过交界",comparison="接缝漏底") for _ in self.images]
        self.review = dict(reviewer="inspector",domain="partial",decision="return",
                           findings=dict(seam=dict(verdict="return", notes="修正接缝",
                                                   observations=rows, images=deepcopy(self.images))))

    def test_detail_only_and_scope(self):
        contract.validate(self.plan,[self.target],pair=True)
        self.assertEqual(4, len(self.images))
        with self.assertRaisesRegex(Failure,"whole view required"):
            contract.validate(self.plan,[self.target])
        self.check["slot"] = 1
        with self.assertRaisesRegex(Failure,"outside delivered"):
            contract.validate(self.plan,[self.target],pair=True)

    def test_duplicate_camera(self):
        v = self.plan["views"][0]
        self.plan["views"].append(dict(v,id="other",eye=[0,8,.6]))
        with self.assertRaisesRegex(Failure,"duplicate orthographic"):
            contract.validate(self.plan,[self.target],pair=True)

    def test_closed_sources(self):
        for op, extra in (("capture",{}),("verify",{}),("record",{"review":self.review}),
                          ("verify-record",{"record_sha256":"a"*64})):
            if op != "capture":
                extra.update(evidence="file.json", evidence_sha256="e"*64)
            request = dict.fromkeys(pair_sources.BASE.split(), "pin")
            request.update(schema="surface.inspection.v1",kind="pair",op=op,**extra)
            _request(request)
            with self.assertRaises(Failure):
                _request(dict(request,accepted=True))
            for key in ("white_sha256","targets","domain","manifest_sha256","receiver","author"):
                with self.assertRaises(Failure):
                    _request({k:v for k,v in request.items() if k != key})
            for kind in ("single","batch","reuse"):
                _request(dict(schema=request["schema"],kind=kind,op=op,file="a",expected_sha256="b",
                              receipt="c",receipt_sha256="d",checklist="e",checklist_sha256="f",**extra))

    def test_review_must_cover_each_pair(self):
        pair.judgement(self.review,self.controls,"partial")
        for key in ("images","observations"):
            missing = deepcopy(self.review)
            missing["findings"]["seam"][key].pop()
            with self.assertRaises(Failure):
                pair.judgement(missing,self.controls,"partial")
        self.review["findings"]["seam"]["images"].reverse()
        with self.assertRaises(Failure):
            pair.judgement(self.review,self.controls,"partial")

    def test_no_acceptance_or_scope_expansion(self):
        for review in (dict(self.review,accepted=True),dict(self.review,decision="accept"),
                       dict(self.review,domain="all_mesh_faces"),dict(self.review,decision="pass"),
                       dict(self.review,findings={})):
            with self.assertRaises(Failure):
                pair.judgement(review,self.controls,"partial")

    def test_nonzero_or_identical_pixels_never_imply_a_verdict(self):
        import numpy as np
        img = np.zeros((20,30,3),dtype=np.int16)
        empty = pair._region(img,[0,0,1,1])
        self.assertIsNone(empty["peak_xy"])
        img[8,14] = [4,5,6]
        diff = pair._region(img,[.4,.2,.6,.8])
        self.assertEqual([14,8], diff["peak_xy"])
        self.assertEqual(1,diff["changed_pixels"])
        for item in (empty,diff):
            self.assertFalse(set(item) & {"accepted","verdict","decision"})


if __name__ == "__main__":
    unittest.main()
