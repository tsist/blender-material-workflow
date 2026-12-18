"""Build pinned batch requests and local, versioned materials. No writes to registered libraries."""
from contextlib import ExitStack
from pathlib import Path
import re
import shutil
import subprocess
import uuid

from ..batch import protocol
from ..jobs import HERE, Runtime, digest, lock, require, write
from ..transfer.frozen import Frozen, check_hash, local
from ..transfer.runtime import environment
from .compile import expand, fields, refit, validate

HERE_R = Path(__file__).resolve().parent
SCHEMA = "surface.recipe.v1"
PACKAGE = "surface.recipe.package.v1"


def _host(rt, files, folder, task):
    folder.mkdir()
    key = files.pin(folder/"job.json", write(folder/"job.json", task))
    argv = [str(rt.blender), "--background", "--factory-startup", "--disable-autoexec",
            "--offline-mode", "--threads", "2", "--python-exit-code", "1", "--python",
            str(HERE_R/"worker.py"), "--", key]
    with (folder/"host.log").open("xb") as log:
        run = subprocess.run(argv, cwd=folder, env=environment(folder), timeout=rt.timeout,
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        log.write(run.stdout)
    stamps = re.findall(rb"(?m)^SURFACE_RECIPE ([a-f0-9]{64})\r?$", run.stdout)
    require(run.returncode == 0 and len(stamps)==1, f"material check failed, see {folder/'host.log'}",
            "WORKER_FAILED")
    result = files.json(folder/"result.json", stamps[0].decode())
    require(result["job_sha256"] == key and result["adapter"] == str(HERE), "worker drift")
    if "error" in result:
        require(False, result["error"], result["code"])
    return result


def _item(meta):
    fields(meta, "id revision origin license")
    require(isinstance(meta["id"], str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,47}",meta["id"])
            and type(meta["revision"]) is int and 0 < meta["revision"] < 2**32,
            "expected stable library id and positive revision")
    for key in ("origin","license"):
        label = meta[key]
        require(isinstance(label,str) and 1 <= len(label.strip()) <= 256
                and not re.search(r"[\\/:\x00-\x1f]",label), "use local provenance labels without paths")


def _package(rt, files, folder, manifest, key):
    require(manifest.name == "manifest.json", "expected manifest.json")
    m = files.json(manifest, key)
    fields(m, "schema item donor_sha256 recipe material_sha256 proof publish_allowed")
    require(m["schema"]==PACKAGE and m["publish_allowed"] is False, "unknown package or permission")
    _item(m["item"])
    check_hash(m["donor_sha256"])
    root = manifest.parent
    paths = {}
    images = m["recipe"]["images"]
    require(isinstance(images,list) and len(images)<=64,"invalid image budget")
    for i, row in enumerate(images):
        png = local(root/f"input-{i}.png",".png")
        require(png.stat().st_nlink==1 and png.stat().st_size<=67108864, "unsafe image")
        files.pin(png, check_hash(row["sha256"]))
        paths[row["id"]] = str(png)
    block = local(root/"material.blend",".blend")
    require(set(root.iterdir())=={manifest,block,*map(Path,paths.values())}
            and block.stat().st_nlink==manifest.stat().st_nlink==1, "unexpected package files")
    fingerprint = files.pin(block,check_hash(m["material_sha256"]))
    body = dict(op="layers.prepare", recipe=m["recipe"], paths=paths)
    proof = validate(rt, body)
    require(proof["recipe_sha256"]==m["proof"]["recipe_sha256"],"recipe differs from material")
    cold = _host(rt,files,folder/"check",dict(op="check",source=str(block),sha256=fingerprint))
    require(cold["value"]==dict(sha256=fingerprint, proof=m["proof"]), "invalid standalone material")
    return body, dict(item=m["item"], manifest=str(manifest), manifest_sha256=key, material=str(block),
                      material_sha256=fingerprint, independent_reopen=True, cold_pid=cold["pid"], **proof)


def _location(library, item):
    _item(item)
    path = library/("id-"+item["id"].lower())/("v"+str(item["revision"]))
    require(path.resolve() == path and not item["id"].endswith("."), "indirect or ambiguous library path")
    return path


def _list(files, library):
    require(library.resolve() == library,"indirect recipe library")
    rows = []
    for entry in sorted(library.glob("id-*")):
        require(entry.resolve()==entry and entry.is_dir(),"invalid recipe directory")
        for version in sorted(entry.glob("v*")):
            require(version.resolve()==version and version.is_dir(),"invalid recipe version")
            path = local(version/"manifest.json",".json")
            key = files.pin(path)
            m = files.json(path,key)
            require(m["schema"]==PACKAGE and m["publish_allowed"] is False
                    and _location(library,m["item"])==version, "invalid recipe entry")
            rows.append(dict(item=m["item"],manifest=str(path),observed_sha256=key))
    return dict(entries=rows,verified=False)


def _save(rt, files, folder, req, dest):
    fields(req, "schema op donor item")
    _item(req["item"])
    donor = req["donor"]
    fields(donor, "source expected_sha256 object slot expected_material uv expected_record expected_instance")
    require(type(donor["slot"]) is int and 0<=donor["slot"]<32767
            and all(isinstance(donor[k], str) and donor[k].strip() for k in ("object","uv","expected_material"))
            and re.fullmatch("[a-f0-9]{32}",donor["expected_instance"]), "invalid donor identity")
    check_hash(donor["expected_record"])
    path = local(donor["source"],".blend")
    key = files.pin(path,check_hash(donor["expected_sha256"]))
    stage = folder/"donor"
    result = _host(rt,files,stage,dict(op="save",source=str(path),sha256=key,donor=donor))
    data = result["value"]
    pending = folder/".pending"
    pending.mkdir()
    for name in ["material.blend"]+[f"input-{i}.png" for i in range(len(data["base"]["images"]))]:
        shutil.copyfile(stage/name,pending/name)
    m = dict(schema=PACKAGE,item=req["item"],donor_sha256=key,recipe=data["base"],
             material_sha256=data["sha256"],proof=data["proof"],publish_allowed=False)
    fingerprint = write(pending/"manifest.json",m)
    with ExitStack() as held:
        _, report = _package(rt,Frozen(held),folder,pending/"manifest.json",fingerprint)
        require(report["cold_pid"] != result["pid"], "not independently checked")
    dest.parent.mkdir(parents=True,exist_ok=True)
    require(dest.resolve()==dest and not dest.exists(), "recipe version occupied", "CONFLICT")
    pending.rename(dest)
    report.update(material=str(dest/"material.blend"), manifest=str(dest/"manifest.json"))
    return report


def _compose(rt, files, req, folder, saved):
    fields(req,"schema op source expected_sha256 targets" + (" manifest manifest_sha256 fit" if saved else ""))
    source = local(req["source"],".blend")
    files.pin(source,check_hash(req["expected_sha256"]))
    targets = req["targets"]
    require(isinstance(targets,list) and 1<=len(targets)<=64, "expected 1..64 targets")
    batch = dict(schema="surface.batch.v1",source=str(source),expected_sha256=req["expected_sha256"],targets=[])
    cache, reports = {}, []
    for item in targets:
        fields(item,"object slot name uv"+("" if saved else " recipe"))
        if saved:
            body = refit(saved,item["uv"])
        else:
            body = expand(item["recipe"],item["uv"],files)
        edit = dict(op="compose", name=item["name"], layers=body)
        target = dict(object=item["object"],slot=item["slot"],expected_material=None,edit=edit)
        rt.native("prepare",request=protocol.single(batch,target),intake=None)
        token = digest(body)
        if token not in cache:
            cache[token] = validate(rt,body)
        reports.append(dict(object=item["object"],slot=item["slot"],**cache[token]))
        batch["targets"].append(target)
    request = folder/"batch.json"
    fingerprint = write(request,batch)
    protocol.bind(files,request,fingerprint,rt.blender)
    return dict(batch=str(request),batch_sha256=fingerprint,targets=reports,
                next_action="batch-plan", requires_geometry_check=True)


def execute(params, *, blender, jobs_dir, timeout=600, core=None):
    require(core is None and isinstance(params,dict) and params.get("schema")==SCHEMA,
            "expected surface.recipe.v1","INVALID_REQUEST")
    op = params.get("op")
    require(op in ("draft","save","list","check","apply"),"use draft, save, list, check or apply","INVALID_REQUEST")
    rt = Runtime(local(blender,".exe"),jobs_dir,timeout)
    folder = rt.root.parent/"recipes"/uuid.uuid4().hex
    require(folder.resolve() == folder,"indirect jobs path")
    folder.mkdir(parents=True)
    with ExitStack() as held:
        files = Frozen(held)
        protocol.implementation(files,rt.blender)
        for mod in (HERE_R,HERE/"reuse"):
            for path in mod.glob("*.py"):
                files.pin(path)
        result = dict(op=op, intent_sha256=digest(params), publish_allowed=False, accepted=False)
        library = folder.parent/"library"
        if op == "list":
            fields(params,"schema op")
            result.update(_list(files,library))
        elif op == "save":
            dest = _location(library, params["item"])
            with lock(folder.parent/"save.lock"):
                require(not dest.exists(), "recipe version occupied", "CONFLICT")
                result.update(_save(rt,files,folder,params,dest))
        elif op=="draft":
            result.update(_compose(rt,files,params,folder,None))
        else:
            if op=="check":
                fields(params,"schema op manifest manifest_sha256")
            else:
                fit=params.get("fit")
                fields(fit,"agent_confirmed basis")
                require(fit["agent_confirmed"] is True and isinstance(fit["basis"],str)
                        and 0<len(fit["basis"].strip())<=2048,"confirm texture placement and scale")
            body, package = _package(rt,files,folder,local(params["manifest"],".json"),
                                     check_hash(params["manifest_sha256"]))
            result.update(package)
            if op=="apply":
                result.update(_compose(rt,files,params,folder,body), fit=params["fit"])
        result["receipt"] = str(folder/"receipt.json")
        result["receipt_sha256"] = write(folder/"receipt.json",result)
        return result
