"""Reproduce a frozen work-copy experiment. Each run requires an unused trial name."""
import argparse
from copy import deepcopy
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
sys.dont_write_bytecode=True
HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]
sys.path.insert(0,str(ROOT/"tools"))

from surface_workflow.jobs import read, write, digest, require, sha
from surface_workflow.rebind import revision, validate_final

AUDIT=ROOT/"runtime/audit/material-b3-rebind-20261217"
EXE=AUDIT/"target/release/surface-rebind.exe"
ORIGINAL=ROOT/"work/hsw-white-20261213/02-drill-study/validation20/commands/38-game.blend"
FROZEN="0eb691276d7d16ba5fdef18ee560c62aea74d6a40255af904a180c575d536f20"
SUBJECT="Assist grip"
WIDE="Assist grip wide"
FLAGS=["--background","--factory-startup","--disable-autoexec","--offline-mode","--threads","2",
       "--python-exit-code","1"]


def environment(root):
    env={k:v for k,v in os.environ.items() if not k.startswith(
        ("BLENDER_USER_","BLENDER_SYSTEM_","PYTHONHOME","PYTHONPATH","BLENDERCTL_BLENDER_ROOT"))}
    for key,sub in dict(TEMP="tmp",TMP="tmp",TMPDIR="tmp",BLENDER_USER_RESOURCES="prefs",
                        BLENDER_USER_CONFIG="prefs/config",BLENDER_USER_DATAFILES="prefs/datafiles",
                        BLENDER_USER_SCRIPTS="prefs/scripts",BLENDER_USER_EXTENSIONS="prefs/extensions",
                        BLENDER_USER_CACHE="cache").items():
        p=root/sub
        p.mkdir(exist_ok=True,parents=True)
        env[key]=str(p)
    env.update(PYTHONDONTWRITEBYTECODE="1",OMP_NUM_THREADS="2",OPENBLAS_NUM_THREADS="1")
    return env


def cli(root,label,*args,reject=False):
    cmd=["pwsh","-NoProfile","-File",ROOT/"blenderctl.ps1","--jobs-dir",root/"jobs",
         "--timeout","240",*args]
    start=time.monotonic()
    proc=subprocess.run(cmd,cwd=ROOT,env=environment(root),capture_output=True,timeout=360)
    path=root/(label+".json")
    with path.open("xb") as out:
        out.write(proc.stdout)
    if proc.stderr:
        with (root/(label+".stderr")).open("xb") as out:
            out.write(proc.stderr)
    result=read(path)
    if reject:
        require(proc.returncode and not result["ok"] and "unresolved native edits" in
                result["error"]["message"],str(result)[:500])
        return result
    require(not proc.returncode and result.get("ok"),f"{label}: {result.get('error')}")
    print(label,round(time.monotonic()-start,2),flush=True)
    return result["data"]


def run(root,label,spec):
    path=root/(label+".request.json")
    if isinstance(spec,Path):
        path=spec
    else:
        write(path,spec)
    data=cli(root,label,"surface","run","--request",path,"--request-id",label)
    require(data["phase"]=="verified" and data["receipt"]["report"]["independent_reopen"],
            f"{label}: not verified")
    r=data["receipt"]
    require(data["request_id"]==r["permit"]["request_id"]==label and
            data["job_id"]==r["permit"]["job_id"] and digest(r)==data["receipt_sha256"],
            "wrong transaction receipt")
    require(sha(r["candidate"])==r["candidate_sha256"],"candidate hash mismatch")
    return r


def process(blender,env_root,src,log,script,*args):
    capture = script == "worker.py" and args[0] == "snapshot"
    with log.open("xb") as stream:
        proc=subprocess.run([blender,*FLAGS,src,"--python",HERE/script,"--",*args],cwd=env_root,
            env=environment(env_root),stdout=subprocess.PIPE if capture else stream,
            stderr=subprocess.STDOUT,timeout=300)
        if capture:
            stream.write(proc.stdout)
    require(proc.returncode==0, str(log)+": "+log.read_text("utf8","replace")[-1300:])
    if capture:
        stamps = re.findall(rb"(?m)^SURFACE_REBIND_SNAPSHOT ([0-9a-f]{64})\r?$", proc.stdout)
        require(len(stamps)==1,"missing or ambiguous cold worker digest")
        return stamps[0].decode("ascii")


def worker(blender,root,src,mode,output,*args):
    stamp=process(blender,root,src,output/(mode+".log"),"worker.py",mode,output,*args)
    print(output.name,mode,flush=True)
    return stamp


