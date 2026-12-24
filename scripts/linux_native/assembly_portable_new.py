# SPDX-License-Identifier: GPL-3.0-or-later
"""Bounded Linux, newly published multi-slot standard map archive; no Windows ledger or in-place write."""
import hashlib
import io
import json
import os
import re
import stat
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
from contextlib import contextmanager
from copy import deepcopy
from author import publish
from mesh_pair_bake_new import pinned,pair_resources
from surface_workflow.jobs import require,encode,sha,_pairs
from surface_workflow.tiling.posix_variant import directory,local
from surface_workflow.exchange.common import HOST,encode as exchange_encode,native
from surface_workflow.exchange.assembly_export import _pack,_codec,ROLES
from surface_workflow.exchange.assembly_receive.contract import validate as validate_manifest,png
from surface_workflow.exchange.assembly_receive import execute as rebuild
ROOT=Path(__file__).resolve().parents[2]
HERE=Path(__file__).resolve().parent
WORKER=ROOT/"tools/surface_workflow/exchange/assembly_export/worker.py"
SCHEMA="surface.local-assembly.v1"
MIB=1<<20
CAP=192*MIB

def digest(raw):return hashlib.sha256(raw).hexdigest()
def parse(raw):
    q=json.loads(raw.decode("utf-8-sig"),object_pairs_hook=_pairs);encode(q);return q
def fields(q,keys):require(type(q)is dict and set(q)==set(keys.split()),"Wrong request fields")
def validsha(s):require(type(s)is str and re.fullmatch("[0-9a-f]{64}",s),"Expected SHA-256")
def exe(path):
    require(path.is_absolute() and path.resolve(strict=True)==path and path.is_file() and os.access(path,os.X_OK),"Fixed trusted executable required")
    with path.open("rb") as f:require(f.read(4)==b"\x7fELF","Linux ELF required")
    return path
@contextmanager
def output(path,ext):
    dst=local(path,ext)
    with directory(dst.parent) as fd:
        st=os.fstat(fd)
        require(st.st_uid==os.geteuid() and not st.st_mode&0o022,"Private output parent required")
        try:os.stat(dst.name,dir_fd=fd,follow_symlinks=False)
        except FileNotFoundError:pass
        else:raise FileExistsError("Output already exists")
        yield dst,fd
def jsonfile(p,q):p.write_bytes(exchange_encode(q));return p
def launch(blender,root,script,params):
    root.mkdir(mode=0o700)
    env={k:v for k,v in os.environ.items() if not k.upper().startswith(("BLENDER_","PYTHON","XDG_","SURFACE_","OCIO"))}
    env.update(HOME=str(root),TMPDIR=str(root),BLENDER_USER_RESOURCES=str(root/"blender"),
               XDG_CONFIG_HOME=str(root/"config"),XDG_DATA_HOME=str(root/"data"),XDG_CACHE_HOME=str(root/"cache"),
               PYTHONDONTWRITEBYTECODE="1",OMP_NUM_THREADS="1",OPENBLAS_NUM_THREADS="1")
    p=subprocess.run([str(blender),"-b","-t","1","--factory-startup","--offline-mode","--disable-autoexec",
                      "--python-exit-code","7","--python",str(script),"--",*map(str,params)],
                     cwd=root,env=env,capture_output=True,timeout=240)
    if p.returncode:
        require(False,root.name+": "+(p.stdout+p.stderr).decode(errors="replace")[-2400:])
def hierarchy(blender,root,src,dig):
    out=root/"hierarchy.json"
    launch(blender,root,HERE/"assembly_linux_hierarchy.py",[src,dig,out])
    return parse(out.read_bytes())
def package_names(man):
    return {"white.blend","manifest.json","hierarchy.json",*(f"slot{i:03}.zip" for i,_ in enumerate(man["targets"])),
            *(desc["path"] for t in man["targets"] for desc in t["maps"].values())}
def entries(z):
    rows=z.infolist()
    require(0<len(rows)<=80,"Archive entry count")
    names=[r.filename for r in rows]
    require(len(set(names))==len(names) and all(re.fullmatch(r"[A-Za-z0-9_-]{1,90}\.(?:png|json|blend|zip)",n) for n in names),"Unexpected ZIP path or duplicate")
    require(sum(r.file_size for r in rows)<=CAP and all(not r.is_dir() and not r.flag_bits&1
        and r.file_size<=CAP and r.compress_type in (zipfile.ZIP_STORED,zipfile.ZIP_DEFLATED)
        and not stat.S_ISLNK(r.external_attr>>16) for r in rows),"Unsupported or oversized ZIP entries")
    return set(names)
