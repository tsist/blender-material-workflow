"""Checkpoint replay verifies the whole committed prefix, including independently stamped reads."""
import re

from .. import api, rebind
from ..jobs import digest, require, write
from .runtime import Private

STEPS = ("stage", "compose", "restore", "cold")
PHASES = ("registered", "staged", "composed", "restored", "verified")


class Steps:
    def __init__(self, files, blender, timeout):
        self.f = files
        self.blender = blender
        self.timeout = timeout
        self.donor = files.donor
        self.t = files.plan["target"]
        self.uv = None
        self.final = None

    def run(self, root, owner, name):
        rt = Private(self.blender, root, self.timeout, owner, self.uv)
        if name == "stage":
            src = self.donor["source"]
            r = src["receipt"]
            rt.invoke(root/"donor", "donor", r["candidate"], r["candidate_sha256"],
                      source=src, uv=self.donor["body"]["target"]["uv"])
            plan = self.f.binding["plan"]
            result = rt.invoke(root/"stage", "stage", self.t["source"], self.t["sha256"],
                               plan=plan["path"], plan_sha256=plan["sha256"], material=self.f.name)
            require("blocked" not in result, str(result.get("blocked"))[:512])
        elif name == "compose":
            return rt.surface_run(name, self.compose_path)
        elif name == "restore":
            request = root/"revise.json"
            write(request, self.revision)
            return rt.surface_run(name, request)
        else:
            rt.invoke(root/"cold", "cold", self.restored["candidate"], self.restored["candidate_sha256"],
                      source=self.cold_reference(), uv=self.uv["uv"])
        return dict(workers=rt.proofs)

    def cold_reference(self):
        return dict(object=self.t["object"], slot=self.t["slot"], receipt=self.restored)

    def proof(self, path, owner, mode, record):
        result = self.f.json(path/"result.json", record["workers"][mode])
        job = self.f.json(path/"job.json", result["job_sha256"])
        token = job["token"]
        require(result["token"] == token and token["mode"] == mode and token["owner"] == owner,
                "late or foreign process result", "CONFLICT")
        return job, result["data"]

    def snap(self, root, owner, mode, record, ref):
        path = root/mode
        job, data = self.proof(path, owner, mode, record)
        stamp = data["snapshot_sha256"]
        fresh = self.f.json(path/"snapshot.json", stamp)
        self.f.maps(path/"snapshot.json", fresh)
        require(job["source"] == ref == fresh["source"] and
                job["token"]["source"] == ref["receipt"]["candidate"] and
                job["token"]["expected"] == ref["receipt"]["candidate_sha256"] and
                fresh["body"]["target"]["uv"] == data["uv"]["uv"] == job["uv"],
                "wrong snapshot source", "CONFLICT")
        return fresh, stamp, data["uv"]

    def check_stage(self, root, owner, record):
        old, _, self.donor_uv = self.snap(root, owner, "donor", record, self.donor["source"])
        # Snapshot outputs carry their own map paths. Only these seven paths may differ.
        for key, row in old["grip"]["maps"].items():
            if "path" in row:
                row["path"] = self.donor["grip"]["maps"][key]["path"]
        require(digest(old) == self.f.plan["snapshot_sha256"], "donor cold read differs", "CONFLICT")
        path = root/"stage"
        job, stage = self.proof(path, owner, "stage", record)
        require(job["material"] == self.f.name and job["plan_sha256"] == self.f.binding["plan"]["sha256"] and
                job["token"]["source"] == self.t["source"] and job["token"]["expected"] == self.t["sha256"],
                "different preflight request")
        self.stage, self.uv = stage, stage["uv"]
        s = self.staged = self.f.json(path/"staged.json", stage["staged_sha256"])
        self.compose_path = path/"compose.request.json"
        req = self.compose = self.f.json(self.compose_path, stage["compose_sha256"])
        self.f.pin(path/"prepared.blend", s["prepared_sha256"])
        require(req["object"] == self.t["object"] and req["slot"] == self.t["slot"] and
                req["source"] == str(path/"prepared.blend") and req["expected_sha256"] == s["prepared_sha256"]
                and req["edit"]["op"] == "compose" and req["edit"]["name"] == rebind.INHERITED_MATERIAL
                and req["edit"]["grip"]["uv"] == self.uv["uv"]
                and self.uv["uv"] == self.t["grip"]["uv"] and stage["geometry"] == self.t["geometry"]
                and s["snapshot_sha256"] == self.f.plan["snapshot_sha256"]
                and s["evidence"]["chart_sha256"] == self.f.plan["chart_sha256"]
                and stage["others"] == digest(s["others"])
                and s["next_edit"] == rebind.stages(old["author"]["family"]["record"]),
                "different staged target, template or corrections")

    def check_child(self, root, owner, name, record):
        rt = Private(self.blender, root, self.timeout, owner, self.uv)
        ledger = api.Ledger(rt, name)
        self.f.pin(ledger.file)
        state = ledger.load(record["state_sha256"])
        jid = record["job_id"]
        require(re.fullmatch("[a-f0-9]{32}", jid) and state["phase"] == "verified" and
                state["job_id"] == jid == state["permit"]["job_id"] and
                state["permit"]["request_id"] == name and
                re.fullmatch(r"receipt-[a-f0-9]{32}\.json", state["receipt_file"]) and
                state["receipt_sha256"] == record["receipt_sha256"], "wrong child ledger", "CONFLICT")
        r = self.f.json(ledger.dir/state["receipt_file"], record["receipt_sha256"])
        for file in ("written.json", "permit.json", "plan.json", "candidate.blend"):
            self.f.pin(ledger.dir/jid/file)
        plan, written, candidate = ledger.verified_inputs()
        req = self.compose if name == "compose" else self.revision
        if name == "restore":
            self.f.json(root/"revise.json", digest(req))
        require(plan["request"] == req and state["base"]["request"] == req and
                r["permit"] == state["permit"] and r["permit"]["intent"] == plan["id"]
                and r["candidate"] == str(candidate) and r["candidate_sha256"] == written["candidate_sha256"]
                and r["written_sha256"] == digest(written) and r["report"]["independent_reopen"] is True
                and r["report"]["instance"] == state["permit"]["instance_id"]
                and written["observation"]["material"] == req["edit"]["name"],
                "different child request, receipt or candidate", "CONFLICT")
        for mode in ("plan","write","verify"):
            job, result = self.proof(rt.root/mode, owner, mode, record)
            require(result["uv"] == self.uv, "child UV drift")
            if mode == "plan":
                require(result["observation"] == plan["observation"], "plan observation drift")
            elif mode == "write":
                require(job["permit"] == state["permit"] and result["observation"] == written["observation"],
                        "write observation drift")
            else:
                require(job["token"]["source"] == r["candidate"] and
                        job["token"]["expected"] == r["candidate_sha256"] and
                        result["observation"] == written["observation"], "verification drift")
        if name == "compose":
            edits = self.staged["next_edit"]
            self.revision = rebind.revision(r, obj=req["object"], slot=req["slot"],
                material=req["edit"]["name"], name=self.f.name, branch="private-restore",
                edits=edits["edits"], upgrades=edits["upgrades"])
        else:
            self.restored, self.restore_key = r, record["receipt_sha256"]

    def check_cold(self, root, owner, record):
        fresh, stamp, uv = self.snap(root, owner, "cold", record, self.cold_reference())
        result = rebind.validate_final(self.donor, self.staged, fresh,
                 restore_receipt_sha256=self.restore_key, fresh_sha256=stamp)
        def order(data):
            return [(e["id"],e["op"]) for e in data["journal"]["events"]]
        require(uv == self.uv and order(fresh) == order(self.donor) and
                self.stage["fields"] == {k:digest(v) for k,v in fresh["body"]["fields"].items()}
                and digest(fresh["body"]["geometry"]) == self.stage["geometry"] and
                digest(fresh["others"]) == self.stage["others"], "cold target/UV/fields/order drift")
        self.final = dict(result, uv=uv, donor_uv=self.donor_uv, material=self.f.name,
                          fields=self.stage["fields"], accepted=False, scope="technical candidate only")

    def check(self, root, owner, name, record):
        if name == "stage":
            self.check_stage(root, owner, record)
        elif name == "cold":
            self.check_cold(root, owner, record)
        else:
            self.check_child(root, owner, name, record)
