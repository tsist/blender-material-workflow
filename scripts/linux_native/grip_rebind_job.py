# SPDX-License-Identifier: GPL-3.0-or-later
"""Bounded Linux grip rebind for trusted, local, already-authored native projects.

This is a new candidate-only job. It neither accepts nor resumes an old
Windows-managed transfer. The immutable per-stage hashes are local evidence,
not authorization, old Windows receipts, or protection from the workstation owner.
"""
import argparse, fcntl, hashlib, json, os, re, stat, subprocess, sys, uuid
from pathlib import Path
from collections.abc import Mapping
from catalog_apply_new import copy_source
from mesh_pair_bake_new import pair_resources
from surface_workflow.jobs import require, Failure, encode, digest, sha, read, _pairs
from surface_workflow.tiling.posix_variant import directory, local, regular_at, checked_at

HERE=Path(__file__).resolve().parent
SCHEMA="surface.grip-local-transfer.v1"
STAGES=("registered","donor","map","compose","restore","cold")
DIRS=("source","donor-snapshot","mapped","composed","restored","independent")
MAX_FILE=128<<20

def hex_sha(s):return type(s)is str and re.fullmatch(r"[0-9a-f]{64}",s) is not None
def fields(obj,keys):return type(obj)is dict and set(obj)==set(keys.split())
def name(v):return type(v)is str and 0<len(v.encode())<=63 and v.isprintable()
def number(v):return type(v) in (float,int) and abs(v)<=100000
def chart(c):
    require(fields(c,"world_mm uv pairs"),"Expected explicit world/UV/face-corner chart")
    for key,h,w in (("world_mm",3,4),("uv",2,3)):
        m=c[key];require(type(m)is list and len(m)==h and
          all(type(r)is list and len(r)==w and all(number(v) for v in r) for r in m),
          "Invalid bounded affine matrix")
    pairs=c["pairs"]
    require(type(pairs)is list and 1<=len(pairs)<=4096,"Bounded explicit correspondence needed")
    for p in pairs:
        require(fields(p,"from to corners") and all(type(p[k])is int and 0<=p[k]<4096 for k in ("from","to"))
          and type(p["corners"])is list and len(p["corners"])==3
          and all(type(v)is int and 0<=v<=3 for v in p["corners"]),"Invalid corner correspondence")
    require(len({p["to"] for p in pairs})==len(pairs),"Repeated recipient face")
    return c

def request(path,key):
    p=local(path,".json")
    with directory(p.parent) as fd:raw=checked_at(fd,p.name,key,1<<20)
    q=json.loads(raw.decode("utf-8-sig"),object_pairs_hook=_pairs);encode(q)
    require(fields(q,"schema donor target chart chart_sha256 material_name") and q["schema"]==SCHEMA
        and name(q["material_name"]),"Invalid local grip request")
    d,t=q["donor"],q["target"]
    require(fields(d,"path sha256 object slot expected_record") and fields(t,"source sha256 object slot grip geometry fields"),
        "Both explicit projects, donor author record and recipient state are required")
    for x,k in ((d,"path"),(t,"source")):
        require(type(x[k])is str and hex_sha(x["sha256"]) and name(x["object"])
                and type(x["slot"])is int and 0<=x["slot"]<64,"Invalid project identity")
        local(x[k],".blend")
    require(all(hex_sha(k) for k in (d["expected_record"],t["geometry"],t["fields"],q["chart_sha256"]))
        and digest(chart(q["chart"]))==q["chart_sha256"],"Invalid frozen grip identity or chart")
    g=t["grip"]
    require(isinstance(g,dict) and set(g)<={"uv","size","bindings","anchor","anchors","parameters","site","mode","preset","probes"}
        and {"uv","size","bindings","anchor","anchors"}<=set(g) and name(g["uv"])
        and type(g["size"])is list and len(g["size"])==2 and all(type(v)is int and 1<=v<=512 for v in g["size"]),
        "Explicit bounded recipient size and grip profile required")
    require(fields(g["bindings"],"add erase contact guard coverage") and all(name(v) for v in g["bindings"].values())
        and len(set(g["bindings"].values()))==5 and name(g["anchor"])
        and type(g["anchors"])is list and len(g["anchors"])==1,"Invalid grip fields or anchor")
    return q,raw