def _unpack(raw,stage):
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        names=entries(z);require({"package.json","white.blend","manifest.json","hierarchy.json"}<=names,"Incomplete assembly ZIP")
        require(z.getinfo("package.json").file_size<=1*MIB,"Package header too large")
        header=parse(z.read("package.json"));fields(header,"schema source_sha256 white_sha256 manifest_sha256 files")
        require(header["schema"]==SCHEMA,"Wrong assembly package schema")
        for k in ("source_sha256","white_sha256","manifest_sha256"):validsha(header[k])
        require(type(header["files"])is dict and set(header["files"])==names-{"package.json"},"Incorrect archive listing")
        require(z.getinfo("manifest.json").file_size<=1*MIB,"Manifest too large")
        standard=parse(z.read("manifest.json"))
        validate_manifest(standard,header["white_sha256"])
        require(len(standard["targets"])<=4 and all(t["resolution"]<=512 for t in standard["targets"]),"Linux local target budget")
        require(standard["author_sha256"]==header["source_sha256"] and names-{"package.json"}==package_names(standard),"Assembly targets or file set changed")
        require(digest(z.read("manifest.json"))==header["manifest_sha256"],"Assembly manifest digest mismatch")
        stage.mkdir(mode=0o700)
        for name,row in header["files"].items():
            fields(row,"sha256 bytes");validsha(row["sha256"])
            require(z.getinfo(name).file_size==row["bytes"],"Entry size mismatch")
            b=z.read(name);require(digest(b)==row["sha256"],"Entry digest mismatch: "+name)
            if name.startswith("slot") and name.endswith(".zip"):
                # Preserve the already independently verified source slot export
                # as a provenance attachment, never open its blend on receipt.
                continue
            (stage/name).write_bytes(b)
        require(sha(stage/"white.blend")==header["white_sha256"],"White mismatch")
        for t in standard["targets"]:
            for role,desc in t["maps"].items():
                raw=(stage/desc["path"]).read_bytes()
                require(digest(raw)==desc["sha256"],"Map mismatch")
                png(raw,role,desc.get("resolution",t["resolution"]))
    return header,standard

def unpack(raw,stage):
    try:
        return _unpack(raw,stage)
    except zipfile.BadZipFile as exc:
        raise ValueError("Invalid ZIP archive") from exc

def export(a):
    q=parse(pinned(a.request,".json",a.expected_sha256,1*MIB))
    fields(q,"file white expected_sha256 white_sha256 resolution targets")
    require(type(q["resolution"])is int and q["resolution"] in (64,128,256,512),"Local square map budget 64..512")
    n=q["resolution"];targets=q["targets"]
    require(type(targets)is list and 1<=len(targets)<=4,"Local 1..4 used-slot budget")
    chosen=set()
    for t in targets:
        fields(t,"object slot uv")
        require(type(t["slot"])is int and 0<=t["slot"]<16 and isinstance(t["object"],str) and isinstance(t["uv"],str)
                and all(isinstance(s,str) and re.fullmatch(r"[^\\/:<>\x00-\x1f]{1,120}",s) for s in (t["object"],t["uv"])),"Invalid target")
        pair=(t["object"],t["slot"]);require(pair not in chosen,"Duplicate target");chosen.add(pair)
    validsha(q["expected_sha256"]);validsha(q["white_sha256"])
    require(q["expected_sha256"]!=q["white_sha256"],"Distinct author and white required")
    B=exe(a.blender);core=exe(a.exchange_core)
    tool_hash=sha(core)
    with output(a.output,".zip") as (dst,fd),tempfile.TemporaryDirectory(dir=dst.parent,prefix=".surface-assembly-") as tmp:
        root=Path(tmp);pair_resources(root,n);stage=root/"stage";stage.mkdir()
        source=root/"author.blend"
        for key,field,path in (("file","expected_sha256",source),("white","white_sha256",stage/"white.blend")):
            path.write_bytes(pinned(q[key],".blend",q[field],64*MIB));path.chmod(0o400)
        p=deepcopy(q);p.update(file=str(source),white=str(stage/"white.blend"))
        author_tree=hierarchy(B,root/"tree-author",source,q["expected_sha256"])
        white_tree=hierarchy(B,root/"tree-white",stage/"white.blend",q["white_sha256"])
        require(author_tree==white_tree,"Author vs white hierarchy changed")
        jsonfile(stage/"hierarchy.json",author_tree)
        def stage_worker(role,extra):
            task=root/(role+"-task.json")
            jsonfile(task,dict(role=role,params=p,core=str(core),**extra))
            pair_resources(root,n);launch(B,root/role,WORKER,[task])
            report=parse((root/role/"result.json").read_bytes())
            require(report["request_sha256"]==digest(exchange_encode(p)) and report["host"]==HOST,"Wrong original assembly worker")
            return report
        white=stage_worker("white",{})
        author=stage_worker("author",{"white_result":sha(root/"white/result.json")})
        require(author["inventory"]==white["inventory"],"Author vs white geometry changed")
        used={(t["object"],t["slot"]) for t in white["inventory"]["used"]}
        require(chosen==used,"Local exchange requires all used mesh slots")
        manifest=dict(schema="surface.assembly.v1",host=HOST,white_sha256=q["white_sha256"],author_sha256=q["expected_sha256"],targets=[])
        for i,(t,facts) in enumerate(zip(targets,author["materials"],strict=True)):
            # Actual upstream standard-map baker and Rust PNG pack/readback.
            require(set(facts["channels"])==set(facts["passes"]) and facts["covered"]>0 and "height" not in facts["channels"],"Unsupported pass set")
            maps={}
            for role in facts["channels"]:
                require(role in ROLES,"Unknown original assembly map role")
                name=f"t{i:03}_{role}.png";raw=root/"author"/f"t{i:03}"/(role+".f32")
                stats=_pack(stage/name,raw,role,n,facts["passes"][role],core)
                require(native(core,"verify",_codec(role),n,stage/name,stats["scanline_sha256"]) is True,"Rust readback failed")
                maps[role]=dict(path=name,sha256=sha(stage/name))
            manifest["targets"].append(dict(**t,resolution=n,maps=maps))
            # Reuse the already-qualified original-source extraction, not a
            # duplicate material serializer. This preserves raw PNG bytes AND
            # exact local source graph separately from the flattened map set.
            request=jsonfile(root/f"extract{i:03}.json",dict(schema="surface.extract-slot.v1",
                       source=dict(path=str(source),sha256=q["expected_sha256"]),object=t["object"],slot=t["slot"]))
            archive=stage/f"slot{i:03}.zip"
            ret=subprocess.run([str(ROOT/"blenderctl"),"surface-local","extract-slot-new","--blender",str(B),
                "--request",str(request),"--expected-sha256",sha(request),"--output",str(archive)],
                capture_output=True,timeout=650)
            proof=parse(ret.stdout);require(ret.returncode==0 and proof["ok"] and proof["data"]["sha256"]==sha(archive),
                "Original slot preservation failed: "+str(proof.get("error")))
        validate_manifest(manifest,q["white_sha256"])
        jsonfile(stage/"manifest.json",manifest)
        require({p.name for p in stage.iterdir()}==package_names(manifest),"Incomplete assembly output")
        entries_meta={p.name:dict(sha256=sha(p),bytes=p.stat().st_size) for p in stage.iterdir()}
        jsonfile(stage/"package.json",dict(schema=SCHEMA,source_sha256=q["expected_sha256"],
                    white_sha256=q["white_sha256"],manifest_sha256=sha(stage/"manifest.json"),files=entries_meta))
        archive=root/"package.zip"
        with zipfile.ZipFile(archive,"x",zipfile.ZIP_DEFLATED) as z:
            for file in sorted(stage.iterdir()):z.write(file,file.name)
        require(archive.stat().st_size<=CAP,"Package exceeds bounded size")
        unpack(archive.read_bytes(),root/"package-readback")
        require(sha(core)==tool_hash and sha(source)==q["expected_sha256"] and sha(stage/"white.blend")==q["white_sha256"],"Private input drift")
        for field,key in (("file","expected_sha256"),("white","white_sha256")):
            pinned(q[field],".blend",q[key],64*MIB)
        publish(archive,fd,dst.name)
        return dict(output=str(dst),sha256=sha(archive),manifest_sha256=sha(stage/"manifest.json"),targets=manifest["targets"],
                    coverage="all_mesh_faces",source_unchanged=True,white_unchanged=True,source_slot_archives=len(targets),
                    bounded_static=True,accepted=False)

