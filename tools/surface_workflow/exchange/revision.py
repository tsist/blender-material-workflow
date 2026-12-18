"""Check an explicit change list against two trusted public assembly manifests."""
from contextlib import ExitStack
from pathlib import Path
import uuid

from ..jobs import CORE, Runtime, digest, require, write
from ..transfer.frozen import Frozen, check_hash, local
from .assembly_receive import contract


def _maps(files, ref, white):
    contract.fields(ref, "manifest manifest_sha256 author_sha256")
    path = local(ref["manifest"], ".json")
    require(path.name=="manifest.json" and path.stat().st_size<=1048576, "expected manifest.json")
    version = files.json(path,ref["manifest_sha256"])
    contract.validate(version, white)
    require(version["author_sha256"] == check_hash(ref["author_sha256"]), "stale author", "CONFLICT")
    found = {}
    for t in version["targets"]:
        maps = {}
        for role,row in t["maps"].items():
            image = contract.local(path.parent/row["path"])
            require(image.stat().st_size<=32*1024*1024, "map exceeds 32 MiB", "RESOURCE_LIMIT")
            files.pin(image,row["sha256"])
            contract.png(image.read_bytes(),role,row.get("resolution",t["resolution"]))
            maps[role] = (dict(path=str(image),sha256=row["sha256"]), {k:v for k,v in row.items() if k not in ("path","sha256")})
        found[t["object"],t["slot"]] = (t["uv"],t["resolution"],maps)
    return found


def _changes(rows, before, files):
    allowed = {}
    require(isinstance(rows,list) and 1<=len(rows)<=len(before),"expected changed slots")
    for row in rows:
        contract.fields(row,"object slot roles protect")
        key = (row["object"],row["slot"])
        require(type(key[1]) is int and key in before and key not in allowed, "unknown or repeated slot")
        roles = row["roles"]
        require(isinstance(roles,list) and roles and len(roles)==len(set(roles))
                and set(roles)<=before[key][2].keys(), "invalid change roles")
        guard = row["protect"]
        if guard is not None:
            contract.fields(guard,"path sha256")
            path=local(guard["path"],".png")
            require(path.stat().st_size<=32*1024*1024 and path.stat().st_nlink==1,"invalid protection PNG")
            files.pin(path,check_hash(guard["sha256"]))
        allowed[key] = (set(roles),guard)
    return allowed


def execute(params, *, blender, jobs_dir, timeout=600, core=None):
    contract.fields(params,"schema white white_sha256 before after changes")
    require(core is None and params["schema"]=="surface.revision.v1","expected surface.revision.v1")
    rt = Runtime(blender,jobs_dir,timeout)
    with ExitStack() as held:
        files = Frozen(held)
        build = files.pin(CORE)
        white = files.pin(local(params["white"],".blend"),check_hash(params["white_sha256"]))
        a,b = [_maps(files,params[side],white) for side in ("before","after")]
        require(a.keys()==b.keys(), "different target sets", "CONFLICT")
        require(params["before"]["author_sha256"]!=params["after"]["author_sha256"],
                "same author version", "CONFLICT")
        edits = _changes(params["changes"],a,files)
        reports = []
        for key,(uv,n,old) in a.items():
            new_uv,new_n,new = b[key]
            require((uv,n)==(new_uv,new_n) and old.keys()==new.keys(),
                    f"UV, resolution or channel set changed: {key}", "CONFLICT")
            allowed,mask = edits.get(key,(set(),None))
            changes = {}
            for role,(x,metadata) in old.items():
                y,other = new[role]
                require(metadata == other, f"map grid or interpretation changed: {key} {role}", "CONFLICT")
                if role not in allowed:
                    require(x["sha256"]==y["sha256"],f"unexpected change: {key} {role}","CONFLICT")
                    continue
                diff = rt.native("revision",resolution=metadata.get("resolution",n),before=x,after=y,protect=mask)
                require(diff["changed"]>0, f"unchanged requested role: {key} {role}","CONFLICT")
                require(diff["violations"]==0,
                        f"protected change: {key} {role} at {diff['first_violation_xy']} (bottom left)", "CONFLICT")
                changes[role] = diff
            reports.append(dict(object=key[0],slot=key[1],uv=uv,resolution=n,changed=changes,
                                unchanged=sorted(old.keys()-allowed),protection=mask))
        result = dict(schema="surface.revision.proof.v1",before=params["before"],after=params["after"],
                      white_sha256=white,targets=reports,core_sha256=build,intent_sha256=digest(params),
                      scope="declared maps only",accepted=False,origin="bottom_left")
        output = rt.root.parent/"revisions"/uuid.uuid4().hex/"proof.json"
        require(output.resolve()==output,"indirect job directory")
        return dict(**result,proof=str(output),proof_sha256=write(output,result),timings=rt.timings)
