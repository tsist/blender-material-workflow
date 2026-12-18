"""Read existing Surface receipts without running writers, recovery or acceptance."""
from pathlib import Path
import re

from ..jobs import digest, require
from ..transfer.frozen import check_hash, local
from ..batch.protocol import token, identity, attempt


def _source(files, row):
    src = local(row["source"], ".blend")
    files.pin(src, check_hash(row["expected_sha256"]))
    return dict(file=str(src), sha256=files.held[src])


def _target(t, material, report, instance, author):
    require(report["independent_reopen"] is True and report["instance"] == instance
            and re.fullmatch("[0-9a-f]{32}", instance), "invalid cold report")
    # Compose stores its author on the cold row. Retouch also mirrors it in report.
    require(report.get("author_sha256", author) == author, "cold author mismatch")
    return dict(object=t["object"], slot=t["slot"], material=material, instance=instance,
                author_sha256=check_hash(author) if author is not None else None)


def _state(files, folder, ref, key):
    path = folder / "state.json"
    state = files.json(path, files.pin(path))
    require(state["phase"] in ("verified", "accepted") and not state.get("error")
            and state["receipt_sha256"] == key and folder.name == "id-" + state["request_id"]
            and state["request_id"] == ref["request_id"], "receipt absent from current state", "CONFLICT")
    return state


def _single(files, path, key, proof, candidate):
    folder, permit = path.parent, proof["permit"]
    require(folder.parent.name == "requests" and folder.parent.parent.name == "surface"
            and re.fullmatch(r"receipt-[a-f0-9]{32}\.json", path.name), "need public single receipt")
    s = _state(files, folder, permit, key)
    root = attempt(folder, permit["job_id"])
    require(s["receipt_file"] == path.name and s["permit"] == permit and s["job_id"] == root.name
            and candidate == root/"candidate.blend", "single identity mismatch")
    files.pin(root/"permit.json", digest(permit))
    plan = files.json(root/"plan.json", permit["plan_sha256"])
    written = files.json(root/"written.json", proof["written_sha256"])
    req = plan["request"]
    require(written["permit"] == permit and written["candidate_sha256"] == proof["candidate_sha256"]
            and plan["id"] == s["intent"] == permit["intent"] and req == s["base"]["request"]
            and digest(s["base"]) == s["input_sha256"], "single plan drift")
    branch = req["branch"]
    require(re.fullmatch("[a-z0-9][a-z0-9_-]{0,63}", branch)
            and branch == permit["branch"] == s["branch"]
            and req["generation"] == s["generation"] == permit["generation"], "bad branch")
    head_path = folder.parent.parent/"heads"/("branch-" + branch + ".json")
    head = files.json(head_path, files.pin(head_path)) if head_path.exists() else None
    if s["phase"] == "accepted":
        require(head and head == s["head"] and head["receipt_sha256"] == key
                and head["sha256"] == proof["candidate_sha256"] and Path(head["candidate"]) == candidate
                and head["generation"] == req["generation"]+1, "superseded accepted candidate", "CONFLICT")
    else:
        require((head is None and req["generation"] == 0) or
                (head and head["generation"] == req["generation"] and head["sha256"] == req["expected_sha256"]
                 and head["candidate"] == req["source"]), "superseded single candidate", "CONFLICT")
    actual = written["observation"]
    row = actual.get("target", actual)
    target = _target(req, row["material"], proof["report"], permit["instance_id"], row.get("author_sha256"))
    return [_source(files, req)], [target]


