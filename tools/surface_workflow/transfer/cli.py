"""Synchronous CLI adapter for a candidate-only parent. State is the sole publication point."""
from contextlib import ExitStack
from pathlib import Path
import re
import subprocess
import uuid

from ..jobs import Failure, digest, lock, read, require, write
from .frozen import Frozen, check_hash, local
from .steps import PHASES, STEPS, Steps

ACTIONS = {"transfer":{"request_id","request","expected_sha256"},
           "transfer-status":{"request_id"}, "transfer-recover":{"request_id","expected_sha256"}}


class Parent:
    def __init__(self, rid, blender, jobs_dir, timeout, files):
        require(isinstance(rid,str) and re.fullmatch("[a-z0-9][a-z0-9_-]{0,63}",rid),
                "invalid request id", "INVALID_REQUEST")
        self.rid = rid
        self.files = files
        self.blender = local(blender, ".exe")
        self.timeout = timeout
        self.directory = Path(jobs_dir).resolve()/"transfer"/("id-"+rid)
        require(self.directory.resolve() == self.directory, "indirect transfer directory")
        self.path = self.directory/"state.json"

    def load(self, key=None):
        state = read(self.path, key)
        parts = state["parts"]
        require(state["schema"] == "surface.transfer.state.v1" and state["request_id"] == self.rid
                and len(parts) <= len(STEPS) and state["phase"] == PHASES[len(parts)]
                and state["job_id"] == state["attempts"][-1] and state["accepted"] is False
                and (bool(state.get("receipt_sha256")) == (len(parts) == len(STEPS))),
                "invalid parent state", "CONFLICT")
        self.state = state

    def save(self, state):
        state = dict(state, sequence=state.get("sequence", 0)+1)
        write(self.path, state, replace=bool(state.get("sequence") > 1))
        self.state = state

    def start(self, request, key):
        binding = self.files.bind(request, key, self.blender)
        intent = digest(binding)
        registration = self.directory/("input-"+intent+".json")
        if not registration.exists():
            write(registration, binding)
        self.files.json(registration, intent)
        job = uuid.uuid4().hex
        self.steps = Steps(self.files, self.blender, self.timeout)
        self.save(dict(schema="surface.transfer.state.v1", request_id=self.rid, intent=intent,
                       request=str(request), request_sha256=key, job_id=job, attempts=[job],
                       phase="registered", accepted=False, parts=[], error=None))

    def context(self, index, job):
        require(re.fullmatch("[a-f0-9]{32}", job) and job in self.state["attempts"],
                "wrong attempt", "CONFLICT")
        name = STEPS[index]
        root = self.directory/job/name
        require(root.resolve() == root, "indirect attempt path")
        owner = dict(request_id=self.rid, intent=self.state["intent"], job_id=job, name=name,
                     prefix=digest(self.state["parts"][:index]))
        return root, owner, name

    def restore_prefix(self):
        s = self.state
        intent = check_hash(s["intent"])
        binding = self.files.bind(local(s["request"], ".json"), s["request_sha256"], self.blender)
        require(digest(binding) == intent, "changed input or implementation", "CONFLICT")
        self.files.json(self.directory/("input-"+intent+".json"), intent)
        self.steps = Steps(self.files, self.blender, self.timeout)
        for i, part in enumerate(s["parts"]):
            root, owner, name = self.context(i, part["job_id"])
            proof = self.files.json(root/"proof.json", part["sha256"])
            require(proof["owner"] == owner, "old attempt or checkpoint", "CONFLICT")
            self.steps.check(root, owner, name, proof["record"])
        if self.steps.final:
            require(self.receipt() == self.files.json(root/"verified.json", s["receipt_sha256"]),
                    "parent receipt differs", "CONFLICT")

    def receipt(self):
        return dict(self.steps.final, request_id=self.rid, intent=self.state["intent"],
                    job_id=self.state["job_id"])

    def advance(self):
        for i in range(len(self.state["parts"]), len(STEPS)):
            root, owner, name = self.context(i, self.state["job_id"])
            try:
                root.mkdir(parents=True)
                result = self.steps.run(root, owner, name)
                part = dict(job_id=owner["job_id"], sha256=write(root/"proof.json",
                            dict(owner=owner, record=result)))
                self.files.pin(root/"proof.json", part["sha256"])
                self.steps.check(root, owner, name, result)
                new = dict(self.state, phase=PHASES[i+1], parts=self.state["parts"] + [part])
                if self.steps.final:
                    path = root/"verified.json"
                    new["receipt_sha256"] = write(path, self.receipt())
                    self.files.json(path, new["receipt_sha256"])
                self.save(new)
            except Exception as exc:
                self.save(dict(self.state, error=dict(step=name, code=code_of(exc))))
                raise
        return self.status(checked=True)

    def status(self, *, replay=False, checked=False):
        s = self.state
        data = {k:s[k] for k in ("request_id","intent","job_id","phase","sequence","accepted","error")}
        data.update(state_sha256=digest(s), replay=replay, attempts=len(s["attempts"]))
        if s["phase"] == "verified":
            if not checked:
                self.restore_prefix()
            data.update(receipt=self.receipt(), receipt_sha256=s["receipt_sha256"])
        return data

    def dispatch(self, action, p):
        if action == "transfer-status":
            self.load()
            return self.status()
        key = check_hash(p["expected_sha256"])
        with lock(self.directory/"owner.lock"):
            if action == "transfer":
                path = local(p["request"], ".json")
                if self.path.exists():
                    self.load()
                    require(self.state["request"] == str(path) and self.state["request_sha256"] == key,
                            "request id reused for different input", "CONFLICT")
                    self.files.pin(path, key)
                    return self.status(replay=True)
                self.start(path, key)
            else:
                self.load(key)
                require(self.state["phase"] != "verified", "already verified", "CONFLICT")
                self.restore_prefix()
                # Never poll, promote, or overwrite unfinished workers, even if
                # one completes after the parent dies. New suffix, new job id.
                job = uuid.uuid4().hex
                self.save(dict(self.state, job_id=job, error=None, attempts=self.state["attempts"]+[job]))
            return self.advance()


def code_of(exc):
    if isinstance(exc, Failure):
        return exc.code
    if isinstance(exc, subprocess.TimeoutExpired):
        return "TIMEOUT"
    if isinstance(exc, FileNotFoundError):
        return "NOT_FOUND"
    if isinstance(exc, (ValueError, TypeError, KeyError, IndexError)):
        return "INVALID_REQUEST"
    if isinstance(exc, OSError):
        return "IO_ERROR"
    return "WORKER_FAILED"


def execute(action, params, *, blender, jobs_dir, timeout):
    reply = dict(schema_version="1.0", cli_version="1.0.0", command="surface."+str(action),
                 job_id=None, ok=False, data=None, error=None, artifacts={})
    try:
        require(action in ACTIONS and isinstance(params, dict) and set(params) == ACTIONS[action]
                and timeout > 0, "invalid transfer action or parameters", "INVALID_REQUEST")
        with ExitStack() as stack:
            parent = Parent(params["request_id"], blender, jobs_dir, timeout, Frozen(stack))
            data = parent.dispatch(action, params)
            reply.update(ok=True, job_id=data["job_id"], data=data)
    except Exception as exc:
        reply.update(error=dict(code=code_of(exc), message=str(exc)))
    return reply
