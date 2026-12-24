# SPDX-License-Identifier: GPL-3.0-or-later
"""Publish one new packed normal/AO result from two explicitly trusted, pinned local geometric OBJ files."""
import hashlib,json,os,shutil,stat,subprocess,sys,tempfile,zipfile
from pathlib import Path
from mesh_pair_input import need,parse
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

def bake(a):
    raw=pinned(a.request,".json",a.expected_sha256,1<<20)
    req=json.loads(raw.decode("utf-8-sig"),object_pairs_hook=_pairs);encode(req)
    need(set(req)==set("schema low high resolution samples cage_m ray_distance_m shading".split()) and
         req["schema"]=="surface.mesh-pair.v1" and req["shading"]=="smooth","Expected one smooth geometric pair")
    n=req["resolution"];need(type(n)is int and n in (128,256,512) and type(req["samples"]) is int and 8<=req["samples"]<=64,"128/256/512 px and 8..64 samples")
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
            d=Path(tmp);snap=dict(req)
            for k in ("low","high"):
                row=req[k];need(set(row)=={"path","sha256"},"Both meshes must be explicitly pinned")
                data=pinned(row["path"],".obj",row["sha256"],32<<20);parse(data,k=="low");(d/(k+".obj")).write_bytes(data)
                snap[k]={"sha256":row["sha256"]};del data
            (d/"request.json").write_bytes(encode(snap));worker=Path(__file__).with_name("mesh_pair_worker.py").resolve()
            def run(mode):
                gate(d); pro=d/("profile-"+mode);pro.mkdir(mode=0o700)
                env={k:v for k,v in os.environ.items() if not k.startswith(("BLENDER_","PYTHON","XDG_","SURFACE_"))}
                env.update(HOME=str(pro),TMPDIR=str(pro),BLENDER_USER_RESOURCES=str(pro/"blender"),
                           XDG_CONFIG_HOME=str(pro/"config"),XDG_CACHE_HOME=str(pro/"cache"),OMP_NUM_THREADS="1")
                r=subprocess.run([str(a.blender.resolve()),"-b","-t","1","--factory-startup","--offline-mode","--disable-autoexec",
                    "--python-exit-code","5","--python",str(worker),"--",mode,str(d)],cwd=pro,env=env,capture_output=True,timeout=650)
                need(r.returncode==0,mode+": "+(r.stdout+r.stderr).decode(errors="replace")[-3000:])
            run("bake");report=json.loads((d/"bake.json").read_bytes())
            need(report["coverage"]["hit"]==n*n and report["device"]=="CPU" and report["pass_types"]==["NORMAL","AO"],"Incomplete projection")
            maps=("normal.png","ao.png","coverage.png")
            for k in maps:need(sha(d/k)==report["maps"][k],"Wrong output map")
            archive=d/"result.zip"; allowed=set(maps)|{"request.json","bake.json","low.blend","reopen.json"}
            with zipfile.ZipFile(archive,"x",zipfile.ZIP_DEFLATED) as z:
                for f in sorted(allowed-{"reopen.json"}):z.write(d/f,f)
            for n0 in (*maps,"low.obj","high.obj"):(d/n0).unlink()
            need(sha(d/"low.blend")==report["source_candidate_sha256"],"Candidate changed before verification")
            run("reopen");need(sha(d/"low.blend")==report["source_candidate_sha256"],"Candidate changed in verification");proof=json.loads((d/"reopen.json").read_bytes())
            need(proof["packed_normal"]==report["maps"]["normal.png"] and proof["packed_ao"]==report["maps"]["ao.png"]
                 and proof["mesh_uv_hash"]==report["mesh_uv_hash"] and proof["normal_linked"] and proof["ao_independent"],"Wrong packed receiver")
            with zipfile.ZipFile(archive,"a",zipfile.ZIP_DEFLATED) as z:z.write(d/"reopen.json","reopen.json")
            with zipfile.ZipFile(archive) as z:
                need(z.testzip() is None and set(z.namelist())==allowed and hashlib.sha256(z.read("low.blend")).hexdigest()==report["source_candidate_sha256"],"Wrong archive")
            key=sha(archive);publish(archive,fd,dest.name)
            return dict(output=str(dest),sha256=key,source_request_sha256=a.expected_sha256,bake=report,independent_reopen=proof,accepted=False)
