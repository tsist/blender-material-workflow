# SPDX-License-Identifier: GPL-3.0-or-later
"""Publish one new packed normal/AO result from two explicitly trusted, pinned local geometric OBJ files."""
import hashlib,json,os,resource,shutil,stat,subprocess,sys,tempfile,time,zipfile
from pathlib import Path
from mesh_pair_input import need,parse
from mesh_pair_uv_islands import SCHEMA,island_layout,verify_coverage_png,certify
from author import publish
from periodic_bake_new import gate
from surface_workflow.jobs import _pairs,encode,sha
from surface_workflow.tiling.posix_variant import directory,local,regular_at

def pinned(path,ext,digest,cap):
    p=local(path,ext)
    with directory(p.parent) as fd,regular_at(fd,p.name,cap) as (f,n):
        st=os.fstat(f.fileno());need(st.st_uid==os.geteuid() and st.st_nlink==1,"Need directly owned single-link input")
        raw=f.read(cap+1);need(0<len(raw)==n and hashlib.sha256(raw).hexdigest()==digest,"Input digest mismatch")
    return raw

def headroom(root):
    mem = next(int(q.split()[1])*1024 for q in Path("/proc/meminfo").read_text().splitlines()
               if q.startswith("MemAvailable:"))
    # Respect the current cgroup limit as well as outer host MemAvailable.
    try:
        group=next(q.split(":",2)[2] for q in Path("/proc/self/cgroup").read_text().splitlines() if q.startswith("0::"))
        base=Path("/sys/fs/cgroup")
        if ".." not in Path(group).parts:
            scoped=base/group.lstrip("/")
            if (scoped/"memory.max").is_file():base=scoped
        for d in (base,*[x for x in base.parents if x.is_relative_to("/sys/fs/cgroup")]):
            if not (d/"memory.max").exists():continue
            limit=(d/"memory.max").read_text().strip()
            if limit!="max":mem=min(mem,int(limit)-int((d/"memory.current").read_text()))
    except (FileNotFoundError,StopIteration):pass  # old non-cgroup host; host floor still applies
    return mem,shutil.disk_usage(root).free

def pair_resources(d,n):
    gate(d)
    free_mem,free_disk=headroom(d)
    min_mem,min_disk=((5,5) if n==4096 else (3,4) if n==2048 else (2,3))
    need(free_mem>=min_mem*(1<<30) and free_disk>=min_disk*(1<<30),
         f"Need {min_mem} GiB available memory and {min_disk} GiB free working storage for {n}px")
    return {"available_memory_bytes":free_mem,"free_storage_bytes":free_disk}

