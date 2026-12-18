"""Join an independently pinned author to a public assembly and its local receive proofs."""
import re

from ..exchange.assembly_receive import contract as assembly
from ..jobs import digest, require
from ..transfer.frozen import check_hash, local
from . import sources
from .contract import BUILD, fields

BASE = "schema op kind author receiver white white_sha256 manifest manifest_sha256 targets domain checklist checklist_sha256"


def _author(files, a):
    require(isinstance(a, dict), "missing author")
    if a.get("kind") == "external":
        fields(a, "kind file expected_sha256")
        path = local(a["file"], ".blend")
        # The external route is for independently attested files, not a way
        # to demote a live ledger candidate after its registration expires.
        require(not (path.name.lower() == "candidate.blend" and
                     any(p.name.lower() in ("batch", "requests", "reuse", "procedural") for p in path.parents)),
                "registered candidate needs its author receipt")
        files.pin(path, check_hash(a["expected_sha256"]))
        return dict(kind="external", candidate=str(path), candidate_sha256=a["expected_sha256"],
                    targets=[], trust="caller_pinned_author")
    fields(a, "kind file expected_sha256 receipt receipt_sha256")
    require(a["kind"] in ("batch", "single", "reuse", "procedural"), "unknown author kind")
    return sources.bind(files, a)


def _package(files, p):
    white = assembly.local(local(p["white"], ".blend"))
    path = assembly.local(local(p["manifest"], ".json"))
    files.pin(white, check_hash(p["white_sha256"]))
    require(path.name == "manifest.json" and path.stat().st_size <= 1 << 20, "invalid manifest")
    manifest = files.json(path, p["manifest_sha256"])
    assembly.validate(manifest, p["white_sha256"])
    targets = [{k:t[k] for k in ("object", "slot", "uv")} for t in manifest["targets"]]
    require(digest(targets) == digest(p["targets"]), "missing, reordered or unexpected slot or UV")
    for t in manifest["targets"]:
        for role, entry in t["maps"].items():
            image = assembly.local(path.parent / entry["path"])
            require(image.stat().st_size <= 32 << 20, "assembly PNG too large")
            files.pin(image, entry["sha256"])
            assembly.png(image.read_bytes(), role, entry.get("resolution",t["resolution"]))
    return manifest


def _stage(files, folder, tag, key, manifest, blend_sha):
    """Read the actual receive jobs, not the CLI wrapper or an export sidecar.

    Do not dereference scripts, original input paths, pending output or author
    files named by the receiver. Archived B7 workers can differ from today's.
    """
    root = folder / tag
    stage = files.json(root/"result.json", key)
    request = files.json(root/"job.json", files.pin(root/"job.json"))
    pending = folder/"pending"/"assembly.blend"
    task = dict(manifest=manifest, blend=str(pending))
    if tag == "build":
        task.update(source=str(folder/"input"))
        src = manifest["white_sha256"]
    else:
        task.update(expected=blend_sha)
        src = blend_sha
    require(digest(request) == digest(task) and stage["source_sha256"] == src
            and stage["blend_sha256"] == blend_sha and stage["host"] == BUILD
            and stage["threads"] == 1 and stage["external"] == [] and stage["surface_modules"] == []
            and stage["files"]["worker.py"] == check_hash(stage["script_sha256"]),
            "inconsistent receiver job or result: " + tag)
    process = files.json(root/"process.json", files.pin(root/"process.json"))
    argv = process["argv"]
    require(process["returncode"] == 0 and process["script_sha256"] == stage["script_sha256"]
            and argv[1:] == ["--background", "--factory-startup", "--disable-autoexec",
                             "--offline-mode", "-t", "1", "--python-exit-code", "1", "--python",
                             stage["script"], "--", str(root/"job.json")], "wrong receive process")
    log = root/"host.log"
    files.pin(log)
    stamps = re.findall(rb"(?m)^ASSEMBLY_RECEIVE (\d+) ([a-f0-9]{64})\r?$", log.read_bytes())
    require(stamps == [(str(stage["pid"]).encode(), key.encode())], "receiver log mismatch")
    return stage


