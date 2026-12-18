"""CLI integration on the frozen three-session handoffs. Does not auto-approve renders."""
import argparse
from copy import deepcopy
from pathlib import Path
import json
import shutil
import subprocess
import sys

MODULE=Path(__file__).resolve().parents[2]
ROOT=MODULE.parents[1]
sys.path.insert(0,str(ROOT/"tools"))
from surface_workflow.jobs import read, write, sha

AUDIT=ROOT/"runtime/audit"
GEOMETRY=AUDIT/"material-b2-grip-20261217/trial03"
LAYERS=AUDIT/"material-b2-layers-20261217/release01"


def request(part):
    source=GEOMETRY/(part+".blend")
    base=read(MODULE/"layers/minimal.json")
    base["recipe"].update(uv="FinishUV",registration=part+".asset")
    grip=read(GEOMETRY/(part+".spec.json"))
    grip["parameters"]=dict(strength=1,falloff=3)
    return dict(schema="surface.request.v2",branch="cabinet",generation=0,object="Case_B",
                slot=0,source=str(source),expected_sha256=sha(source),expected_material=None,
                edit=dict(op="compose",name=part+" Paint",layers=base,grip=grip,target_roughness=.15,
                          modes=dict(material="linked",mask="linked")))


def revise(src,old,new,edits,upgrades):
    r=src["receipt"]
    return dict(schema="surface.request.v2",branch="revision",generation=0,object="Case_B",slot=0,
                source=r["candidate"],expected_sha256=r["candidate_sha256"],expected_material=old,
                edit=dict(op="revise", name=new, expected_record=r["report"]["family"]["record_sha256"],
                          edits=edits,upgrades=upgrades))


def run(out,large=False):
    out.mkdir(parents=True)
    def call(label,*args,fail=False):
        cmd=[shutil.which("pwsh"),"-NoProfile","-File",str(ROOT/"blenderctl.ps1"),
             "--jobs-dir",out,"--timeout","240","surface",*args]
        p=subprocess.run(cmd,cwd=ROOT,capture_output=True,timeout=720)
        result=json.loads(p.stdout.decode("utf-8-sig"))
        write(out/(label+".json"),result)
        print(label,result["error"] or "ok",flush=True)
        assert result["ok"]==bool(not p.returncode) and result["ok"]!=fail
        if fail:
            assert not list((out/"surface/requests"/("id-"+label)).glob("*/candidate.blend"))
            return result["error"]["message"]
        return result["data"]

    def submit(label,request,fail=False):
        path=out/(label+".request.json")
        write(path,request)
        return call(label,"run","--request",path,"--request-id",label,fail=fail)

    call("describe","describe")
    seed=request("B1")
    req=out/"compose.request.json"
    write(req,seed)
    plan=call("plan","plan","--request",req)
    args=["run","--plan",plan["plan"],"--expected-sha256",plan["plan_sha256"],"--request-id","compose"]
    built=call("compose",*args)
    assert built==call("verify","verify","--request-id","compose")
    replay=call("replay",*args)
    assert replay.pop("replay") and replay==built
    result=built["receipt"]
    target=Path(result["candidate"])
    view=call("observe","observe","--request-id","compose")
    assert all(sha(i["path"])==i["sha256"] for i in view["images"])
    guard=out/"edge"
    subprocess.run([sys.executable,"-B",Path(__file__).with_name("guard.py"),"--candidate",target,
                    "--out",guard],check=True,cwd=ROOT,timeout=180)
    edge=read(guard/"receipt.json")
    assert edge["ok"] and not edge["boundary"]["leaks"] and not edge["boundary"]["lost"]
    assert sha(target)==edge["candidate_sha256"]==result["candidate_sha256"]
    assert sha(seed["source"])==seed["expected_sha256"]

    missing=deepcopy(seed)
    missing["edit"]["grip"]["bindings"].update(contact="missing",guard="missing")
    msg=submit("missing",missing,True)
    assert "contact" in msg and "guard" in msg
    pin=dict(op="pin",site="mask",id="strength",value=0,origin="user")
    change=dict(material=dict(revision=2,values=dict(roughness=.1)),mask=dict(revision=2,values=dict(falloff=5)))
    modified=submit("upgrade",revise(built,"B1 Paint","Upgrade",[pin],change))
    f=modified["receipt"]["report"]["family"]
    assert (f["roughness"],f["strength"],f["falloff"])==(.1,0,5) and f["mask"]["pins"]==["strength"]
    assert f["mask"]["revision"]==f["material"]["revision"]==2
    conflict=revise(modified,"Upgrade","Conflict",[],dict(mask=dict(revision=3,values=dict(strength=.6))))
    assert "CONFLICT" in submit("conflict",conflict,True)
    release=revise(modified,"Upgrade","Local",[dict(op="release",site="mask",id="strength")],{})
    redone=submit("release",release)
    assert redone["receipt"]["report"]["family"]["strength"]==1
    for version in (built,modified,redone):
        rc=version["receipt"]
        assert sha(rc["candidate"])==rc["candidate_sha256"]
    def snapshot(d):
        return read(Path(d["receipt"]["candidate"]).parent/"plan.json")["observation"]["map_hashes"]
    for key in ["add","erase","guard","contact","coverage"]:
        assert snapshot(built)[key]==snapshot(modified)[key]==snapshot(redone)[key]
    assert snapshot(built)["weight"]!=snapshot(modified)["weight"]!=snapshot(redone)["weight"]

    plain=request("B0")
    plain["edit"].pop("modes")
    independent=submit("independent",plain)
    assert independent["receipt"]["report"]["family"]["mask"]["mode"]=="independent"
    submit("unlinked",revise(independent,"B0 Paint","Unauthorized",[],change),True)
    original=AUDIT/"material-b-receiver-20261217/input64/fixture.blend"
    ten=dict(seed,object="Case_A",source=str(original),expected_sha256=sha(original),
             edit=dict(op="compose",name="Ten",layers=read(LAYERS/"ten.input.json")))
    built10=submit("ten",ten)
    assert len(built10["receipt"]["report"]["routes"])==14
    ti=call("inspect","inspect",built10["receipt"]["candidate"],"--expected-sha256",
            built10["receipt"]["candidate_sha256"],"--object","Case_A")
    s=ti["target"]["surface"]
    assert len(s["images"])==10 and not s["issues"] and not s["changes"] and s["unbound"]

    if large:
        plain["edit"]["grip"]["size"]=[2048,2048]
        high=submit("large",plain)
        assert high["receipt"]["report"]["independent_reopen"]
    write(out/"passed.json",dict(first=result,upgraded=modified["receipt"],released=redone["receipt"],
          large=large,ten=built10["receipt"],review=view["review"],edge=edge["candidate_sha256"]))


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--out",type=Path,required=True)
    parser.add_argument("--large",action="store_true")
    opts=parser.parse_args()
    run(opts.out.resolve(),opts.large)