def bake(a):
    raw=pinned(a.request,".json",a.expected_sha256,1<<20)
    req=json.loads(raw.decode("utf-8-sig"),object_pairs_hook=_pairs);encode(req)
    need(isinstance(req,dict),"Expected one mesh-pair request object")
    multi=req.get("schema")==SCHEMA
    fields=set("schema low high resolution samples cage_m ray_distance_m shading".split())
    if multi:fields.add("uv_padding_px")
    need(set(req)==fields and req["schema"] in ("surface.mesh-pair.v1",SCHEMA) and
         req["shading"]=="smooth","Expected one smooth geometric pair or explicit rectangular island atlas")
    n=req["resolution"];need(type(n)is int and n in (128,256,512,1024,2048,4096) and type(req["samples"]) is int and 8<=req["samples"]<=64,"128/256/512/1024/2048/4096 px and 8..64 samples")
    if multi:
        need(n in (128,256,512,4096) and type(req["uv_padding_px"])is int and 4<=req["uv_padding_px"]<=64,
             "Rectangular atlas opt-in supports 128/256/512/4096 px and a 4..64 texel gutter")
    cage,ray=req["cage_m"],req["ray_distance_m"]
    need(all(type(v) in (float,int) and 0<v<=.5 for v in (cage,ray)) and ray>=cage,"Invalid metric projection distances")
    need(a.blender.is_absolute() and a.blender.is_file() and os.access(a.blender,os.X_OK),"Specify fixed trusted Blender")
    dest=local(a.output,".zip")
    with directory(dest.parent) as fd:
        meta=os.fstat(fd);need(meta.st_uid==os.geteuid() and not meta.st_mode&0o022,"Private output folder required")
        try:os.stat(dest.name,dir_fd=fd,follow_symlinks=False)
        except FileNotFoundError:pass
        else:raise FileExistsError("Output already exists")
        with tempfile.TemporaryDirectory(prefix=".surface-pair-",dir=dest.parent) as tmp:
            d=Path(tmp);snap=dict(req);resources={}
            for k in ("low","high"):
                row=req[k];need(set(row)=={"path","sha256"},"Both meshes must be explicitly pinned")
                data=pinned(row["path"],".obj",row["sha256"],32<<20)
                parsed=parse(data,k=="low",rect_islands=multi and k=="low")
                if multi and k=="low":
                    layout=island_layout(*parsed,n,req["uv_padding_px"])
                    (d/"uv-layout.json").write_bytes(encode(layout))
                (d/(k+".obj")).write_bytes(data)
                snap[k]={"sha256":row["sha256"]};del data,parsed
            (d/"request.json").write_bytes(encode(snap));worker=Path(__file__).with_name("mesh_pair_worker.py").resolve()
            def run(mode):
                resources[mode]=pair_resources(d,n); started=time.monotonic(); pro=d/("profile-"+mode);pro.mkdir(mode=0o700)
                env={k:v for k,v in os.environ.items() if not k.startswith(("BLENDER_","PYTHON","XDG_","SURFACE_"))}
                env.update(HOME=str(pro),TMPDIR=str(pro),BLENDER_USER_RESOURCES=str(pro/"blender"),
                           XDG_CONFIG_HOME=str(pro/"config"),XDG_CACHE_HOME=str(pro/"cache"),OMP_NUM_THREADS="2" if n==4096 else "1")
                r=subprocess.run([str(a.blender.resolve()),"-b","-t","2" if n==4096 else "1","--factory-startup","--offline-mode","--disable-autoexec",
                    "--python-exit-code","5","--python",str(worker),"--",mode,str(d)],cwd=pro,env=env,capture_output=True,timeout=(1500 if n==4096 and mode=="bake" else 650))
                resources[mode].update(elapsed_seconds=round(time.monotonic()-started,3),
                      children_peak_rss_kib=resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss)
                need(r.returncode==0,mode+": "+(r.stdout+r.stderr).decode(errors="replace")[-3000:])
            run("bake");report=json.loads((d/"bake.json").read_bytes())
            need(report["device"]=="CPU" and report["pass_types"]==["NORMAL","AO"],"Wrong bake device/pass")
            if multi:
                cov=report["coverage"]
                need(report["uv_layout"]==layout and cov==dict(hit=layout["expected_hit"],total=layout["expected_hit"],
                    image_total=n*n,unused=layout["unused"],unexpected=0),"Incomplete or unexpected island coverage")
                rasterization=certify(d/"native-coverage.png",d/"native-footprint.png",layout,existing=d/"coverage.png")
                need(rasterization==report["rasterization"] and verify_coverage_png(d/"coverage.png",layout)==layout["expected_hit"],
                     "Wrong native footprint or certified coverage map")
            else:
                need(report["coverage"]["hit"]==n*n,"Incomplete projection")
            maps=("normal.png","ao.png","coverage.png")
            if multi:maps+=("native-coverage.png","native-footprint.png")
            for k in maps:need(sha(d/k)==report["maps"][k],"Wrong output map")
            archive=d/"result.zip"; allowed=set(maps)|{"request.json","bake.json","low.blend","reopen.json"}
            if multi: allowed.add("uv-layout.json")
            with zipfile.ZipFile(archive,"x",zipfile.ZIP_DEFLATED) as z:
                for f in sorted(allowed-{"reopen.json"}):z.write(d/f,f)
            for n0 in (*maps,"low.obj","high.obj"):(d/n0).unlink()
            need(sha(d/"low.blend")==report["source_candidate_sha256"],"Candidate changed before verification")
            run("reopen");need(sha(d/"low.blend")==report["source_candidate_sha256"],"Candidate changed in verification");proof=json.loads((d/"reopen.json").read_bytes())
            need(proof["packed_normal"]==report["maps"]["normal.png"] and proof["packed_ao"]==report["maps"]["ao.png"]
                 and proof["mesh_uv_hash"]==report["mesh_uv_hash"] and proof["normal_linked"] and proof["ao_independent"],"Wrong packed receiver")
            if multi: need(proof["uv_seams"]==layout["seam_edges"],"Changed seam edges")
            with zipfile.ZipFile(archive,"a",zipfile.ZIP_DEFLATED) as z:z.write(d/"reopen.json","reopen.json")
            with zipfile.ZipFile(archive) as z:
                need(z.testzip() is None and set(z.namelist())==allowed and hashlib.sha256(z.read("low.blend")).hexdigest()==report["source_candidate_sha256"],"Wrong archive")
            key=sha(archive);publish(archive,fd,dest.name)
            return dict(output=str(dest),sha256=key,source_request_sha256=a.expected_sha256,bake=report,worker_resources=resources,independent_reopen=proof,accepted=False)