def _receiver(files, p, manifest):
    r = p["receiver"]
    fields(r, "file expected_sha256 receipt receipt_sha256")
    blend = assembly.local(local(r["file"], ".blend"))
    path = assembly.local(local(r["receipt"], ".json"))
    folder = path.parent.parent
    require(path == folder/"result"/"receipt.json" and blend == folder/"result"/"assembly.blend"
            and re.fullmatch("receive-[0-9a-f]{16}", folder.name), "expected assembly-receive result")
    receipt = files.json(path, r["receipt_sha256"])
    fields(receipt, "blend blend_sha256 host independent_reopen coverage targets white_sha256 "
                    "manifest_sha256 author_sha256_claim author_verified receipt local_only "
                    "max_bevel_ulp stages elapsed")
    fields(receipt["stages"], "build reopen")
    require(receipt["receipt"] == str(path) and receipt["blend"] == str(blend)
            and receipt["blend_sha256"] == check_hash(r["expected_sha256"])
            and receipt["host"] == BUILD and receipt["independent_reopen"] is True
            and receipt["author_verified"] is False and receipt["local_only"] is True
            and receipt["author_sha256_claim"] == manifest["author_sha256"]
            and receipt["manifest_sha256"] == p["manifest_sha256"]
            and receipt["white_sha256"] == p["white_sha256"], "wrong receive receipt")
    files.pin(blend, r["expected_sha256"])
    require(p["domain"] in ("all_mesh_faces", "partial") and receipt["coverage"]["domain"] == p["domain"],
            "wrong coverage: partial delivery requires explicit partial domain")
    request = files.json(folder/"request.json", files.pin(folder/"request.json"))
    fields(request, "white white_sha256 manifest expected_sha256")
    require(request["expected_sha256"] == p["manifest_sha256"]
            and request["white_sha256"] == p["white_sha256"], "wrong receive input")
    built, cold = [_stage(files, folder, tag, receipt["stages"][tag], manifest, r["expected_sha256"])
                   for tag in ("build", "reopen")]
    require(cold["pid"] != built["pid"] and cold["script"] == built["script"]
            and cold["files"] == built["files"] and cold["geometry"] == built["geometry"] == built["before"]
            and all(digest(built[k]) == digest(cold[k]) == digest(receipt[k]) for k in ("targets","coverage"))
            and receipt["max_bevel_ulp"] == assembly.compare_bevel(built["before_bevel"], cold["bevel"]),
            "inconsistent build/reopen proof or receipt")
    require(len(receipt["targets"]) == len(manifest["targets"]), "wrong receiver target count")
    for row, t in zip(receipt["targets"], manifest["targets"], strict=True):
        require(all(row[k] == t[k] for k in ("object", "slot", "uv")) and row["link"] == "DATA"
                and set(row["maps"]) == set(t["maps"]), "receiver slot, UV or role drift")
        for role, desc in t["maps"].items():
            actual = row["maps"][role]
            require(actual["file"] == "//" + desc["path"] and actual["sha256"] == desc["sha256"]
                    and actual["size"] == desc.get("resolution",t["resolution"]), "wrong map binding: " + role)
    return receipt, cold


def bind(files, p):
    author = _author(files, p["author"])
    manifest = _package(files, p)
    require(manifest["author_sha256"] == author["candidate_sha256"], "wrong author for this assembly")
    if author["kind"] != "external":
        registered = {(t["object"], t["slot"]) for t in author["targets"]}
        exported = {(t["object"], t["slot"]) for t in p["targets"]}
        # A local retouch receipt lists only touched slots. Full delivery must
        # include those and re-inspects inherited slots on the very same blend.
        if p["domain"] == "all_mesh_faces":
            require(registered <= exported, "registered edit missing from full delivery")
            author["inherited"] = [t for t in p["targets"] if (t["object"],t["slot"]) not in registered]
        else:
            require(exported <= registered, "unregistered partial delivery")
    receipt, cold = _receiver(files, p, manifest)
    require(len({author["candidate_sha256"], receipt["blend_sha256"], p["white_sha256"]}) == 3,
            "author, white and assembly must be distinct")
    # A Windows path may arrive with either separator. Use the verified
    # Path spelling before hashing the worker job, just as the host does.
    receiver = dict(p["receiver"], file=receipt["blend"], receipt=receipt["receipt"])
    origin = dict(kind="pair", author=author, receiver=receiver, white=str(local(p["white"],".blend")),
                  white_sha256=p["white_sha256"], manifest=str(local(p["manifest"],".json")),
                  manifest_sha256=p["manifest_sha256"],
                  targets=manifest["targets"], coverage=receipt["coverage"], stages=receipt["stages"],
                  receiver_targets_sha256=digest(receipt["targets"]), geometry_sha256=digest(cold["geometry"]),
                  provenance_sha256=digest({str(k):v for k,v in files.held.items()}))
    return origin, cold