def owned(path,limit=MAX_FILE):
    with directory(path.parent) as fd,regular_at(fd,path.name,limit) as (f,n):
        meta=os.fstat(f.fileno())
        require(meta.st_uid==os.geteuid() and meta.st_nlink==1 and 0<n<=limit,"Expected owned, single-link regular local file")
        h=hashlib.file_digest(f,"sha256").hexdigest()
    return h

def executable(path,key):
    p=Path(path);require(p.is_absolute() and p.resolve(strict=True)==p and p.is_file()
        and os.access(p,os.X_OK) and hex_sha(key) and sha(p)==key,"Trusted pinned executable required")
    with p.open("rb") as f:require(f.read(4)==b"\x7fELF","Require actual Linux ELF")
    return str(p)

def engine(a):
    result={}
    for key in ("blender","core","rebind"):
        val=getattr(a,key);digest0=getattr(a,key+"_sha256")
        result[key]=executable(val,digest0);result[key+"_sha256"]=digest0
    # Freeze all Python implementation files read by the worker, not just wrapper.
    root=HERE.parents[1]/"tools/surface_workflow"
    py={str(p):sha(p) for p in sorted(root.rglob("*.py")) if not p.is_symlink()}
    py.update({str(p):sha(p) for p in sorted(HERE.glob("*.py")) if not p.is_symlink()})
    launcher=HERE.parents[1]/"blenderctl"
    controls=[launcher]+list((HERE.parents[1]/"tools/blenderctl").glob("*.py"))
    require(all(p.is_file() and not p.is_symlink() for p in controls),"Direct public dispatch sources required")
    py.update({str(p):sha(p) for p in controls})
    result["python_sha256"]=digest(py)
    return result

def verify_engine(e):
    a=argparse.Namespace(**e);require(engine(a)==e,"Frozen native or Python implementation changed")

def job_path(s):
    p=Path(s);require(p.is_absolute() and p.name not in ("",".","..") and ".." not in p.parts
        and not str(s).startswith("//") and "\\" not in str(s),"Direct absolute job directory required")
    return p

def check_job(p,fd):
    st=os.fstat(fd);cur=p.lstat()
    require(stat.S_ISDIR(st.st_mode) and stat.S_IMODE(st.st_mode)==0o700 and st.st_uid==os.geteuid()
        and (st.st_dev,st.st_ino)==(cur.st_dev,cur.st_ino),"Wrong private Linux job directory")
def stage_files(d,idx):
    root=d/DIRS[idx];actual={}
    def walk(x):
        st=x.lstat();require(st.st_uid==os.geteuid() and not stat.S_ISLNK(st.st_mode),"Unsafe stage path")
        if stat.S_ISDIR(st.st_mode):
            for p in sorted(x.iterdir()):walk(p)
        else:
            require(stat.S_ISREG(st.st_mode),"Unexpected stage entry")
            actual[str(x.relative_to(d))]=owned(x)
    walk(root)
    if idx==0:
        for name0 in ("inputs.json","request.json"):actual[name0]=owned(d/name0,1<<20)
    must=("source/donor.blend","source/target.blend","inputs.json","request.json") if idx==0 else (
        "donor-snapshot/snapshot.json",) if idx==1 else (
        "mapped/proof.json","mapped/prepared.blend","mapped/compose.request.json") if idx==2 else (
        "composed/proof.json","composed/composed.blend") if idx==3 else (
        "restored/proof.json","restored/recipient.blend") if idx==4 else (
        "independent/verified.json","independent/recipient.blend","independent/expected.json")
    require(set(must)<=set(actual) and len(actual)<=128,"Incomplete or oversized stage evidence")
    if idx in (1,2,5):
        prefix="donor-snapshot/maps" if idx==1 else "mapped/maps" if idx==2 else "independent/verify-maps/seven"
        require({prefix+"/"+k+".png" for k in ("contact","guard","coverage","baseline","weight","add","erase")}<=set(actual),
                "Missing seven original native maps")
    return actual

