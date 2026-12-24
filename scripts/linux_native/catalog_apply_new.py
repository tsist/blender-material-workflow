# SPDX-License-Identifier: GPL-3.0-or-later
"""Apply one pinned installed library asset to one existing slot in a NEW static .blend copy.

For explicitly trusted native Blender contents; never an untrusted .blend sandbox.
The source must be self-contained, local, static, and within the documented
supported types. The original library and project are never modified.
"""
import argparse, hashlib, json, os, platform, re, subprocess, sys, tempfile
from pathlib import Path
from author import publish
from receive_catalog_material import stage
from mesh_pair_bake_new import pair_resources
from inspect_object import snapshot as source_identity
from surface_workflow.jobs import Failure, require, sha, encode, _pairs
from surface_workflow.tiling.posix_variant import directory, local, regular_at, checked_at

def copy_source(source,expected,output):
    source=local(source,".blend")
    require(isinstance(expected,str) and re.fullmatch(r"[0-9a-f]{64}",expected),"Expected source SHA-256")
    with directory(source.parent) as fd, regular_at(fd,source.name,128<<20) as (original,size):
        st=os.fstat(original.fileno())
        require(st.st_uid==os.geteuid() and st.st_nlink==1 and 0<size<=128<<20,"Expected bounded, owned, single-link project")
        h=hashlib.sha256(); count=0
        with output.open("xb") as f:
            while True:
                block=original.read(1<<20)
                if not block:break
                count+=len(block);require(count<=size,"Source grew during snapshot")
                h.update(block);f.write(block)
        require(count==size and h.hexdigest()==expected,"Project digest mismatch")
    require(sha(output)==expected,"Snapshot corrupted")

def receive(a):
    require(sys.platform=="linux" and platform.machine()=="x86_64","Linux x86_64 required")
    require(a.blender.is_absolute() and a.blender.is_file() and os.access(a.blender,os.X_OK),"Specify trusted Blender 5.3.0")
    require(0<=a.slot<64 and 0<len(a.object.encode())<=63 and a.object.isprintable(),"Invalid explicit object or existing slot")
    dest=local(a.output,".blend")
    worker=Path(__file__).with_name("receive_catalog_project_worker.py").resolve()
    with directory(dest.parent) as fd:
        meta=os.fstat(fd)
        require(meta.st_uid==os.geteuid() and not meta.st_mode&0o022,"Use a private output directory")
        try:os.stat(dest.name,dir_fd=fd,follow_symlinks=False)
        except FileNotFoundError:pass
        else:raise Failure("Destination already exists","CONFLICT")
        with tempfile.TemporaryDirectory(prefix=".surface-catalog-project-",dir=dest.parent) as temp:
            d=Path(temp);pair_resources(d,512);source=d/"source.blend";copy_source(a.source,a.expected_source,source)
            identity=source_identity({'path':str(a.source),'sha256':a.expected_source});source.chmod(0o400)
            pack=d/"pack";pack.mkdir(mode=0o700)
            row=stage(a.index,a.expected_index,a.asset,a.expected_asset,pack)
            target=dict(object=a.object,slot=a.slot,expected_material=None if a.expect_empty else a.expected_material,
                        source_sha256=a.expected_source,row=row)
            (d/"selected.json").write_bytes(encode(target))
            resources={}
            for mode in ("assign","check"):
                resources[mode]=pair_resources(d,512)
                profile=d/("profile-"+mode);profile.mkdir(mode=0o700)
                env={k:v for k,v in os.environ.items() if not k.startswith(("BLENDER_","PYTHON","XDG_","SURFACE_"))}
                env.update(HOME=str(profile),TMPDIR=str(profile),BLENDER_USER_RESOURCES=str(profile/"blender"),
                    XDG_CONFIG_HOME=str(profile/"config"),XDG_CACHE_HOME=str(profile/"cache"),
                    XDG_DATA_HOME=str(profile/"data"),OMP_NUM_THREADS="1",OPENBLAS_NUM_THREADS="1")
                p=subprocess.run([str(a.blender.resolve(strict=True)),"-b","-t","1","--factory-startup",
                    "--offline-mode","--disable-autoexec","--python-exit-code","3","--python",str(worker),
                    "--",mode,str(d)],cwd=profile,env=env,capture_output=True,timeout=240)
                require(p.returncode==0,"Blender "+mode+" failed: "+(p.stdout+p.stderr).decode(errors="replace")[-4800:])
                if mode=="assign":
                    # Only remove these private snapshots; original project and
                    # library stay at their original paths and are never edited.
                    require(sha(source)==a.expected_source,"Source snapshot changed")
                    source.unlink();(pack/row["file"]).unlink();(pack/"index.json").unlink()
            candidate=d/"receiver.blend";proof=json.loads((d/"verified.json").read_bytes())
            require(proof["source_sha256"]==a.expected_source and proof["candidate_sha256"]==sha(candidate)
                and proof["independent_reopen"] and proof["protected_unchanged"],"Wrong independent verification")
            require(identity==source_identity({'path':str(a.source),'sha256':a.expected_source}),'Original project changed')
            current=os.stat(dest.parent,follow_symlinks=False)
            require((meta.st_dev,meta.st_ino)==(current.st_dev,current.st_ino),"Output parent changed")
            publish(candidate,fd,dest.name)
            return dict(output=str(dest),accepted=False,catalog_sha256=a.expected_index,asset_sha256=a.expected_asset,
                        worker_resources=resources,**proof)

SCHEMA="surface.catalog-apply.v1"
def apply(a):
    p=local(a.request,".json")
    with directory(p.parent) as fd:raw=checked_at(fd,p.name,a.expected_sha256,1<<20)
    req=json.loads(raw.decode("utf-8-sig"),object_pairs_hook=_pairs);encode(req)
    require(type(req) is dict and set(req)=={"schema","source","expected_source","object","slot","expected_material",
                "index","expected_index","asset","expected_asset"} and req["schema"]==SCHEMA,"Expected "+SCHEMA)
    require(type(req["slot"]) is int and type(req["object"]) is str and type(req["source"]) is str
            and type(req["index"]) is str and type(req["asset"]) is str
            and (req["expected_material"] is None or type(req["expected_material"]) is str),
            "Invalid request types")
    for key in ("expected_source","expected_index","expected_asset"):
        require(type(req[key]) is str and re.fullmatch(r"[0-9a-f]{64}",req[key]),"Invalid "+key)
    params=dict(req);params.pop("schema")
    params["source"]=Path(params["source"]);params["index"]=Path(params["index"])
    params["expect_empty"]=params["expected_material"] is None
    result=receive(argparse.Namespace(**params,blender=a.blender,output=a.output))
    return dict(request_sha256=a.expected_sha256,**result)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--request",type=Path,required=True);p.add_argument("--expected-sha256",required=True)
    p.add_argument("--blender",type=Path,required=True);p.add_argument("--output",type=Path,required=True)
    try:print(json.dumps(apply(p.parse_args()),ensure_ascii=False,allow_nan=False))
    except (Failure,ValueError,TypeError,KeyError,OSError,RuntimeError,subprocess.TimeoutExpired) as e:p.exit(1,str(e)+"\n")

if __name__=="__main__":main()
