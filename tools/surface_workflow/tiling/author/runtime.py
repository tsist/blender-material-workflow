"""Transactional creation, planning and replay of a packed author project."""
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from ...jobs import Runtime, digest, read, require, lock, write, sha
from ...transfer.frozen import Frozen, check_hash, local
from ..contract import check, validate_maps
from .contract import SCHEMA, change, ident, new_record
from .engine import bind, compare, composite, expectations, implementation


def _pin(files,row,ext):
    check(type(row) is dict and set(row)=={"path","sha256"},"expected file and SHA-256")
    f=local(row["path"],ext)
    files.pin(f,check_hash(row["sha256"]))
    # If this process died between the candidate rename and the atomic head
    # update, a working directory can contain uncommitted data. Never claim
    # that such a directory is a successful author output.
    pending=f.parent/".author-pending.json"
    if ext==".blend" and f.parent.parent.name=="candidates" and pending.is_file():
        data=read(pending,files.pin(pending))
        head=_claim(f.parent.parent.parent,data,ident(data["branch"]))
        require(head.is_file() and head.resolve()==head,"candidate transfer was interrupted","CONFLICT")
        current=read(head)
        require(current.get("candidate")==f.parent.name and current.get("receipt_sha256")==sha(pending)
                and current["author_sha256"]==row["sha256"],"uncommitted author candidate","CONFLICT")
    return f


def _candidate(rt, files, work, stage, source, expected, record, table, inherit, prior=None):
    recipe,wet=composite(rt,record,table,work,source,expected)
    maps={k:dict(v,path=str(work/"raw"/v["path"])) for k,v in recipe["maps"].items()}
    validate_maps(maps, recipe["resolution"],files,recipe.get("micro"))
    # Preserve unscaled author maps. Reapply supported gains exactly once in the receiving export.
    checks={}
    if prior:
        checks["raw"]=compare(rt,prior["recipe"],recipe,work/"before",work/"raw",prior["allowed"],work,
                              prior["expect"])
    info=rt.host("author-save",source,expected,record=record,blobs=table,recipe=recipe,
                 folder=str(work),gains=inherit)
    blend=work/"author.blend"
    require(info["record"]==digest(record),"unexpected record")
    with ExitStack() as verify:
        frozen=Frozen(verify)
        signature=frozen.pin(blend,info["sha256"])
        loaded=rt.host("author-reopen",blend,signature,expected_recipe=recipe,
                       expected_record=info["record"],expected_gains=inherit,
                       folder=str(stage),export=True)
        exported=loaded["export"]
        result=stage/"textures"/"manifest.json"
        package=read(result)
        require(package["schema"]=="surface.finish.maps.v1" and package["recipe"]==exported,
                "missing full current maps")
        final={k:dict(v,path=str(stage/"textures"/v["path"])) for k,v in exported["maps"].items()}
        validate_maps(final,exported["resolution"],frozen,exported.get("micro"))
        if not inherit:
            require(exported==recipe, "untouched author maps changed")
        elif prior:
            checks["export"]=compare(rt,prior["prior_export"],exported,work/"prior-export",
                                     stage/"textures",prior["allowed"],work)
    blend.rename(stage/"author.blend")
    if wet:
        (work/"dry").rename(stage/"dry")
    return dict(project=record["project"],revision=record["revision"],parent=record["parent"],
                record_sha256=info["record"],author_sha256=signature,manifest_sha256=sha(result),
                images=len(maps),controls=loaded["controls"],gains=loaded["gains"],checks=checks,wet=wet)


def _claim(base, record, branch):
    key=digest([record["project"],branch])
    dest=base/"heads"/(key+".json")
    for path in (dest,dest.with_suffix(".lock")):
        require(path.resolve()==path and (not path.exists() or path.stat().st_nlink==1),
                "indirect author revision")
    return dest


def _current(path, record):
    if path.exists():
        head=read(path)
        require(head["record_sha256"]==digest(record) and head["revision"]==record["revision"],
                "stale author revision; use the latest candidate or an explicit independent branch","CONFLICT")


def _plan(rt,files,base,p):
    check({"schema","op","source","revision","edit"} <= set(p) <=
          {"schema","op","source","revision","edit","inherit","branch","expect"}, "plan fields")
    src=_pin(files,p["source"],".blend")
    check(type(p["revision"]) is int and type(p["edit"]) is dict and "id" in p["edit"], "revision and edit required")
    target=ident(p["edit"]["id"])
    branch=ident(p.get("branch","main"))
    folder=base/"plans"/uuid4().hex
    folder.mkdir(parents=True)
    impl=implementation(files,rt)
    state=rt.host("author-plan",src,p["source"]["sha256"],folder=str(folder),target=target)
    record=state["record"]
    require(record["revision"]==p["revision"],"stale revision","CONFLICT")
    _current(_claim(base,record,branch),record)
    after,_=change(record,p["edit"])
    require(state["gains"]==p.get("inherit",{}),"explicitly carry over all non-default gains","CONFLICT")
    plan=dict(schema="surface.tile.author.plan.v1",source=p["source"],branch=branch,
              implementation=impl,parent=digest(record),revision=p["revision"],
              next_record=digest(after),edit=p["edit"],allowed=state["allowed"],
              expect=expectations(p.get("expect",{}),state["allowed"],state["recipe"]),
              selection_sha256=state["preview"],inherit=state["gains"])
    path=folder/"plan.json"
    pin=write(path,plan)
    return dict(plan=str(path),plan_sha256=pin,preview=str(folder/"selection.png"),
                channels=sorted(state["allowed"]),**plan)


