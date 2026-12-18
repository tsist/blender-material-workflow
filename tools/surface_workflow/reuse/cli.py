"""An isolated v2 compose, published only after its cold proof matches the donor."""
from contextlib import ExitStack
from copy import deepcopy
from pathlib import Path
import re
import subprocess
import time

from .. import api
from ..batch.protocol import implementation
from ..jobs import HERE, Runtime, digest, lock, require, write
from ..portable.guard import POLICY
from ..transfer.cli import code_of
from ..transfer.frozen import Frozen, check_hash, local
from ..transfer.runtime import environment

MODULE = Path(__file__).resolve().parent
SIDES = {"source", "expected_sha256", "object", "slot", "expected_material", "uv"}


def _name(value):
    return isinstance(value, str) and value.strip() and "\0" not in value and len(value.encode()) <= 63


def _bind(files, path, key, blender):
    req = files.json(path, key)
    require(set(req) == {"schema", "donor", "target", "fit"} and req["schema"] == "surface.reuse.v1",
            "expected surface.reuse.v1", "INVALID_REQUEST")
    donor, target, fit = req["donor"], req["target"], req["fit"]
    require(isinstance(fit, dict) and set(fit) == {"agent_confirmed", "basis"}
            and fit["agent_confirmed"] is True and isinstance(fit["basis"], str)
            and fit["basis"].strip() and "\0" not in fit["basis"] and len(fit["basis"]) <= 2048,
            "agent confirmation and a specific texture-fit basis required", "INVALID_REQUEST")
    for ref, extra in ((donor, {"expected_record", "expected_instance"}), (target, {"name"})):
        require(isinstance(ref, dict) and set(ref) == SIDES | extra and _name(ref["object"])
                and _name(ref["uv"]) and type(ref["slot"]) is int and 0 <= ref["slot"] <= 32766,
                "invalid project, mesh, UV name or slot", "INVALID_REQUEST")
        files.pin(local(ref["source"], ".blend"), check_hash(ref["expected_sha256"]))
    check_hash(donor["expected_record"])
    require(_name(donor["expected_material"]) and isinstance(donor["expected_instance"], str)
            and re.fullmatch("[a-f0-9]{32}", donor["expected_instance"]) and _name(target["name"])
            and target["expected_material"] is None, "explicit donor and empty target required", "INVALID_REQUEST")
    require(donor["expected_sha256"] != target["expected_sha256"]
            and not Path(donor["source"]).samefile(target["source"]), "distinct projects required")
    engine = implementation(files, blender)
    for p in MODULE.glob("*.py"):
        engine["adapter"][p.relative_to(HERE).as_posix()] = files.pin(p)
    return req, dict(request=str(path), request_sha256=key, engine_sha256=digest(engine))


def _compose(req, donor, directory, files):
    """The only edits are to known UV consumers. Never follow any path from the donor."""
    t = req["target"]
    base = deepcopy(donor["base"])
    paths = {}
    base["uv"] = t["uv"]
    if base.get("normal") is not None:
        base["normal"]["basis_uv"] = t["uv"]
    for i, row in enumerate(base["images"]):
        row["uv"] = t["uv"]
        p = directory / "donor" / f"input-{i}.png"
        files.pin(p, row["sha256"])
        paths[row["id"]] = str(p)
    return dict(schema="surface.request.v2", branch="reuse", generation=0,
                **{k: t[k] for k in SIDES if k != "uv"},
                edit=dict(op="compose", name=t["name"], layers=dict(op="layers.prepare", recipe=base, paths=paths)))


class _Isolated(Runtime):
    """Private Ledger namespace. No public accept, retry or promote through surface run."""
    def __init__(self, blender, directory, timeout, files):
        super().__init__(blender, directory, timeout)
        self.root = directory / "sealed"
        self.directory = directory
        self.files = files
        self.guard = self.images = None

    def invoke(self, mode, source, expected, **args):
        start = time.monotonic()
        folder = self.directory / mode
        folder.mkdir()
        self.files.pin(source, expected)
        token = dict(mode=mode, source=str(source), expected=expected)
        job = folder/"job.json"
        key = write(job, dict(token=token, **args))
        self.files.pin(job, key)
        command = [str(self.blender), "--background", "--factory-startup", "--disable-autoexec",
                   "--offline-mode", "--threads", "2", "--python-exit-code", "1",
                   "--python", str(MODULE/"worker.py"), "--", key]
        with (folder/"host.log").open("xb") as out:
            proc = subprocess.run(command, cwd=folder, env=environment(folder), stdout=subprocess.PIPE,
                                  stderr=subprocess.STDOUT, timeout=self.timeout)
            out.write(proc.stdout)
        self.timings.append(dict(operation=mode, wall_ms=round((time.monotonic()-start)*1000, 3)))
        stamps = re.findall(rb"(?m)^SURFACE_REUSE ([a-f0-9]{64})\r?$", proc.stdout)
        require(proc.returncode == 0 and len(stamps) == 1, f"{mode} failed, see {folder/'host.log'}",
                "WORKER_FAILED")
        result = self.files.json(folder/"result.json", stamps[0].decode())
        require(result["job_sha256"] == key and result["adapter"] == str(HERE), "wrong worker", "CONFLICT")
        require("error" not in result, mode + ": " + result.get("error", ""))
        return result["data"]

    def host(self, mode, source, expected, **args):
        data = self.invoke(mode, source, expected, shape=self.donor["shape"], prior_images=self.images, **args)
        if mode == "plan":
            self.guard, self.images = data["guard"], data["packed"]
        require(data["guard"] == self.guard and data["packed"] == self.images,
                "geometry, UV, old images or neighboring assignment changed")
        return data["observation"]


