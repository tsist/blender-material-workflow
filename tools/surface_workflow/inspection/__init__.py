"""Render, verify and record an agent inspection. No branch or database writes."""
from contextlib import ExitStack
from pathlib import Path
from time import monotonic
import re
import uuid

from ..jobs import CORE, Failure, Runtime, digest, encode, require, write
from ..transfer.frozen import Frozen, check_hash, local
from . import contract, evidence, sources, pair, pair_sources

BASE = "schema op kind file expected_sha256 receipt receipt_sha256 checklist checklist_sha256"
EXTRA = {"capture":"", "verify":" evidence evidence_sha256", "record":" evidence evidence_sha256 review",
         "verify-record":" evidence evidence_sha256 record_sha256",
         "verify-delivery":" evidence evidence_sha256 record_sha256 views"}


def _request(p):
    require(isinstance(p,dict) and isinstance(p.get("op"),str) and p["op"] in EXTRA,
            "expected capture, verify, record, verify-record or verify-delivery", "INVALID_REQUEST")
    paired = p.get("kind") == "pair"
    require(paired or p["op"]!="verify-delivery", "delivery verification requires a pair")
    contract.fields(p,(pair_sources.BASE if paired else BASE) + EXTRA[p["op"]])
    require(p["schema"] == "surface.inspection.v1" and (paired or
            (p["kind"] in ("batch","single","reuse","procedural") and all(isinstance(p[k],str) for k in BASE.split()))),
            "invalid source or schema", "INVALID_REQUEST")
    require(len(encode(p)) < 4_194_304, "request too large", "RESOURCE_LIMIT")


def _run(p, rt, parent, files):
    paired = p["kind"] == "pair"
    if paired:
        origin, cold = pair_sources.bind(files,p)
    else:
        origin = sources.bind(files,p)
    checklist = local(p["checklist"], ".json")
    plan = files.json(checklist,p["checklist_sha256"])
    contract.validate(plan,origin["targets"],pair=paired)
    build = evidence.implementation(files,rt.blender)
    if paired:
        pair.implementation(files,build)
    if p["op"] == "capture":
        root = parent/uuid.uuid4().hex
        root.mkdir(parents=True)
        require(root.resolve() == root, "indirect job directory")
        saved = None
    else:
        path = local(p["evidence"],".json")
        root = path.parent
        require(root.parent == parent and re.fullmatch("[a-f0-9]{32}",root.name)
                and path.name == "evidence.json", "expected inspection in this jobs directory")
        saved = files.json(path,p["evidence_sha256"])
        require(origin == saved["origin"] and build == saved["implementation"]
                and str(checklist) == saved["checklist"] and p["checklist_sha256"] == saved["checklist_sha256"],
                "stale candidate, checklist, receipt, source or implementation", "CONFLICT")
    common = dict(id=root.name, origin=origin, plan=plan, checklist_sha256=p["checklist_sha256"],
                  implementation_sha256=digest(build))
    hits = {(c["object"],c["slot"]) for v in plan["views"] for c in v["checks"]}
    pending = [[t["object"],t["slot"]] for t in origin["targets"] if (t["object"],t["slot"]) not in hits]
    proof = dict(schema="surface.inspection.evidence.v1", origin=origin, implementation=build,
                 checklist=str(checklist), checklist_sha256=p["checklist_sha256"], plan=plan,
                 targets_without_check=pending, independent_reopen=True, accepted=False)
    if paired:
        proof.update(pair.capture(root,files,rt,common,cold,saved))
        identity = dict(kind="pair", author_kind=origin["author"]["kind"],
                        author_sha256=origin["author"]["candidate_sha256"],
                        receiver_sha256=origin["receiver"]["expected_sha256"],
                        receipt_sha256=origin["receiver"]["receipt_sha256"],
                        white_sha256=origin["white_sha256"], manifest_sha256=origin["manifest_sha256"],
                        domain=proof["domain"], has_whole_view=proof["has_whole_view"])
        details = {k:proof[k] for k in ("derivatives","coverage","views")}
    else:
        stages, pids, prepared, frames = evidence.stages(
            root,files,rt,common,None if saved is None else saved["stages"])
        proof.update(stages=stages, pids=pids, asset_sha256=digest(prepared["asset"]),
                     subjects=prepared["asset"]["subjects"], views=prepared["views"], frames=frames,
                     controls=evidence.coverage(root,files,rt,plan,prepared,frames))
        identity = dict(candidate_sha256=origin["candidate_sha256"],receipt_sha256=origin["receipt_sha256"])
        details = dict(derivative=prepared["child"], derivative_sha256=prepared["child_sha256"])
        proof.update(details)
    path = root/"evidence.json"
    key = digest(proof)
    if saved is None:
        files.pin(path,write(path,proof))
    else:
        require(key == p["evidence_sha256"] and proof == saved,
                "inspection inconsistent with worker evidence", "CONFLICT")
    result = dict(evidence=str(path),evidence_sha256=key, **identity, **details,
                  independent_reopen=True, accepted=False, targets_without_check=pending,
                  frames=proof["frames"], controls=proof["controls"])
    if p["op"] in ("record","verify-record","verify-delivery"):
        record = root/"review.json"
        if p["op"] == "record":
            review = p["review"]
            require(not record.exists(), "inspection already reviewed, capture again", "CONFLICT")
        else:
            review = files.json(record,check_hash(p["record_sha256"]))["review"]
        if paired:
            pair.judgement(review,proof["controls"],proof["domain"])
        else:
            evidence.judgement(review,proof["controls"])
        decision = dict(schema="surface.inspection.review.v1", evidence_sha256=key, **identity,
                        checklist_sha256=proof["checklist_sha256"], review=review, accepted=False)
        if paired:
            decision.update(targets_without_check=pending)
        if p["op"] == "record":
            files.pin(record,write(record,decision))
        else:
            require(digest(decision) == p["record_sha256"], "different record or inspection", "CONFLICT")
        if p["op"] == "verify-delivery":
            pair.delivery(plan, proof, review, p["views"])
            result.update(delivery_views=p["views"], scope_verified=True)
        result.update(record=str(record), record_sha256=digest(decision), review=review)
    return result


def execute(params, *, blender, jobs_dir, timeout=600, core=None):
    """Return a plain dict. Raise jobs.Failure on invalid input or failed evidence."""
    start = monotonic()
    try:
        _request(params)
        require(core is None or Path(core) == CORE, "only the bundled Surface core is supported")
        require(type(timeout) in (int,float) and 0 < timeout <= 86400, "invalid timeout")
        base = Path(jobs_dir)
        require(re.match(r"^[a-zA-Z]:[\\/]", str(base)) and ":" not in str(base)[2:]
                and base.resolve() == base and (base/"inspection").resolve() == base/"inspection",
                "direct absolute jobs directory required")
        rt = Runtime(local(blender,".exe"),base,timeout)
        with ExitStack() as stack:
            result = _run(params,rt,base/"inspection",Frozen(stack))
        return dict(result, seconds=round(monotonic()-start,3), timings=rt.timings)
    except Failure:
        raise
    except Exception as exc:
        from ..transfer.cli import code_of
        raise Failure(f"inspection: {type(exc).__name__}: {exc}",code_of(exc)) from exc