def _batch(files, path, key, proof, candidate):
    folder = path.parents[2]
    require(folder.parent.name == "batch" and proof["accepted"] is False
            and proof["independent_reopen"] is True, "need verified batch receipt")
    s = _state(files, folder, proof, key)
    require(s["schema"] == "surface.batch.state.v1" and s["phase"] == "verified"
            and not s["accepted"] and not s["preview"] and s["intent"] == proof["intent"]
            and s["job_id"] == s["attempts"][-1] == s["parts"][-1]["job_id"]
            and len(s["parts"]) == 3, "invalid batch state")
    binding = files.json(folder/("input-"+check_hash(s["intent"])+".json"), s["intent"])
    req = files.json(local(s["request"], ".json"), s["request_sha256"])
    require(binding["request"] == s["request"] and binding["request_sha256"] == s["request_sha256"]
            and binding["source"] == req["source"] and binding["source_sha256"] == req["expected_sha256"],
            "batch registration drift")
    for i, stage in enumerate(("plan", "write", "verify")):
        part = s["parts"][i]
        root = attempt(folder, part["job_id"]) / stage
        job = files.json(root/"job.json", part["job_sha256"])
        result = files.json(root/"result.json", part["result_sha256"])
        require(job["token"] == result["token"] == token(s, part["job_id"], i)
                and job["request_sha256"] == s["request_sha256"] and part["job_id"] in s["attempts"]
                and result["job_sha256"] == part["job_sha256"], "batch evidence drift")
        if stage == "write":
            permit, written = job["token"], result["data"]
            require(candidate == root/"candidate.blend"
                    and written["candidate_sha256"] == proof["candidate_sha256"], "wrong batch candidate")
    cold = result["data"]
    require(path == root/"receipt.json" and cold["rows"] == written["rows"]
            and digest(cold["guard"]) == proof["guard_sha256"] and
            len(req["targets"]) == len(proof["targets"]) == len(cold["rows"]), "wrong batch proof")
    targets = []
    for i, t in enumerate(req["targets"]):
        row, actual = proof["targets"][i], cold["rows"][i]
        target = _target(t, t["edit"]["name"], row["report"], identity(permit, i), actual["author_sha256"])
        require(all(row[k] == target[k] for k in ("object", "slot", "author_sha256", "material"))
                and row["author_sha256"] == actual["author_sha256"] and row["material"] == actual["material"],
                "batch target mismatch")
        targets.append(target)
    return [_source(files, req)], targets


def _reuse(files, path, proof, candidate):
    folder = path.parent
    require(path.name == "verified.json" and folder.parent.name == "reuse"
            and folder.name == "id-" + proof["request_id"] and proof["schema"] == "surface.reuse.receipt.v1"
            and proof["accepted"] is False and proof["independent_reopen"] is True, "outer reuse receipt required")
    req = files.json(local(proof["request"], ".json"), proof["request_sha256"])
    require(req["target"] == proof["target"] and req["fit"] == proof["fit"] and
            all(proof["donor"][k] == v for k, v in req["donor"].items()), "reuse request drift")
    ledger = folder/"sealed"/"requests"/folder.name
    root = attempt(ledger, proof["job_id"])
    require(candidate == root/"candidate.blend", "wrong reuse candidate")
    for name, value in proof["evidence"].items():
        part = Path(name)
        require(not part.anchor and ".." not in part.parts and ":" not in name, "indirect reuse evidence")
        files.pin(folder/part, check_hash(value))
    state = files.json(ledger/"state.json", files.held[ledger/"state.json"])
    require(re.fullmatch(r"receipt-[a-f0-9]{32}\.json", state["receipt_file"])
            and state["phase"] == "verified" and state["job_id"] == root.name, "invalid reuse state")
    child = files.json(ledger/state["receipt_file"], state["receipt_sha256"])
    require(all(child[k] == proof[k] for k in ("candidate", "candidate_sha256", "report")), "wrong child")
    target = _target(req["target"], req["target"]["name"], proof["report"], proof["instance_id"],
                     proof["author_sha256"])
    return [_source(files, req[k]) for k in ("target", "donor")], [target]


def bind(files, p):
    path = local(p["receipt"], ".json")
    candidate = local(p["file"], ".blend")
    key = check_hash(p["receipt_sha256"])
    proof = files.json(path, key)
    require(digest(proof) == key and candidate == local(proof["candidate"], ".blend")
            and check_hash(p["expected_sha256"]) == proof["candidate_sha256"],
            "wrong receipt or stale candidate", "CONFLICT")
    files.pin(candidate, p["expected_sha256"])
    if p["kind"] == "procedural":
        from ..procedural.review import bind as resolve
        sources, targets = resolve(files, path, key, proof, candidate)
    elif p["kind"] == "reuse":
        sources, targets = _reuse(files, path, proof, candidate)
    else:
        fn = _single if p["kind"] == "single" else _batch
        sources, targets = fn(files, path, key, proof, candidate)
    require(1 <= len(targets) <= 64 and len({(t["object"], t["slot"]) for t in targets}) == len(targets),
            "invalid receipt targets")
    return dict(kind=p["kind"], candidate=str(candidate), candidate_sha256=p["expected_sha256"],
                receipt=str(path), receipt_sha256=key, sources=sources, targets=targets,
                provenance_sha256=digest({str(k):v for k,v in files.held.items()}))
