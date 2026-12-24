# SPDX-License-Identifier: GPL-3.0-or-later
"""Private Linux checkpoints over the original, checked, single-object Compose CLI.
Does not accept/publish an artist branch or recover an interrupted native write."""
import argparse, fcntl, json, os, re, stat, subprocess, sys, tempfile
from pathlib import Path
from contextlib import contextmanager

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
sys.dont_write_bytecode=True
sys.path[:0]=[str(HERE),str(ROOT/"tools")]
from project_cli import private
from inspect_object import snapshot
from mesh_pair_bake_new import pinned,pair_resources
from surface_workflow.jobs import require,write,read,sha,encode,digest,_pairs
from surface_workflow.linux_compose import check_request

def original(req):
    return list(snapshot(req["source"],cap=128<<20))

def file_id(p):
    st=p.stat()
    require(p.is_absolute() and p.resolve(strict=True)==p and stat.S_ISREG(st.st_mode)
            and os.access(p,os.X_OK),"Expected a direct trusted executable")
    return [str(p),st.st_dev,st.st_ino,st.st_mode,st.st_size,st.st_mtime_ns,sha(p)]

def tool_ids(a):
    # Bind the executable wrapper and repository-side dispatch, worker, shader and
    # inspection implementations; native binaries are pinned separately. Never follow
    # a symlink into an unrelated installation or traverse Cargo build products.
    files=[ROOT/"blenderctl"]
    for base in (ROOT/"tools/blenderctl",ROOT/"tools/surface_workflow",HERE):
        for path,dirs,names in os.walk(base):
            dirs[:]=sorted(x for x in dirs if x not in {"target","__pycache__",".git","tests"})
            for name in sorted(names):
                f=Path(path)/name
                if f.suffix in {".py",".json",".toml"}:
                    require(not f.is_symlink(),"Linked implementation source")
                    files.append(f)
    return [file_id(a.blender),file_id(a.core),digest([[str(f.relative_to(ROOT)),sha(f)] for f in sorted(files)])]

def project_request(t,path,key):
    return dict(t,schema="surface.request.v2",source=str(path),expected_sha256=key,branch="compose-chain",generation=0)

def manifest(a):
    b=pinned(a.request,".json",a.expected_sha256,1<<20);r=json.loads(b.decode("utf-8-sig"),object_pairs_hook=_pairs);encode(r)
    require(type(r)is dict and set(r)=={"schema","source","targets"} and r["schema"]=="surface.compose-batch.v1","Expected surface.compose-batch.v1")
    src=r["source"]
    require(type(src)is dict and set(src)=={"path","sha256"} and re.fullmatch("[a-f0-9]{64}",src["sha256"]),"Expected pinned trusted original")
    require(type(r["targets"])is list and 2<=len(r["targets"])<=8,"Use two to eight independent target meshes")
    names=set();materials=set()
    for t in r["targets"]:
        require(type(t)is dict and set(t)=={"object","slot","expected_material","edit"} and
                type(t["slot"])is int and t["slot"]==0 and t["expected_material"] is None,
                "Use empty slot 0 on each object")
        for x in [t["object"],t["edit"]["name"]]:require(type(x)is str and x.strip()==x and x.isprintable() and 0<len(x.encode())<=63,"Use exact bounded names")
        require(t["object"] not in names and t["edit"]["name"] not in materials,"Duplicate target or material")
        names.add(t["object"]);materials.add(t["edit"]["name"])
        check_request(project_request(t,src["path"],src["sha256"]))
    return r

@contextmanager
def own_root(root):
    private(root)
    fd=os.open(root,os.O_RDONLY|os.O_DIRECTORY|os.O_CLOEXEC|os.O_NOFOLLOW)
    try:
        try: fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError as e:raise ValueError("Same batch is already running") from e
        same=lambda s:(s.st_dev,s.st_ino)
        ident=same(os.fstat(fd));require(ident==same(root.stat(follow_symlinks=False)),"Batch root changed")
        yield list(ident)
        require(ident==same(root.stat(follow_symlinks=False)),"Batch root changed")
    finally:os.close(fd)

def call(a,jobs,action,*args):
    cmd=[str(ROOT/"blenderctl"),"surface-project","--jobs",str(jobs),"--blender",str(a.blender),"--core",str(a.core),action,*map(str,args)]
    p=subprocess.run(cmd,capture_output=True,text=True,timeout=720)
    require(not p.returncode,"Native "+action+" refused: "+(p.stdout+p.stderr)[-1500:])
    row=json.loads(p.stdout);require(row["ok"],"Native project request did not succeed");return row["data"]

def save(s,f):
    write(f,s,replace=f.exists())
    fd=os.open(f.parent,os.O_RDONLY|os.O_DIRECTORY)
    try:os.fsync(fd)
    finally:os.close(fd)

