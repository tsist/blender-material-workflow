"""Receipt and live-slot adapters for inspection. No source file or ledger mutations."""
from .contract import intent, validate
from ..jobs import digest, require
from ..transfer.frozen import check_hash, local


def bind(files, path, key, proof, candidate):
    """Source resolver for inspection.sources.bind (after candidate and proof pinning)."""
    root = path.parent
    require(path == root/"receipt.json" and root.parent.name == "procedural"
            and digest(proof) == key and proof["schema"] == "surface.procedural.receipt.v1"
            and proof["phase"] == "verified" and proof["accepted"] is False
            and proof["independent_reopen"] is True and len(proof["timings"]) == 2
            and candidate == root/"run"/"candidate.blend" == local(proof["candidate"],".blend")
            and proof["job"] == str(root), "not a procedural candidate")
    files.pin(candidate,check_hash(proof["candidate_sha256"]))
    require(digest(proof["implementation"]) == proof["implementation_sha256"], "implementation drift")
    requests = {}
    for mode, stage in zip(("run","cold"),proof["timings"],strict=True):
        job = files.json(root/mode/"job.json",stage["job_sha256"])
        actual = files.json(root/mode/"result.json",stage["result_sha256"])
        require(stage["stage"] == mode and actual["job_sha256"] == stage["job_sha256"]
                and stage["pid"] == actual["pid"] and actual["ok"] is True
                and job["intent"] == proof["intent"] and actual["result"] == proof["report"],
                "plan, writer or cold report mismatch")
        requests[mode] = job["request"]
    p,q = requests["run"],requests["cold"]
    validate(p,files)
    validate(q,files)
    t = proof["report"]["target"]
    require(p["op"]=="run" and q["op"]=="verify" and q == proof["verify_request"]
            and digest(p) == proof["request_sha256"] and p["plan_sha256"] == proof["plan_sha256"]
            == digest(proof["report"]) and intent(p,proof["implementation_sha256"]) == proof["intent"]
            and q["source"] == str(candidate) and q["expected_sha256"] == proof["candidate_sha256"]
            and p["object"] == q["object"] == t["object"] and p["slot"] == q["slot"] == t["slot"]
            and p["edit"]["name"] == t["material"] == q["expected_material"]
            and q["expected_record"] == t["record_sha256"]
            and t["instance_id"] == proof["intent"][:32], "unbound source or target")
    refs = [p] + ([p["edit"]["donor"]] if p["edit"]["op"]=="reuse" else [])
    return ([dict(file=r["source"],sha256=r["expected_sha256"]) for r in refs],
            [dict(object=t["object"],slot=t["slot"],material=t["material"],
                  instance=t["instance_id"],author_sha256=check_hash(t["record_sha256"]))])


def status(obj, slot, target):
    """Validate the actual review scene before capture and after cold open."""
    from .record import observe
    mat = obj.material_slots[slot].material
    data, _, changes = observe(obj,slot,mat,check_hash(target["author_sha256"]))
    require(data["instance_id"] == target["instance"] and obj.name == target["object"]
            and slot == target["slot"] and mat.name == target["material"], "inspection target drift")
    return dict(instance_id=data["instance_id"],issues=[],changes=changes,geometry_checked=True)
