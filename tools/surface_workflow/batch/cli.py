"""Synchronous batch CLI. Only verified state can return a candidate, never an acceptance."""
from contextlib import ExitStack
from pathlib import Path
import re
import subprocess
import time
import uuid

from ..jobs import Failure, Runtime, digest, lock, read, require, sha, write
from ..transfer.cli import code_of
from ..transfer.frozen import Frozen, check_hash, local
from ..transfer.runtime import environment
from .protocol import MODULE, PHASES, STEPS, attempt, bind, identity, single, token

START = {"request_id", "request", "expected_sha256"}
ACTIONS = {"batch-plan": START, "batch": START, "batch-status": {"request_id"},
           "batch-recover": {"request_id", "expected_sha256"}}


class Batch:
    def __init__(self, rid, blender, jobs_dir, timeout, files):
        require(isinstance(rid, str) and re.fullmatch("[a-z0-9][a-z0-9_-]{0,63}", rid),
                "invalid request id", "INVALID_REQUEST")
        self.rid = rid
        self.directory = Path(jobs_dir).resolve() / "batch" / ("id-" + rid)
        require(self.directory.resolve() == self.directory, "indirect batch directory")
        self.path = self.directory / "state.json"
        self.files = files
        self.rt = Runtime(local(blender, ".exe"), self.directory, timeout)
        self.state, self.results = {}, []
        self.timings = []

    def commit(self, **changes):
        new = dict(self.state, **changes, sequence=self.state.get("sequence", 0) + 1)
        if self.state:
            require(sha(self.path) == digest(self.state), "batch state changed", "CONFLICT")
        write(self.path, new, replace=bool(self.state))
        self.state = new

    def inputs(self, path, key):
        self.request, binding = bind(self.files, path, key, self.rt.blender)
        intent = digest(binding)
        registration = self.directory / ("input-" + intent + ".json")
        if self.state:
            require(intent == self.state["intent"], "batch input or implementation drift", "CONFLICT")
        elif not registration.exists():
            write(registration, binding)
        self.files.json(registration, intent)
        return intent

    def load(self, key=None):
        s = read(self.path, key)
        parts = s["parts"]
        require(s["schema"] == "surface.batch.state.v1" and digest(s) == sha(self.path)
                and s["request_id"] == self.rid and s["accepted"] is False and len(parts) <= 3
                and s["phase"] == PHASES[len(parts)] and s["job_id"] == s["attempts"][-1]
                and type(s["preview"]) is bool and (not s["preview"] or len(parts) <= 1)
                and (len(parts) < 3 or (parts[-1]["job_id"] == s["job_id"] and s["error"] is None))
                and ("receipt_sha256" in s) == (len(parts) == 3), "invalid batch state", "CONFLICT")
        self.state = s
        attempt(self.directory, s["job_id"])
        self.inputs(local(s["request"], ".json"), s["request_sha256"])
        for i, part in enumerate(parts):
            self.check(i, part)
        if len(parts) == 3:
            stored = self.files.json(self.folder(parts[-1], 2) / "receipt.json", s["receipt_sha256"])
            require(stored == self.receipt(), "batch receipt changed", "CONFLICT")

    def folder(self, part, index):
        job = part["job_id"]
        require(job in self.state["attempts"], "unregistered batch worker", "CONFLICT")
        root = attempt(self.directory, job) / STEPS[index]
        require(root.resolve() == root, "indirect stage directory", "CONFLICT")
        return root

    def check(self, index, part):
        s = self.state
        root = self.folder(part, index)
        job = self.files.json(root / "job.json", part["job_sha256"])
        result = self.files.json(root / "result.json", part["result_sha256"])
        require(result["job_sha256"] == part["job_sha256"] and job["request"] == s["request"]
                and job["request_sha256"] == s["request_sha256"]
                and result["token"] == job["token"] == token(s, part["job_id"], index),
                "late or mismatched batch evidence", "CONFLICT")
        data = result["data"]
        require(len(data["rows"]) == len(self.request["targets"]), "incomplete batch")
        if index:
            require(data["guard"] == self.results[0]["guard"], "batch isolation changed")
        if index == 1:
            self.candidate = root / "candidate.blend"
            self.files.pin(self.candidate, data["candidate_sha256"])
            self.permit = job["token"]
        if index == 2:
            require(data["rows"] == self.results[1]["rows"], "cold batch differs", "CONFLICT")
        self.results.append(data)

    def receipt(self):
        plan, written, cold = self.results
        rows = []
        for i, t in enumerate(self.request["targets"]):
            actual = cold["rows"][i]
            report = self.rt.native("compare", instance_id=identity(self.permit, i),
                plan=dict(request=single(self.request, t), observation=plan["rows"][i]),
                written=written["rows"][i], after=actual)
            surf = actual["surface"]
            rows.append(dict(object=t["object"], slot=t["slot"], material=actual["material"],
                author_sha256=actual["author_sha256"], recipe_revision=surf["recipe_revision"],
                recipe_sha256=surf["recipe_sha256"], structure_sha256=surf["structure_sha256"],
                geometry=actual["geometry"], images=surf["images"], report=report))
        return dict(request_id=self.rid, intent=self.state["intent"], candidate=str(self.candidate),
                    candidate_sha256=written["candidate_sha256"], guard_sha256=digest(cold["guard"]),
                    targets=rows, independent_reopen=True, accepted=False)

    def invoke(self, index):
        s = self.state
        root = self.folder(s, index)
        root.mkdir(parents=True)
        job = dict(token=token(s, s["job_id"], index), state_sha256=digest(s),
                   request=s["request"], request_sha256=s["request_sha256"], timeout=self.rt.timeout)
        key = write(root / "job.json", job)
        command = [str(self.rt.blender), "--background", "--factory-startup", "--disable-autoexec",
                   "--offline-mode", "--threads", "2", "--python-exit-code", "1", "--python",
                   str(MODULE / "worker.py"), "--", key]
        start = time.perf_counter()
        with (root / "host.log").open("xb") as log:
            proc = subprocess.run(command, cwd=root, env=environment(root), stdout=log,
                                  stderr=subprocess.STDOUT, timeout=self.rt.timeout)
        elapsed = round((time.perf_counter() - start) * 1000, 3)
        output = (root / "host.log").read_bytes()
        stamps = re.findall(rb"(?m)^SURFACE_BATCH ([0-9a-f]{64})\r?$", output)
        if proc.returncode and (root / "refusal.json").is_file():
            denial = read(root / "refusal.json")
            require(denial["job_sha256"] == key, "mismatched worker refusal", "CONFLICT")
            raise Failure(f"{STEPS[index]}: {denial['message']} (see {root/'host.log'})", denial["code"])
        require(proc.returncode == 0 and len(stamps) == 1,
                f"{STEPS[index]} failed, see {root/'host.log'}",
                "WORKER_FAILED")
        return dict(job_id=s["job_id"], job_sha256=key, result_sha256=stamps[0].decode(), wall_ms=elapsed)

    def advance(self):
        stop = 1 if self.state["preview"] else 3
        for i in range(len(self.results), stop):
            try:
                part = self.invoke(i)
                self.check(i, part)
                self.timings.append(dict(operation=STEPS[i], wall_ms=part["wall_ms"]))
                changes = dict(parts=self.state["parts"] + [part], phase=PHASES[i+1])
                if i == 2:
                    receipt = self.receipt()
                    path = self.folder(part, i) / "receipt.json"
                    key = write(path, receipt)
                    self.files.json(path, key)
                    changes["receipt_sha256"] = key
                self.commit(**changes)
            except Exception as exc:
                self.commit(error=dict(stage=STEPS[i], code=code_of(exc)))
                raise
        return self.status()

    def status(self, replay=False):
        s = self.state
        d = {k:s[k] for k in ("request_id", "job_id", "phase", "sequence", "intent", "error",
                              "request_sha256", "accepted")}
        next_action = "batch" if s["preview"] and s["phase"] == "planned" else "batch-recover"
        d.update(state_sha256=digest(s), attempts=len(s["attempts"]), replay=replay,
                 next_action=None if s["phase"] == "verified" else next_action,
                 stages=[dict(operation=STEPS[i], **p) for i,p in enumerate(s["parts"])])
        if self.results:
            plan = self.results[0]
            d.update(plan_sha256=s["parts"][0]["result_sha256"], guard_sha256=digest(plan["guard"]),
                     targets=[dict(object=t["object"], slot=t["slot"], material=t["edit"]["name"],
                                   uv=r["geometry"]["uv"], images=len(r["files"]),
                                   recipe_sha256=r["recipe_sha256"], routes=r["routes"])
                              for t,r in zip(self.request["targets"], plan["rows"], strict=True)])
            if self.request["targets"][0]["edit"]["op"] == "retouch":
                for row, t, r in zip(d["targets"], self.request["targets"], plan["rows"], strict=True):
                    old = r["prior"]
                    row.update(prior={k:old[k] for k in ("material", "instance_id", "author_sha256")},
                               change={k:v for k,v in t["edit"]["change"].items() if k != "path"})
        if s["phase"] == "verified":
            path = self.folder(s["parts"][-1], 2) / "receipt.json"
            d.update(receipt=self.files.json(path, s["receipt_sha256"]), receipt_sha256=s["receipt_sha256"],
                     receipt_path=str(path))
        require(sha(self.path) == digest(s), "batch state changed, repeat query", "CONFLICT")
        return d

    def dispatch(self, action, params):
        if action == "batch-status":
            self.load()
            return self.status()
        key = check_hash(params["expected_sha256"])
        with lock(self.directory / "owner.lock"):
            job = uuid.uuid4().hex
            if action == "batch-recover":
                self.load(key)
                s = self.state
                require(s["phase"] != "verified" and not (s["preview"] and s["phase"] == "planned"),
                        "batch already complete", "CONFLICT")
                # Rotate under the previous worker's lock. Never scan for a
                # leftover blend or adopt an uncommitted late result.
                with lock(attempt(self.directory, s["job_id"]) / "worker.lock"):
                    self.commit(job_id=job, attempts=s["attempts"]+[job], error=None)
            else:
                path = local(params["request"], ".json")
                if self.path.exists():
                    self.load()
                    s = self.state
                    require(s["request"] == str(path) and s["request_sha256"] == key,
                            "request id conflict", "CONFLICT")
                    if not (action == "batch" and s["preview"] and s["phase"] == "planned"):
                        return self.status(replay=True)
                    self.commit(preview=False)
                else:
                    require(not any(p.is_dir() for p in self.directory.iterdir()),
                            "missing state for prior batch, use a new id", "CONFLICT")
                    intent = self.inputs(path, key)
                    self.commit(schema="surface.batch.state.v1", request_id=self.rid, job_id=job,
                                attempts=[job], request=str(path), request_sha256=key, intent=intent,
                                phase="registered", preview=action == "batch-plan",
                                error=None, accepted=False, parts=[])
            return self.advance()


def execute(action, params, *, blender, jobs_dir, timeout):
    reply = dict(schema_version="1.0", cli_version="1.0.0", command="surface."+str(action),
                 job_id=None, ok=False, data=None, error=None, artifacts={})
    try:
        require(action in ACTIONS and isinstance(params, dict) and set(params) == ACTIONS[action]
                and type(timeout) is int and timeout > 0, "invalid batch action or parameters",
                "INVALID_REQUEST")
        with ExitStack() as stack:
            parent = Batch(params["request_id"], blender, jobs_dir, timeout, Frozen(stack))
            data = parent.dispatch(action, params)
            reply.update(ok=True, job_id=data["job_id"], data=data, artifacts=dict(timings=parent.timings))
            if data["replay"] and data["error"]:
                failure = data["error"]
                reply.update(ok=False, error=dict(code=failure["code"],
                    message=f'previous batch failed during {failure["stage"]}, check batch-status'))
    except Exception as exc:
        reply.update(error=dict(code=code_of(exc), message=str(exc)))
    return reply