def snap(blender,root,r,name,tag):
    dest=root/tag
    dest.mkdir()
    write(dest/"input.json",dict(receipt=r,object=name,slot=1))
    stamp=worker(blender,root,r["candidate"],"snapshot",dest,dest/"input.json")
    return read(dest/"snapshot.json",stamp),stamp


def change(r,name,old,new,branch,edits,upgrades=None):
    return revision(r,obj=name,slot=1,material=old,name=new,branch=branch,
                    edits=edits,upgrades=upgrades or {})


def edit(value):
    return dict(op="pin",id="strength",site="mask",origin="operator",value=value)


def check_chain(initial,pinned,fresh,half,release):
    for left,right in ((initial,pinned),(fresh,half),(half,release)):
        for key in ("others","journal"):
            require(left[key]==right[key],key+" changed during revise")
        for key in ("add","erase","guard","contact","coverage"):
            require(left["author"]["map_hashes"][key]==right["author"]["map_hashes"][key],
                    key+" changed during revise")
    for obj,want in ((initial,1),(pinned,0),(fresh,0),(half,.5),(release,1)):
        f=obj["author"]["family"]
        require(f["strength"]==want and obj["grip"]["geometry"]["protected_violations"]==0,
                "wrong strength or guard leak")
        if want==0:
            require(obj["grip"]["maps"]["weight"]["nonzero"]==0,"zero-strength leak")
        else:
            require(obj["grip"]["maps"]["weight"]["nonzero"]>0,"missing grip effect")
        require(obj["others"]["faces"]==9726 and obj["others"]["slots"]==59 and
                obj["active"]==obj["render"]=="GuideUV","unexpected trial geometry")
    require(not release["author"]["family"]["record"]["mask"]["pins"] and
            release["author"]["family"]["roughness"]==.1 and
            release["author"]["family"]["falloff"]==5,"resume did not update")
    for key in ("add","erase","coverage","baseline"):
        require(initial["author"]["map_hashes"][key]!=release["author"]["map_hashes"][key],
                "old raster reused: "+key)


