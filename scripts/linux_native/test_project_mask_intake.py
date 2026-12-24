# SPDX-License-Identifier: GPL-3.0-or-later
"""Read and register only a pinned ordinary grayscale PNG for a single editable existing-mesh overlay."""
import hashlib,json,os,sys,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[2]; HERE=ROOT/"scripts/linux_native"
sys.path[:0]=[str(ROOT/"tools"),str(HERE)]
from surface_workflow import linux_mask_input as mask
from surface_workflow.jobs import Failure
from surface_workflow.linux_compose import check_request
from mask_fixture import build
from project_cli import register_root

class Cases(unittest.TestCase):
 def setUp(self):
    self.d=Path(self.enterContext(tempfile.TemporaryDirectory()))
    self.j=self.d/"jobs";self.j.mkdir(mode=0o700);register_root(self.j,"plan")
    self.enterContext(patch.dict(os.environ,{"SURFACE_PRIVATE_COMPOSE_JOBS":str(self.j)}))
    self.source=self.d/"original.blend";self.source.write_bytes(b"unopened fixture")
    self.q=self.d/"request.json";self.png=self.d/"shared name.png"
 def authored(self,bits):
    layers=json.loads((ROOT/"tools/surface_workflow/layers/minimal.json").read_bytes());layers["recipe"]["layers"].append(dict(id="weathered",kind="over",inputs=[dict(port="weathered.coverage",channel="coverage",source={})]))
    req=dict(schema="surface.request.v2",source=str(self.source),edit=dict(op="compose",name="paint",layers=layers))
    im=build(req,self.png,bits);self.q.write_text(json.dumps(req));return req,im,hashlib.sha256(self.q.read_bytes()).hexdigest()
 def test_one_registered_mask_only_independent_of_source(self):
    for bits in (8,16):
        req,im,key=self.authored(bits)
        with self.assertRaises(ValueError):check_request(req)
        intact=self.q.read_bytes(),self.png.read_bytes(),self.png.stat().st_mode
        new,raw=mask.intake(self.q,key);self.assertEqual(raw,intact[1]); location=mask.register(self.j,key,new,raw)
        self.assertEqual((self.q.read_bytes(),self.png.read_bytes(),self.png.stat().st_mode),intact)
        self.png.rename(self.d/("saved-"+str(bits)))
        self.assertTrue(mask.registered(new,self.j));self.assertEqual(location.parent.joinpath("mask.png").stat().st_mode&0o777,0o400)
        with self.assertRaises(Failure):mask.registered(new,self.d/"different-job")
        changed=json.loads(json.dumps(new));changed["edit"]["name"]="substituted"
        with self.assertRaises(Failure):mask.registered(changed,self.j)
 def test_rejections_leave_ledger_unchanged(self):
    req,im,key=self.authored(8)
    before=sorted(self.j.rglob("*"))
    with self.assertRaises(Failure):mask.intake(self.q,"0"*64)
    self.png.write_bytes(b"changed")
    with self.assertRaises(Failure):mask.intake(self.q,key)
    self.assertEqual(before,sorted(self.j.rglob("*")))
    req,im,key=self.authored(8); original=self.png.read_bytes()
    self.png.rename(self.d/"real.png");self.png.symlink_to(self.d/"real.png")
    with self.assertRaises(OSError):mask.intake(self.q,key)
    self.png.unlink();self.png.write_bytes(original)
    alias=self.d/"hardlink.png";os.link(self.png,alias)
    with self.assertRaises(Failure):mask.intake(self.q,key)
    alias.unlink()
    for new in (original[:-4],original+b"extra",original[:18]+b"\x03"+original[19:]):
        with self.assertRaises((Failure,ValueError)):mask.scalar_png(new,im)
    req["edit"]["layers"]["recipe"]["layers"][-1]["inputs"][0]["channel"]="base_color"
    with self.assertRaises(Failure):mask.binding(req)
    self.assertEqual(before,sorted(self.j.rglob("*")))
    self.assertEqual(self.source.read_bytes(),b"unopened fixture")
if __name__=="__main__":unittest.main()