def _receipt(rt, req, binding, child, ledger):
    proof = child["receipt"]
    cold = rt.directory/"verify/result.json"
    after = rt.files.json(cold, rt.files.pin(cold))["data"]["observation"]
    prior, surface = rt.donor["surface"], after["surface"]
    report = proof["report"]
    require(child["phase"] == "verified" and not child.get("replay") and report["independent_reopen"]
            and report["instance"] == surface["instance_id"] != prior["instance_id"]
            and surface["author_sha256"] == after["author_sha256"] != prior["author_sha256"]
            and surface["geometry_checked"] and after["geometry"]["link"] == "DATA"
            and surface["observed"]["uv"] == req["target"]["uv"]
            and all(surface[k] == prior[k] for k in ("controls", "images", "order", "routes", "traces",
                                                    "unbound", "pixels_sha256", "recipe_revision"))
            and not surface["changes"] and not surface["issues"], "donor and cold composition disagree")
    require(not surface["face_gate"] and not surface["family"] and not surface["weight"]
            and "local_origin" not in surface and "parent" not in surface, "non-ordinary candidate")
    if req["donor"]["uv"] == req["target"]["uv"]:
        require(surface["structure_sha256"] == prior["structure_sha256"], "same-UV graph changed")
    attempt = ledger.dir / child["job_id"]
    candidate = attempt / "candidate.blend"
    require(str(candidate) == proof["candidate"], "unexpected child path")
    rt.files.pin(candidate, proof["candidate_sha256"])
    rt.files.pin(ledger.file, child["state_sha256"])
    rt.files.pin(ledger.dir / child["receipt_file"], child["receipt_sha256"])
    rt.files.pin(attempt/"written.json", proof["written_sha256"])
    rt.files.pin(attempt/"plan.json", proof["permit"]["plan_sha256"])
    rt.files.pin(attempt/"permit.json", digest(proof["permit"]))
    evidence = {p.relative_to(rt.directory).as_posix(): h for p, h in rt.files.held.items()
                if p.is_relative_to(rt.directory) and p.name != "verified.json"}
    return dict(schema="surface.reuse.receipt.v1", request_id=ledger.rid, job_id=child["job_id"],
                **binding, donor=dict(req["donor"], geometry_sha256=rt.donor["geometry_sha256"],
                                     recipe_sha256=prior["recipe_sha256"], structure_sha256=prior["structure_sha256"]),
                target=req["target"], fit=req["fit"], policy=POLICY, accepted=False, independent_reopen=True,
                candidate=str(candidate), candidate_sha256=proof["candidate_sha256"],
                author_sha256=surface["author_sha256"], instance_id=surface["instance_id"],
                recipe_sha256=surface["recipe_sha256"], recipe_revision=surface["recipe_revision"],
                structure_sha256=surface["structure_sha256"], geometry=after["geometry"], guard_sha256=rt.guard,
                images=surface["images"], controls=surface["controls"], unbound=surface["unbound"],
                report=report, evidence=evidence)