def result(s,f,replay=False):
    return dict(phase=s["phase"],state_sha256=sha(f),request_sha256=s["request_sha256"],
        completed=len(s["steps"]),total=s["total"],steps=s["steps"],pending=s["pending"],final=s["final"],replay=replay,
        accepted=False)

def guards(a,folder,s,req,ident):
    require(s["root"]==ident and s["request_bytes_sha256"]==sha(folder/"request.json") and
            s["original_identity"]==original(req) and s["tools"]==tool_ids(a),"Batch source, root, request or executable changed")
    require(s["total"]==len(req["targets"]) and len(s["steps"])<=s["total"],"Invalid chain length")
    previous=req["source"];jobs=folder/"jobs"
    for idx,x in enumerate(s["steps"]):
        require(x["id"]=="slot-%02d"%idx and x["from"]==previous and x["target"]==req["targets"][idx]["object"],"Broken input/target chain")
        require(Path(x["plan"]).parent==jobs/"surface/plans" and read(x["plan"],x["plan_sha256"])["request"]==project_request(req["targets"][idx],previous["path"],previous["sha256"]),"Stored target plan differs")
        st=call(a,jobs,"lookup",x["id"]);receipt=st["receipt"]
        require(st["phase"]=="verified" and st["receipt_sha256"]==x["receipt_sha256"] and
                st["supplied_plan"]==x["plan_sha256"] and receipt["permit"]["instance_id"]==x["instance_id"] and
                receipt["candidate"]==x["candidate"]["path"] and receipt["candidate_sha256"]==x["candidate"]["sha256"] and
                sha(Path(receipt["candidate"]))==receipt["candidate_sha256"],"Saved step or verified candidate changed")
        previous=x["candidate"]
    if s["final"]:require(s["phase"]=="verified" and s["final"]["candidate"]==previous and len(s["steps"])==s["total"]
                         and sha(folder/"final-proof.json")==s["final"]["proof_sha256"],"Final proof changed")
    return previous

def plan(a,folder,ident):
    req=manifest(a)
    require(not Path(req["source"]["path"]).is_relative_to(a.jobs) and not a.request.is_relative_to(a.jobs),"Keep original inputs outside the new batch directory")
    if folder.exists():
        s=read(folder/"state.json")
        require(s["request_sha256"]==a.expected_sha256,"Batch directory already belongs to a different request")
        guards(a,folder,s,read(folder/"request.json"),ident)
        return result(s,folder/"state.json",True)
    require(not any(a.jobs.iterdir()),"Start in a new, empty, private batch directory")
    pair_resources(a.jobs,128);identity=original(req);tools=tool_ids(a)
    with tempfile.TemporaryDirectory(dir=a.jobs,prefix=".plan-") as temp:
        work=Path(temp)/"new";work.mkdir(mode=0o700)
        # Prevalidate every target against the SAME original before any candidate can be written.
        pre=Path(temp)/"preflight";pre.mkdir(mode=0o700)
        for i,t in enumerate(req["targets"]):
            path=Path(temp)/("check-%02d.json"%i);write(path,project_request(t,req["source"]["path"],req["source"]["sha256"]))
            call(a,pre,"plan",path)
        require(not list(pre.rglob("candidate.blend")) and original(req)==identity,"Preflight changed origin")
        (work/"jobs").mkdir(mode=0o700);qsha=write(work/"request.json",req)
        s=dict(root=ident,phase="ready",request_sha256=a.expected_sha256,request_bytes_sha256=qsha,
            original_identity=identity,tools=tools,total=len(req["targets"]),steps=[],pending=None,final=None)
        save(s,work/"state.json");work.rename(folder)
    return result(s,folder/"state.json")

def final_check(a,folder,s,req,previous):
    # Fresh read-only inspection happens twice for EACH final target, not just the last writer.
    reports=[]
    with tempfile.TemporaryDirectory(dir=folder,prefix=".verify-") as tmp:
        for i,(target,step) in enumerate(zip(req["targets"],s["steps"])):
            q=Path(tmp)/("r-%02d.json"%i);out=Path(tmp)/("o-%02d.json"%i)
            key=write(q,dict(schema="surface.inspect-object.v1",source=previous,object=target["object"]))
            cp=subprocess.run([str(ROOT/"blenderctl"),"surface-local","inspect-object","--request",str(q),
                "--expected-sha256",key,"--blender",str(a.blender),"--output",str(out)],capture_output=True,text=True,timeout=550)
            require(not cp.returncode,"Final named inspection failed: "+(cp.stdout+cp.stderr)[-1200:])
            report=read(out);mat=report["object_report"]["slots"][0]["material"];native=mat["native_surface"]
            require(report["source_sha256"]==previous["sha256"] and report["request_sha256"]==key and
                    mat["name"]==target["edit"]["name"] and native["status"]=="verified_native_record" and
                    native["detail"]["kind"]=="layers" and native["detail"]["geometry_checked"] and
                    native["detail"]["instance_id"]==step["instance_id"],"Final material, instance or geometry did not match")
            reports.append(dict(object=target["object"],material=mat["name"],instance_id=step["instance_id"],
                uv=target["edit"]["layers"]["recipe"]["uv"],object_report_sha256=digest(report["object_report"]),
                independent_read_count=len(set(report["fresh_processes"]))))
    require(original(req)==s["original_identity"] and sha(Path(previous["path"]))==previous["sha256"],"Final candidate or source changed")
    return dict(source=req["source"],candidate=previous,targets=reports,accepted=False)

