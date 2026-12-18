"""One pinned request, one independent branch. No user installation or global writes."""
from contextlib import ExitStack
from pathlib import Path
import re
import subprocess
from time import monotonic
import uuid

from ..jobs import CORE, HERE, Failure, digest, read, require, write
from ..transfer.frozen import Frozen, local
from ..transfer.runtime import environment
from . import contract

PACKAGE = Path(__file__).resolve().parent


def _implementation(files, blender):
    modules = {p.relative_to(HERE).as_posix():files.pin(p)
               for sub in ("", "host","layers","studio","batch","lineage","grip","portable","transfer",
                           "rebind","exchange","exchange/assembly_export","procedural")
               for p in sorted((HERE/sub).glob("*.py"))}
    return dict(build="5.3.0 02f0899d78e3", blender_sha256=files.pin(blender),
                core_sha256=files.pin(CORE), modules=modules)


def _invoke(folder, p, job, blender, files, timeout):
    folder.mkdir()
    start = monotonic()
    key = write(folder/"job.json", dict(request=p,intent=job,timeout=timeout))
    files.pin(folder/"job.json", key)
    args = [str(blender), "--background", "--factory-startup", "--offline-mode", "--disable-autoexec",
            "--threads", "2", "--python-exit-code", "1", "--python",str(PACKAGE/"worker.py"),"--",key]
    with (folder/"host.log").open("xb") as log:
        proc = subprocess.run(args, cwd=folder, env=environment(folder), stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, timeout=timeout)
        log.write(proc.stdout)
    keys = re.findall(rb"(?m)^SURFACE_PROCEDURAL ([0-9a-f]{64})\r?$",proc.stdout)
    require(proc.returncode == 0 and len(keys) == 1, f"worker failed, see {folder/'host.log'}","WORKER_FAILED")
    stamp = keys[0].decode()
    data = files.json(folder/"result.json",stamp)
    require(data.get("job_sha256") == key, "wrong job")
    require(data.get("ok"), data.get("error","no response"))
    require(Path(data["module"]) == PACKAGE, "wrong adapter")
    return data["result"], dict(stage=folder.name, pid=data["pid"], job_sha256=key, result_sha256=stamp,
                                wall_s=round(monotonic()-start,3), native=data["native"])


def _run(p, blender, parent, files, timeout):
    contract.validate(p,files)
    build = _implementation(files,blender)
    intent = contract.intent(p,digest(build))
    folder = parent/uuid.uuid4().hex
    folder.mkdir(parents=True)
    require(folder.resolve() == folder, "indirect job folder")
    report, stage = _invoke(folder/p["op"],p,intent,blender,files,timeout)
    result = dict(phase=p["op"],accepted=False,report=report,timings=[stage],job=str(folder),
                  intent=intent,request_sha256=digest(p),implementation_sha256=digest(build))
    if p["op"] in ("plan","run"):
        result.update(plan_sha256=digest(report))
    if p["op"] == "run":
        require(result["plan_sha256"] == p["plan_sha256"], "different plan", "CONFLICT")
        candidate = folder/"run"/"candidate.blend"
        key = files.pin(candidate)
        target = report["target"]
        q = dict(schema=contract.SCHEMA,op="verify",source=str(candidate), expected_sha256=key,
                 object=p["object"],slot=p["slot"],expected_material=target["material"],
                 expected_record=target["record_sha256"])
        cold, proof = _invoke(folder/"cold",q,intent,blender,files,timeout)
        require(cold["target"] == target, "cold signal or binding mismatch", "CONFLICT")
        require(cold["protected"] == report["protected"], "geometry, UV or non-target drift", "CONFLICT")
        result["timings"].append(proof)
        result.update(phase="verified",candidate=str(candidate),candidate_sha256=key,
                      independent_reopen=True,verify_request=q)
        receipt = folder/"receipt.json"
        stamp = write(receipt,dict(schema="surface.procedural.receipt.v1",implementation=build,**result))
        files.pin(receipt,stamp)
        result.update(receipt=str(receipt),receipt_sha256=stamp)
    return result


def execute(params, *, blender, jobs_dir, timeout=600, core=None):
    """Accept the already SHA-pinned JSON body, just like inspection.execute."""
    start = monotonic()
    try:
        require(core is None or Path(core) == CORE, "only the bundled Surface core is supported")
        require(type(timeout) in (int,float) and 0 < timeout <= 86400, "invalid timeout")
        base = Path(jobs_dir)
        require(re.match(r"^[a-zA-Z]:[\\/]",str(base)) and ":" not in str(base)[2:]
                and base.resolve() == base and (base/"procedural").resolve() == base/"procedural",
                "direct absolute jobs directory required")
        with ExitStack() as stack:
            result = _run(params,local(blender,".exe"),base/"procedural",Frozen(stack),timeout)
        return dict(result,seconds=round(monotonic()-start,3))
    except Failure:
        raise
    except Exception as exc:
        from ..transfer.cli import code_of
        raise Failure(f"procedural: {type(exc).__name__}: {exc}",code_of(exc)) from exc