def _publish(base,rt,work,stage,info,impl,branch,head,plan=None):
    dest=base/"candidates"/uuid4().hex
    dest.parent.mkdir(parents=True,exist_ok=True)
    result=dict(**info,job=str(dest),author=str(dest/"author.blend"),
                manifest=str(dest/"textures"/"manifest.json"),branch=branch,
                implementation=impl,plan_sha256=plan,accepted=False,timings=rt.timings)
    if info["wet"]:
        result["dry"]=str(dest/"dry")
    pending=".author-pending.json"
    stamp=write(stage/pending, result)
    stage.rename(dest)
    try:
        write(head,dict(revision=info["revision"],record_sha256=info["record_sha256"],
                        author_sha256=info["author_sha256"],candidate=dest.name,receipt_sha256=stamp),replace=True)
    except BaseException:
        # An interrupt may arrive after the OS completed the atomic replace.
        # Keep committed files even if the caller never got a reply.
        if not head.exists() or read(head).get("candidate")!=dest.name:
            dest.rename(stage)
        raise
    try:
        (dest/pending).rename(dest/"receipt.json")
    except OSError:
        # The atomic head already committed this exact result. Keep the pending
        # receipt for recovery if an antivirus scanner delays its rename.
        result["receipt_pending"]=True
    return result


def _create(rt,base,p,files,work,stage):
    check(set(p)=={"schema","op","spec"}, "create requires one author specification")
    record=new_record(uuid4().hex,p["spec"])
    impl=implementation(files,rt)
    table=bind(rt,files,p["spec"])
    # Source for this host token is a pinned, non-executable snapshot of the initial record.
    seed=work/"seed.json"
    fingerprint=write(seed,record)
    head=_claim(base,record,"main")
    with lock(head.with_suffix(".lock")):
        require(not head.exists(),"project identity collision")
        info=_candidate(rt,files,work,stage,seed,fingerprint,record,table,{})
        return _publish(base,rt,work,stage,info,impl,"main",head)


def _build(rt,base,p,files,work,stage):
    check(set(p)=={"schema","op","plan"}, "build accepts only a frozen plan")
    f=_pin(files,p["plan"],".json")
    check(f.parent.parent==base/"plans" and f.name=="plan.json","use the plan from this jobs directory")
    plan=read(f,p["plan"]["sha256"])
    check(set(plan)=={"schema","source","branch","implementation","parent","revision","edit","allowed",
                      "next_record","selection_sha256","inherit","expect"} and
          plan["schema"]=="surface.tile.author.plan.v1" and type(plan["revision"]) is int,"invalid plan")
    src=_pin(files,plan["source"],".blend")
    impl=implementation(files,rt)
    require(plan["implementation"]==impl,"implementation changed since plan","CONFLICT")
    files.pin(f.parent/"selection.png",plan["selection_sha256"])
    branch=ident(plan["branch"])
    expected=plan["source"]["sha256"]
    state=rt.host("author-extract",src,expected,folder=str(work),target=ident(plan["edit"]["id"]))
    parent=state["record"]
    require(digest(parent)==plan["parent"] and parent["revision"]==plan["revision"] and
            state["gains"]==plan["inherit"] and state["allowed"]==plan["allowed"] and
            state["preview"]==plan["selection_sha256"],
            "stale parent, controls or support","CONFLICT")
    for m in state["allowed"].values():
        files.pin(f.parent/m["name"],m["sha256"])
        files.pin(work/m["name"],m["sha256"])
    record,_=change(parent,plan["edit"])
    state["expect"]=expectations(plan["expect"],state["allowed"],state["recipe"])
    require(digest(record)==plan["next_record"],"mismatched edit","CONFLICT")
    head=_claim(base,parent,branch)
    with lock(head.with_suffix(".lock")):
        _current(head,parent)
        table=bind(rt,files,record["spec"],work/"inputs")
        info=_candidate(rt,files,work,stage,src,expected,record,table,plan["inherit"],state)
        return _publish(base,rt,work,stage,info,impl,branch,head,p["plan"]["sha256"])


def execute(params, *, blender, jobs_dir, timeout):
    rt=Runtime(blender,jobs_dir,timeout)
    p=params
    check(type(p) is dict and p.get("schema")==SCHEMA, "expected surface.tile.author.v1")
    op=p.get("op")
    base=rt.root/"authors"
    require(base.resolve()==base,"indirect output root")
    base.mkdir(parents=True,exist_ok=True)
    for sub in ("plans","heads","candidates"):
        folder=base/sub
        require(folder.resolve()==folder,"indirect author directory")
        folder.mkdir(exist_ok=True)
    if op=="inspect":
        with ExitStack() as stack:
            check(set(p)=={"schema","op","source"},"inspect fields")
            src=_pin(Frozen(stack),p["source"],".blend")
            return rt.host("author-inspect",src,p["source"]["sha256"])
    check(rt.native("describe").get("tile_author")==1,"tile author backend unavailable; rebuild Surface core")
    if op=="plan":
        with ExitStack() as stack:
            return _plan(rt,Frozen(stack),base,p)
    check(op in ("build","create"),"unknown author operation")
    with TemporaryDirectory(dir=base,prefix="pending-") as tmp, ExitStack() as held:
        work=Path(tmp)
        stage=work/"candidate"
        stage.mkdir()
        call=_create if op=="create" else _build
        return call(rt,base,p,Frozen(held),work,stage)