def _replay(rt, req, binding, ledger, file):
    """Derive the receipt again from fixed evidence paths and the original private ledger."""
    require(file.is_file(), "incomplete reuse, use a fresh request id", "CONFLICT")
    prior = rt.files.json(file, rt.files.pin(file))
    require(rt.files.held[file] == digest(prior), "noncanonical reuse receipt", "CONFLICT")
    keys = prior["evidence"]

    def saved(path):
        return rt.files.json(path, keys[path.relative_to(rt.directory).as_posix()])

    state = saved(ledger.file)
    require(state["phase"] == "verified" and re.fullmatch("[a-f0-9]{32}", state["job_id"])
            and re.fullmatch(r"receipt-[a-f0-9]{32}\.json", state["receipt_file"]),
            "unverified child", "CONFLICT")
    child = ledger.lookup()
    attempt = ledger.dir / state["job_id"]
    rt.files.pin(attempt/"candidate.blend", prior["candidate_sha256"])
    plan, written, candidate = ledger.verified_inputs()
    # Replay must bind every stage to its own file, not just a matching mode.
    # In particular, the cold reader must have opened this exact candidate.
    for mode in ("donor", "plan", "write", "verify"):
        job = saved(rt.directory/mode/"job.json")
        result = saved(rt.directory/mode/"result.json")
        ref = req["donor" if mode == "donor" else "target"]
        token = dict(mode=mode, source=ref["source"], expected=ref["expected_sha256"])
        if mode == "verify":
            token.update(source=str(candidate), expected=written["candidate_sha256"])
        require(result["job_sha256"] == digest(job) and result["adapter"] == str(HERE)
                and job["token"] == token, "wrong reuse proof", "CONFLICT")
        data = result["data"]
        if mode == "donor":
            rt.donor = data
            require(job["donor"] == req["donor"] and saved(rt.directory/"compose.json") ==
                    _compose(req, data, rt.directory, rt.files), "different composition", "CONFLICT")
        elif mode == "plan":
            require(job["plan"] == state["base"] and job["shape"] == rt.donor["shape"]
                    and job["prior_images"] is None and data["observation"] == plan["observation"],
                    "different reuse plan", "CONFLICT")
            rt.guard, rt.images = data["guard"], data["packed"]
        else:
            require(job["plan"] == plan and job["shape"] == rt.donor["shape"]
                    and job["prior_images"] == data["packed"] == rt.images
                    and data["guard"] == rt.guard and written["observation"] == data["observation"],
                    "different composition or geometry guard", "CONFLICT")
            if mode == "write":
                require(job["permit"] == state["permit"] and job["attempt"] == str(attempt),
                        "different reuse writer", "CONFLICT")
    require(plan["request"] == saved(rt.directory/"compose.json")
            and digest(_receipt(rt, req, binding, child, ledger)) == rt.files.held[file],
            "different reuse receipt", "CONFLICT")
    return prior


def _run(rt, rid, req, binding):
    directory = rt.directory
    start = directory/"input.json"
    file = directory/"verified.json"
    ledger = api.Ledger(rt, rid)
    replay = start.exists()
    if replay:
        require(rt.files.json(start, digest(binding)) == binding, "request id conflict", "CONFLICT")
        receipt = _replay(rt, req, binding, ledger, file)
    else:
        require(set(directory.iterdir()) == {directory/"owner.lock"}, "occupied reuse folder", "CONFLICT")
        rt.files.pin(start, write(start, binding))
        donor = req["donor"]
        rt.donor = rt.invoke("donor", donor["source"], donor["expected_sha256"], donor=donor)
        compose = _compose(req, rt.donor, directory, rt.files)
        path = directory/"compose.json"
        rt.files.pin(path, write(path, compose))
        child = ledger.run(dict(request=str(path)))
        receipt = _receipt(rt, req, binding, child, ledger)
        rt.files.pin(file, write(file, receipt))
    return dict(phase="verified", accepted=False, request_id=rid, job_id=receipt["job_id"], replay=replay,
                receipt_file=str(file), receipt_sha256=rt.files.held[file], receipt=receipt)


def execute(action, params, *, blender, jobs_dir, timeout):
    reply = dict(schema_version="1.0", cli_version="1.0.0", command="surface."+str(action),
                 job_id=None, ok=False, data=None, error=None, artifacts={})
    try:
        require(action == "reuse" and isinstance(params, dict)
                and set(params) == {"request", "request_id", "expected_sha256"} and timeout > 0,
                "invalid reuse action or parameters", "INVALID_REQUEST")
        rid = params["request_id"]
        require(isinstance(rid, str) and re.fullmatch("[a-z0-9][a-z0-9_-]{0,63}", rid),
                "invalid request id", "INVALID_REQUEST")
        directory = Path(jobs_dir).resolve()/"reuse"/("id-"+rid)
        require(directory.resolve() == directory, "indirect reuse folder")
        blender = local(blender, ".exe")
        with ExitStack() as stack:
            files = Frozen(stack)
            req, binding = _bind(files, local(params["request"], ".json"), params["expected_sha256"], blender)
            rt = _Isolated(blender, directory, timeout, files)
            reply["artifacts"]["timings"] = rt.timings
            with lock(directory/"owner.lock"):
                data = _run(rt, rid, req, binding)
            reply.update(ok=True, job_id=data["job_id"], data=data)
    except Exception as exc:
        reply.update(error=dict(code=code_of(exc), message=str(exc)))
    return reply