def receive(a):
    q=parse(pinned(a.request,".json",a.expected_sha256,1*MIB));fields(q,"schema package")
    require(q["schema"]==SCHEMA,"Unexpected package request schema");fields(q["package"],"path sha256")
    B=exe(a.blender)
    raw=pinned(q["package"]["path"],".zip",q["package"]["sha256"],CAP)
    with output(a.output,".blend") as (dst,fd),tempfile.TemporaryDirectory(dir=dst.parent,prefix=".surface-assembly-receive-") as tmp:
        root=Path(tmp);pair_resources(root,128)
        source=root/"isolated"
        header,man=unpack(raw,source)
        expected_tree=parse((source/"hierarchy.json").read_bytes())
        tree=hierarchy(B,root/"tree-white",source/"white.blend",header["white_sha256"])
        require(tree==expected_tree,"White hierarchy differs from exported witness")
        out=rebuild(dict(white=str(source/"white.blend"),white_sha256=header["white_sha256"],
                         manifest=str(source/"manifest.json"),expected_sha256=header["manifest_sha256"]),
                         blender=B,jobs_dir=root/"rebuild",timeout=240)
        candidate=Path(out["blend"])
        require(out["independent_reopen"] and not out["author_verified"] and out["coverage"]["domain"]=="all_mesh_faces","Independent receiver not verified")
        # Further independent filesystem read after removing actual initial
        # package paths from their original location; root is entirely ours.
        source.rename(root/"withheld")
        tree=hierarchy(B,root/"tree-final",candidate,out["blend_sha256"])
        require(tree==expected_tree and sha(candidate)==out["blend_sha256"],"Result hierarchy or output changed")
        pinned(q["package"]["path"],".zip",q["package"]["sha256"],CAP)
        publish(candidate,fd,dst.name)
        return dict(output=str(dst),sha256=out["blend_sha256"],coverage=out["coverage"],targets=out["targets"],
                    independent_reopen=True,source_author_not_required=True,source_package_unchanged=True,author_verified=False,accepted=False)