def finish(a,folder,s,req,previous):
    proof=final_check(a,folder,s,req,previous);pf=folder/"final-proof.json"
    if pf.exists():require(read(pf)==proof,"Existing final proof differs; never overwrite")
    else:write(pf,proof)
    s["final"]=dict(candidate=previous,proof_sha256=sha(pf));s["phase"]="verified";save(s,folder/"state.json")

def advance(a,folder,s,req,previous):
    f=folder/"state.json";jobs=folder/"jobs"
    if s["final"]:return result(s,f,True)
    for ix in range(a.max_steps):
        i=len(s["steps"]);t=req["targets"][i];rid="slot-%02d"%i
        # Re-use exactly the persisted native plan and ID; never scan for or adopt orphaned candidates.
        if not s["pending"]:
            pair_resources(folder,128)
            with tempfile.TemporaryDirectory(dir=folder,prefix=".request-") as tmp:
                q=Path(tmp)/"r.json";write(q,project_request(t,previous["path"],previous["sha256"]))
                pl=call(a,jobs,"plan",q)
            s["pending"]={"id":rid,"from":previous,"plan":pl["plan"],"plan_sha256":pl["plan_sha256"]}
            s["phase"]="armed";save(s,f)
        w=s["pending"];require(w["id"]==rid and w["from"]==previous and Path(w["plan"]).parent==jobs/"surface/plans" and
            read(w["plan"],w["plan_sha256"])["request"]==project_request(t,previous["path"],previous["sha256"]),"Armed input changed")
        if a.action=="prepare-next":return result(s,f)
        pair_resources(folder,128)
        run=call(a,jobs,"run",rid,w["plan"],w["plan_sha256"])
        require(run["phase"]=="verified","Native write is incomplete; preserve its ledger, do not adopt or restart it")
        st=call(a,jobs,"verify",rid);rr=st["receipt"]
        require(st["receipt_sha256"]==run["receipt_sha256"] and st["phase"]=="verified" and rr["report"]["independent_reopen"]
                and sha(Path(rr["candidate"]))==rr["candidate_sha256"],"Independent native verification failed")
        new=dict(path=rr["candidate"],sha256=rr["candidate_sha256"])
        s["steps"].append(dict(id=rid,target=t["object"],slot=t["slot"],plan=w["plan"],plan_sha256=w["plan_sha256"],from_=previous,
                    receipt_sha256=st["receipt_sha256"],instance_id=rr["permit"]["instance_id"],candidate=new))
        s["steps"][-1]["from"]=s["steps"][-1].pop("from_")
        require(original(req)==s["original_identity"],"Original changed during step")
        s["pending"]=None;s["phase"]="paused";save(s,f);previous=new
        if len(s["steps"])==s["total"]:break
    if len(s["steps"])==s["total"]:
        finish(a,folder,s,req,previous)
    return result(s,f)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--jobs",type=Path,required=True);p.add_argument("--blender",type=Path,required=True);p.add_argument("--core",type=Path,required=True)
    c=p.add_subparsers(dest="action",required=True);s=c.add_parser("plan");s.add_argument("request",type=Path);s.add_argument("expected_sha256")
    c.add_parser("status")
    for n in ("advance","resume","prepare-next"):
        k=c.add_parser(n);k.add_argument("expected_state");k.add_argument("--max-steps",type=int,choices=range(1,9),default=1,metavar="1..8")
    a=p.parse_args();os.umask(0o077);require(sys.platform=="linux","Linux only")
    with own_root(a.jobs) as ident:
        d=a.jobs/"batch";f=d/"state.json"
        if a.action=="plan":r=plan(a,d,ident)
        else:
            require(f.is_file(),"No registered batch")
            if a.action!="status":require(re.fullmatch("[a-f0-9]{64}",a.expected_state),"Expected exact current batch state digest")
            s=read(f,None if a.action=="status" else a.expected_state);req=read(d/"request.json",s["request_bytes_sha256"])
            previous=guards(a,d,s,req,ident)
            if a.action=="status":r=result(s,f)
            elif len(s["steps"])==s["total"] and not s["final"]:
                finish(a,d,s,req,previous);r=result(s,f)
            else:r=advance(a,d,s,req,previous)
    print(json.dumps(r,ensure_ascii=False,allow_nan=False))

if __name__=="__main__":
    try:main()
    except Exception as e:sys.exit(str(e))

