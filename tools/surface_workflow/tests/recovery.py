"""Interrupt only our own disposable CLI process. Never interrupt a Blender worker."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import uuid

HERE = Path(__file__).resolve().parent
TOP = HERE.parents[2]
sys.path.insert(0, str(TOP/"tools"))
sys.path.insert(0, str(HERE/"receiver"))
from isolated import discover, new_root
from surface_workflow.api import Ledger
from surface_workflow.jobs import Runtime, read, write, sha, lock


def test_interruption(root, blender, stage):
    class Interrupted(Runtime):
        def native(self, op, **kwargs):
            if op == "freeze" and stage == "planning":
                os._exit(87)
            return super().native(op, **kwargs)

        def host(self, mode, *args, **kwargs):
            if mode == "write" and stage == "registered":
                os._exit(87)
            data = super().host(mode, *args, **kwargs)
            if mode == "write" and stage == "written":
                os._exit(87)
            return data

    Ledger(Interrupted(str(blender),root,120),stage).run({"request":root/"request.json"})
    raise AssertionError("injection missed")


def run(root, fixture, blender):
    shell = shutil.which("pwsh") or shutil.which("powershell")
    commands = []

    def cli(*args, error=None):
        result = subprocess.run([shell,"-NoProfile","-File",str(TOP/"blenderctl.ps1"),
                                 "--jobs-dir",root,"surface",*args], cwd=TOP,
                                capture_output=True,timeout=180)
        response = json.loads(result.stdout.decode("utf-8-sig"))
        if error:
            assert not response["ok"] and result.returncode and response["error"]["code"]==error, response
        else:
            assert response["ok"] and result.returncode==0, response
        commands.append(dict(args=list(map(str,args)),result=response))
        write(root / f"cli-{len(commands):02d}.json", commands[-1])
        return response["data"]

    source=fixture/"fixture.blend"
    request=dict(schema="surface.request.v1", source=str(source), expected_sha256=sha(source),
                 branch="interrupt",generation=0, object="Case_A",slot=0,expected_material=None,
                 edit=dict(op="build",name="Interruption",strength=0.75,intake=str(fixture/"intake.json")))
    write(root/"request.json",request)
    write(root/"different.json",dict(request,edit=dict(request["edit"],strength=0)))
    checks={}
    for stage in ("planning","registered","written"):
        proc=subprocess.run([sys.executable,"-B",Path(__file__).resolve(),"--out",root,
                             "--inject",stage,"--blender",blender],timeout=180)
        assert proc.returncode==87
        rid=["--request-id",stage]
        first=cli("lookup",*rid)
        folder=root/"surface"/"requests"/("id-"+stage)
        expected="planning" if stage=="planning" else "registered"
        assert first["phase"]==expected
        assert len(list(folder.glob("*/candidate.blend")))==int(stage=="written")
        replay=cli("run",*rid,"--request",root/"request.json")
        assert replay["replay"] and replay["state_sha256"]==first["state_sha256"]
        cli("run",*rid,"--request",root/"different.json",error="CONFLICT")
        action="verify" if stage=="written" else "retry"
        recover=["recover",*rid,"--expected-sha256",first["state_sha256"],"--action",action]
        with lock(folder/"owner.lock"):
            cli(*recover,error="CONFLICT")
        if stage!="planning":
            with lock(folder/first["job_id"]/"worker.lock"):
                cli(*recover,error="CONFLICT")
        if stage=="written":
            cli("recover",*rid,"--expected-sha256",first["state_sha256"],
                "--action","retry",error="VALIDATION_FAILED")
        ready=cli(*recover)
        assert ready["phase"]=="verified" and ready["receipt"]["report"]["routes"]==14
        assert (first.get("job_id")==ready["job_id"])==(stage=="written")
        if stage=="registered":
            assert (folder/first["job_id"]/"revoked.json").is_file()
            assert not (folder/first["job_id"]/"permit.json").exists()
        assert len(list(folder.glob("*/candidate.blend")))==1
        assert ready["receipt"]["candidate_sha256"]==sha(ready["receipt"]["candidate"])
        cli(*recover,error="CONFLICT")
        assert ready==cli("lookup",*rid)
        checks[stage]=dict(before=first.get("job_id"), after=ready["job_id"],
                           candidates=1,receipt=ready["receipt_sha256"])
    assert not (root/"surface"/"heads").exists() and sha(source)==request["expected_sha256"]
    write(root/"passed.json",dict(stages=checks,public_commands=len(commands),unchanged=True))
    print(root/"passed.json")


if __name__ == "__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--fixture",type=Path)
    parser.add_argument("--out",required=True,type=Path)
    parser.add_argument("--inject",choices=("planning","registered","written"))
    parser.add_argument("--blender",type=Path)
    p=parser.parse_args()
    if p.inject:
        test_interruption(p.out,p.blender,p.inject)
    else:
        run(new_root(p.out),p.fixture.resolve(),discover())