def checkpoint(d,fd,i,e,prior,files):
    check_job(d,fd)
    # Flush real staged bytes and their directories before a durable commit.
    dirs={d}
    for rel in files:
        target=d/rel
        with directory(target.parent) as parent:
            f=os.open(target.name,os.O_RDONLY|os.O_NOFOLLOW,dir_fd=parent)
            try:os.fsync(f)
            finally:os.close(f)
        dirs.update(x for x in target.parents if x==d or x.is_relative_to(d))
    for folder in sorted(dirs,key=lambda p:len(p.parts),reverse=True):
        with directory(folder) as parent:os.fsync(parent)
    s=dict(schema="surface.grip-local-state.v1",job=str(d),index=i,stage=STAGES[i],
           prior=prior,engine=e,files=files)
    content=encode(s);tmp=".state-"+uuid.uuid4().hex+".tmp";filename=f"state-{i}.json"
    w=os.open(tmp,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o400,dir_fd=fd)
    try:
        with os.fdopen(w,"wb") as f:f.write(content);f.flush();os.fsync(f.fileno())
        os.link(tmp,filename,src_dir_fd=fd,dst_dir_fd=fd,follow_symlinks=False);os.fsync(fd)
    finally:
        os.unlink(tmp,dir_fd=fd)
    return hashlib.sha256(content).hexdigest()

def status(d,fd):
    check_job(d,fd);prev=None;states=[]
    # Atomic state entries are immutable. Snapshot directory names once so a
    # legitimately committed next stage during a read never looks discontinuous.
    seen={name for name in os.listdir(fd) if name.startswith("state-") and name.endswith(".json")}
    require(seen=={f"state-{i}.json" for i in range(len(seen))} and 1<=len(seen)<=len(STAGES),
        "Unregistered or discontinuous grip job")
    for i in range(len(seen)):
        stage=STAGES[i];p=d/f"state-{i}.json"
        h=owned(p,1<<20);s=read(p,h)
        require(fields(s,"schema job index stage prior engine files")
            and s["schema"]=="surface.grip-local-state.v1" and s["job"]==str(d)
            and s["index"]==i and s["stage"]==stage and s["prior"]==prev
            and (not states or states[0]["engine"]==s["engine"]),"Corrupt grip stage chain")
        require(s["files"]==stage_files(d,i),"Committed grip stage files changed")
        states.append(s);prev=h
    require(states,"Unregistered grip job")
    q=dict(stage=states[-1]["stage"],state_sha256=prev,steps=[s["stage"] for s in states],
        original_windows_transfer=False,accepted=False,engine=states[0]["engine"])
    if len(states)==len(STAGES):
        f=read(d/"independent/verified.json")
        require(f["independent_reopen"] is True and f["candidate_sha256"]==owned(d/"independent/recipient.blend"),
            "Wrong independent final candidate")
        q.update(candidate=str(d/"independent/recipient.blend"),candidate_sha256=f["candidate_sha256"])
    return q

def run_worker(d,fd,mode,e):
    check_job(d,fd);verify_engine(e);pair_resources(d,512)
    profile=d/("process-"+mode+"-"+uuid.uuid4().hex);profile.mkdir(mode=0o700)
    env={k:v for k,v in os.environ.items() if not k.startswith(("BLENDER_","PYTHON","XDG_","SURFACE_"))}
    env.update(HOME=str(profile),TMPDIR=str(profile),BLENDER_USER_RESOURCES=str(profile/"blender"),
        XDG_CONFIG_HOME=str(profile/"config"),XDG_CACHE_HOME=str(profile/"cache"),
        XDG_DATA_HOME=str(profile/"data"),OMP_NUM_THREADS="1",OPENBLAS_NUM_THREADS="1")
    p=subprocess.run([e["blender"],"-b","-t","1","--factory-startup","--offline-mode","--disable-autoexec",
       "--python-exit-code","3","--python",str(HERE/"grip_rebind_local_worker.py"),"--",mode,str(d),
       e["core"],e["core_sha256"],e["rebind"],e["rebind_sha256"]],
       cwd=profile,env=env,capture_output=True,timeout=240,pass_fds=(fd,))
    (profile/"process.log").write_bytes(p.stdout+b"\n"+p.stderr)
    require(p.returncode==0,mode+" failed: "+(p.stdout+p.stderr).decode(errors="replace")[-4800:])
    check_job(d,fd);verify_engine(e)