def trial(out):
    require(sha(ORIGINAL)==FROZEN,"changed original")
    root=out/"builds"
    root.mkdir()
    discovery=cli(root,"discovery","discover","--product","surface","--actions")
    blender=discovery["selected_blender"]["file"]
    require(discovery["selected_blender"]["version"]=="5.3.0","wrong Blender")
    src=root/"game-copy.blend"
    shutil.copyfile(ORIGINAL,src)
    for key in ("initial","wide"):
        worker(blender,root,src,key,root)
        inventory=root/(key+"-cold")
        inventory.mkdir()
        worker(blender,root,root/(key+".blend"),"inventory",inventory,root/(key+".json"))
    r=run(root,"apply",root/"apply.request.json")
    initial,_=snap(blender,root,r,SUBJECT,"before")
    require(initial["others"]==read(root/"initial-cold/protected.json"),"assignment drift after apply")
    pinned_r=run(root,"pin",change(r,SUBJECT,"Grip initial","Grip pinned","pin",[edit(0)],
         dict(mask=dict(revision=2,values=dict(falloff=4)),
              material=dict(revision=2,values=dict(roughness=.12)))))
    pinned,donor_sha=snap(blender,root,pinned_r,SUBJECT,"donor")
    wide=read(root/"wide.json")
    sp=root/"donor/snapshot.json"
    chart=read(root/"chart.json")
    plan=dict(snapshot=str(sp),snapshot_sha256=donor_sha,target=wide,chart=chart,
              chart_sha256=digest(chart),engine_sha256=sha(EXE))
    write(root/"plan.json",plan)
    negative=root/"negative"
    negative.mkdir()
    worker(blender,root,wide["source"],"negative",negative,root/"plan.json")
    worker(blender,root,pinned_r["candidate"],"drift",negative,pinned_r["candidate_sha256"])
    drift=change(pinned_r,SUBJECT,"Grip pinned","Unsafe","drift",[edit(.5)])
    drift.update(source=str(negative/"same-name-drift.blend"),expected_sha256=sha(negative/"same-name-drift.blend"))
    write(negative/"stale.request.json",drift)
    cli(root,"stale","surface","plan","--request",negative/"stale.request.json",reject=True)
    mapped=root/"mapped"
    mapped.mkdir()
    worker(blender,root,wide["source"],"transfer",mapped,root/"plan.json")
    require(not (mapped/"pending.json").exists(),"positive branch was blocked")
    staged=read(mapped/"staged.json")
    base=run(root,"inherit",mapped/"compose.request.json")
    changes=staged["next_edit"]
    zero_r=run(root,"restore",change(base,WIDE,"Grip inherited","Grip restored","restore",
         changes["edits"],changes["upgrades"]))
    restore_sha=digest(zero_r)
    fresh,fresh_sha=snap(blender,root,zero_r,WIDE,"rebound")
    require(fresh["others"]==read(root/"wide-cold/protected.json"),"assignment drift after transfer")
    write(root/"verified.json",validate_final(pinned,staged,fresh,
          restore_receipt_sha256=restore_sha,fresh_sha256=fresh_sha))

    # Simulate a relocation without the previous jobs, work copies, generated
    # PNGs, source .blend, inspector snapshot, transfer chart or private drafts.
    receiver=out/"receiver"
    receiver.mkdir()
    only=receiver/"only.blend"
    shutil.copyfile(zero_r["candidate"],only)
    require(sha(only)==zero_r["candidate_sha256"],"relocation drift")
    isolated=deepcopy(zero_r)
    isolated["candidate"]=str(only)
    held=out/"builds-offline"
    require(not held.exists() and root.resolve().parent==held.resolve().parent==out.resolve()
            and out.parent.resolve()==AUDIT.resolve() and not root.is_symlink()
            and not root.is_junction(),"unsafe detachment")
    root.rename(held)
    try:
        missing=[str(q) for q in (root,src,sp,pinned_r["candidate"],zero_r["candidate"],
                                 mapped/"maps/weight.png",root/"chart.json")]
        require(all(not Path(q).exists() for q in missing),"source still accessible")
        write(receiver/"offline.json",dict(missing=missing,only_sha256=sha(only)))
        half_r=run(receiver,"half",change(isolated,WIDE,"Grip restored","Grip half","half",[edit(.5)]))
        half,_=snap(blender,receiver,half_r,WIDE,"edited")
        # Separate branch from the detached zero, release the actual local pin and upgrade again.
        release_r=run(receiver,"release",change(isolated,WIDE,"Grip restored","Grip resumed","release",
            [dict(op="release",site="mask",id="strength")],
            dict(mask=dict(revision=3,values=dict(falloff=5)),
                 material=dict(revision=3,values=dict(roughness=.1)))))
        release,_=snap(blender,receiver,release_r,WIDE,"resumed")
        require(all(not Path(q).exists() for q in missing) and sha(only)==zero_r["candidate_sha256"],
                "receiver wrote a missing source")
        check_chain(initial,pinned,fresh,half,release)
        write(receiver/"offline-checked.json",dict(absent=missing,half=half_r,release=release_r))
    finally:
        require(not root.exists() and held.resolve().parent==out.resolve() and
                not held.is_symlink() and not held.is_junction(),"restore path changed")
        held.rename(root)
    require(sha(ORIGINAL)==FROZEN and sha(src)==FROZEN and sha(sp)==plan["snapshot_sha256"]
            and sha(wide["source"])==wide["sha256"] and sha(EXE)==plan["engine_sha256"],
            "frozen input changed")
    cases={}
    for label,s in (("original",root/"before"),("zero",root/"rebound"),
                    ("half",receiver/"edited"),("release",receiver/"resumed")):
        raw=read(s/"snapshot.json")
        ref=raw["source"]
        rec=ref["receipt"]
        require(sha(rec["candidate"])==rec["candidate_sha256"],"changed candidate")
        cases[label]=dict(snapshot=str(s/"snapshot.json"), object=ref["object"],
                          file=rec["candidate"],sha256=rec["candidate_sha256"])
    write(out/"cold.json",dict(cases=cases,blender=blender,original_sha256=FROZEN,
          rebind_sha256=sha(EXE),core_sha256=sha(HERE.parent/"native/target/release/surface-core.exe")))


def render(out):
    index=read(out/"cold.json")
    for label,case in index["cases"].items():
        dest=out/"renders"/label
        dest.mkdir(parents=True)
        snap=read(Path(case["snapshot"]))
        xy=snap["body"]["probes"][2]
        point,=[p for p in snap["grip"]["probes"] if p["xy"]==xy]
        process(index["blender"],dest,case["file"],dest/"render.log","render.py",dest,
                case["object"],label,case["sha256"],*map(str,point["world_mm"]))
        print(label,"Cycles",flush=True)


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--batch",required=True)
    opts=parser.parse_args()
    require(bool(re.fullmatch(r"[a-z][a-z0-9_-]{0,31}",opts.batch)),"invalid trial name")
    out=AUDIT/opts.batch
    out.mkdir()
    trial(out)
    render(out)
    from measure import verify
    verify(out)
