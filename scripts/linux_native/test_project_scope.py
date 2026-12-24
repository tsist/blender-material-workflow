# SPDX-License-Identifier: GPL-3.0-or-later
"""Domain and transaction checks: no Blender/worker is required by these tests."""
import os
from pathlib import Path
import stat
import sys
import tempfile
import unittest
from unittest.mock import patch

S=Path(__file__).resolve().parent
sys.path[:0]=[str(S),str(S.parents[1]/"tools")]
from project_cli import private, register_root
from surface_workflow import api, jobs
from surface_workflow.linux_compose import check_images, check_request

class Scope(unittest.TestCase):
    def setUp(self):
        self.tmp=self.enterContext(tempfile.TemporaryDirectory())
        self.d=Path(self.tmp)
        self.enterContext(patch.dict(os.environ))
        os.environ.pop("SURFACE_PRIVATE_COMPOSE_JOBS", None)

    def test_no_ambient_linux_jobs(self):
        with self.assertRaises(jobs.Failure) as e: jobs.Runtime("/unknown",self.d,10)
        self.assertEqual(e.exception.code,"UNSUPPORTED")
        self.assertEqual(list(self.d.iterdir()),[])

    def test_mixed_or_moved_state(self):
        (self.d/"unrelated").write_bytes(b"unchanged")
        with self.assertRaises(ValueError):register_root(self.d,"plan")
        self.assertEqual(sorted(p.name for p in self.d.iterdir()),["unrelated"])
        sub=self.d/"new";sub.mkdir(mode=0o700)
        with self.assertRaises(ValueError):register_root(sub,"run")
        register_root(sub,"plan"); register_root(sub,"lookup")
        other=self.d/"other";other.mkdir(mode=0o700)
        name=".surface-linux-compose-0.9"
        (other/name).write_bytes((sub/name).read_bytes())
        with self.assertRaises(ValueError):register_root(other,"plan")

    def test_worker_scope_and_action(self):
        register_root(self.d,"plan")
        os.environ["SURFACE_PRIVATE_COMPOSE_JOBS"]=str(self.d)
        rt=jobs.Runtime("/unknown",self.d,10)
        with self.assertRaises(jobs.Failure):api.dispatch(rt,"batch",{})
        outside=self.d/"foreign";outside.mkdir(mode=0o700)
        with self.assertRaises(jobs.Failure):jobs.Runtime("/unknown",outside,10)
        with self.assertRaises(jobs.Failure):
            with jobs.lock(outside/"x.lock"): pass
        self.assertFalse((outside/"x.lock").exists())

    def test_unknown_existing_operations_leave_tree_unchanged(self):
        import json
        import subprocess
        register_root(self.d,"plan")
        review=self.d/"example.json";review.write_text("{}",encoding="utf8");review.chmod(0o600)
        cmds=[("lookup",),("verify",),("observe",),("cancel","0"*64),("accept","0"*64,review)]
        def snap():return sorted((str(f.relative_to(self.d)),jobs.sha(f) if f.is_file() else None)
                                 for f in self.d.rglob("*"))
        before=snap()
        for action,*suffix in cmds:
            with self.subTest(action=action):
                proc=subprocess.run([S.parents[1]/"blenderctl","surface-project","--jobs",self.d,
                    "--blender","/bin/true","--core","/bin/true",action,"missing",*suffix],
                    capture_output=True,text=True)
                self.assertNotEqual(proc.returncode,0)
                self.assertEqual(json.loads(proc.stdout)["error"]["code"],"NOT_FOUND")
                self.assertEqual(snap(),before)

    def test_cancel_with_damaged_receipt_does_not_write(self):
        from types import SimpleNamespace
        register_root(self.d,"plan")
        os.environ["SURFACE_PRIVATE_COMPOSE_JOBS"]=str(self.d)
        rt=SimpleNamespace(root=self.d/"surface")
        ledger=api.Ledger(rt,"discard")
        ledger.dir.mkdir(parents=True,mode=0o700)
        evidence=ledger.dir/"receipt.json"
        wanted=jobs.write(evidence,{"candidate":"fixture"})
        candidate=ledger.dir/"candidate.blend"; candidate.write_bytes(b"fixture")
        jobs.write(ledger.file,dict(request_id="discard",phase="verified",receipt_sha256=wanted,
                 receipt_file=evidence.name,branch="test"))
        evidence.write_bytes(b"damaged preserved evidence")
        upstream=(jobs.sha(ledger.file),jobs.sha(candidate),jobs.sha(evidence))
        with patch.object(ledger,"verified_inputs",return_value=({}, {}, candidate)):
            with self.assertRaises(jobs.Failure) as e:ledger.cancel(wanted)
        self.assertEqual(e.exception.code,"CONFLICT")
        self.assertEqual(upstream,(jobs.sha(ledger.file),jobs.sha(candidate),jobs.sha(evidence)))
        self.assertEqual(jobs.read(ledger.file)["phase"],"verified")

    def test_eligible_image_types(self):
        from types import SimpleNamespace as NS
        def image(kind, count=0, nbytes=0):
            return NS(source=kind, name="sample", packed_files=[1]*count,
                      packed_file=NS(size=nbytes) if count else None)
        check_images([image("GENERATED"),image("VIEWER"),image("FILE",1,128)])
        for item in (image("FILE"),image("FILE",1,0),image("FILE",2,100),
                     image("TILED",1,128),image("SEQUENCE"),image("MOVIE",1,128)):
            with self.subTest(kind=item.source), self.assertRaises(ValueError):check_images([item])

    def test_diagnostic_names_match_actual_number_of_layers(self):
        register_root(self.d,"plan"); os.environ["SURFACE_PRIVATE_COMPOSE_JOBS"]=str(self.d)
        for n in (1,2):
            plan={"request":{"edit":{"layers":{"recipe":{"layers":[{}]*n}}}}}
            expected="base_color.png" if n==1 else "weight.png"
            self.assertEqual(api.view_files(plan),{"front.png","left.png","right.png","roughness.png",expected})

    def test_private_links_and_request(self):
        file=self.d/"input";file.write_bytes(b"x");file.chmod(0o600)
        os.link(file,self.d/"linked")
        with self.assertRaises(ValueError):private(self.d)
        for val in ({"schema":"surface.request.v1","edit":{"op":"build"}},
                    {"schema":"surface.request.v2","edit":{"op":"retouch"}}):
            with self.assertRaises(ValueError):check_request(val)
if __name__=="__main__":unittest.main()