def prepare_cold(d):
    iso=d/"independent";iso.mkdir(mode=0o700)
    source=read(d/"donor-snapshot/snapshot.json");mapped=read(d/"mapped/proof.json");restored=read(d/"restored/proof.json")
    copy_source(Path(restored["candidate"]),restored["candidate_sha256"],iso/"recipient.blend")
    (iso/"expected.json").write_bytes(encode(dict(donor=source,mapped=mapped,restored=restored,target=read(d/"inputs.json")["target"])))

def execute(d,fd,state,stop):
    n=len(state["steps"]);e=state["engine"];verify_engine(e)
    for i in range(n,len(STAGES)):
        stage=STAGES[i];old=d/DIRS[i]
        if os.path.lexists(old):
            # Only an uncommitted directory is moved aside, never a prefix.
            old.rename(d/("orphan-"+stage+"-"+uuid.uuid4().hex))
        if stage=="cold":prepare_cold(d)
        run_worker(d,fd,stage,e)
        # Prove original input and all earlier committed bytes still match.
        current=status(d,fd)
        require(current["state_sha256"]==state["state_sha256"],"Prior stage changed during worker")
        checkpoint(d,fd,i,e,current["state_sha256"],stage_files(d,i));state=status(d,fd)
        print("COMMITTED",stage,state["state_sha256"],flush=True)
        if stage==stop:break
    return state

def begin(a):
    q,raw=request(a.request,a.expected_sha256);e=engine(a);d=job_path(a.job)
    for t,k in ((q["donor"],"path"),(q["target"],"source")):
        require(owned(Path(t[k]))==t["sha256"],"Wrong original project contents")
    with directory(d.parent) as parent:
        stat0=os.fstat(parent);require(stat0.st_uid==os.geteuid() and not stat0.st_mode&0o022,"Private owned job parent required")
        pair_resources(d.parent,512);os.mkdir(d.name,mode=0o700,dir_fd=parent)
    with directory(d) as fd:
        check_job(d,fd);fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        (d/"source").mkdir(mode=0o700)
        snap=dict(q)
        for tag,k in (("donor","path"),("target","source")):
            t=dict(q[tag]);out=d/"source"/(tag+".blend")
            copy_source(Path(t[k]),t["sha256"],out);out.chmod(0o400);t[k]=str(out);snap[tag]=t
        (d/"inputs.json").write_bytes(encode(snap));(d/"request.json").write_bytes(raw)
        checkpoint(d,fd,0,e,None,stage_files(d,0))
        initial=status(d,fd);print("COMMITTED registered",initial["state_sha256"],flush=True)
        if a.stop_after=="registered":return initial
        return execute(d,fd,initial,a.stop_after)

def recover(a):
    d=job_path(a.job)
    with directory(d) as fd:
        check_job(d,fd)
        try:fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError as exc:raise Failure("Grip job already running; committed status is read-only","CONFLICT") from exc
        state=status(d,fd)
        require(state["state_sha256"]==a.expected_state and state["stage"]!="cold","Stale or already complete grip recovery")
        require(a.stop_after is None or STAGES.index(a.stop_after)>STAGES.index(state["stage"]),
            "Stop point must be in the new suffix")
        return execute(d,fd,state,a.stop_after)

def main():
    p=argparse.ArgumentParser(description=__doc__);s=p.add_subparsers(dest="action",required=True)
    n=s.add_parser("new");n.add_argument("--job",type=Path,required=True)
    n.add_argument("--request",type=Path,required=True);n.add_argument("--expected-sha256",required=True)
    n.add_argument("--stop-after",choices=STAGES)
    for k in ("blender","core","rebind"):
        n.add_argument("--"+k,type=Path,required=True);n.add_argument("--"+k+"-sha256",required=True)
    q=s.add_parser("status");q.add_argument("--job",type=Path,required=True)
    r=s.add_parser("recover");r.add_argument("--job",type=Path,required=True);r.add_argument("--expected-state",required=True)
    r.add_argument("--stop-after",choices=STAGES)
    a=p.parse_args()
    try:
        if a.action=="new":result=begin(a)
        elif a.action=="recover":result=recover(a)
        else:
            d=job_path(a.job)
            with directory(d) as fd:result=status(d,fd)
        print(json.dumps(result,ensure_ascii=False,allow_nan=False))
    except (Failure,ValueError,TypeError,KeyError,OSError,RuntimeError,subprocess.TimeoutExpired) as exc:p.exit(1,str(exc)+"\n")
if __name__=="__main__":main()
