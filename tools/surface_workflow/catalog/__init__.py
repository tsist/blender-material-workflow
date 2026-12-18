"""Candidate recipe and native library bridges. No registration and no writes at import."""
from pathlib import Path
import json
import stat
import subprocess
from copy import deepcopy

from ..jobs import digest, encode, read, require, sha, write

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parents[2]
AUDIT = PROJECT / "runtime/audit/material-b3-catalog-20261217"
CORE = AUDIT / "target/release/surface-catalog.exe"
POLICY = "local-technical-trial-only"
ORIGIN = "blender_ai_individual_asset_origin_v1"
TRACE = "surface_catalog_instance_v1"
MASTER = "surface_catalog_master_v1"
ASSET = "MAT_BlueGrip_v001.blend"
LIBRARY = "B3 isolated materials"


def native(**request):
    p = subprocess.run([str(CORE)], input=encode(request), capture_output=True, timeout=20)
    reply = json.loads(p.stdout)
    require(p.returncode == 0 and reply["ok"], reply.get("error", "catalog process failed"))
    return reply["data"]


def accepted(jobs, head_sha256):
    """Freeze an explicitly pinned technical working version, not the latest filename."""
    jobs = Path(jobs).resolve()
    head = read(jobs/"surface/heads/branch-cabinet.json", head_sha256)
    require(head["branch"] == "cabinet" and head["request_id"] == "compose", "wrong branch or request")
    root = jobs/"surface/requests/id-compose"
    state = read(root/"state.json")
    require(state["phase"] == "accepted" and state["head"] == head and
            state["generation"] + 1 == head["generation"], "working head not accepted")
    def evidence(kind):
        key = head[kind+"_sha256"]
        file, = root.glob(kind+"-*.json")
        return read(file, key)
    receipt, review = evidence("receipt"), evidence("review")
    require(review["decision"] == "accept" and review["receipt_sha256"] == head["receipt_sha256"] and
            state["observations"][review["observation"]] == review["observation_sha256"],
            "review and receipt disagree")
    candidate = Path(head["candidate"])
    require(candidate == root/state["job_id"]/"candidate.blend" and
            receipt["permit"] == state["permit"] and receipt["report"]["independent_reopen"] and
            receipt["candidate"] == str(candidate) and
            receipt["candidate_sha256"] == head["sha256"] == sha(candidate), "wrong candidate")
    written = read(candidate.parent/"written.json", receipt["written_sha256"])
    plan = read(candidate.parent/"plan.json", state["permit"]["plan_sha256"])
    req = state["base"]["request"]
    require(written["candidate_sha256"] == head["sha256"] and plan["request"] == req and
            req["schema"] == "surface.request.v2" and req["edit"]["op"] == "compose" and
            read(jobs/"compose.request.json") == req and sha(req["source"]) == req["expected_sha256"],
            "working inputs or plan changed")
    source = dict(head_sha256=head_sha256, candidate_sha256=head["sha256"],
                  generation=head["generation"], branch=head["branch"], request=head["request_id"],
                  receipt_sha256=head["receipt_sha256"], review_sha256=head["review_sha256"])
    return dict(source=source, request=req, head=head, written=written["observation"])


def inputs(edit, obj, slot, name):
    grip = edit["grip"]
    return dict(object=obj, slot=slot, material=name, registration=edit["layers"]["recipe"]["registration"],
                uv=grip["uv"], bindings=deepcopy(grip["bindings"]), reference=grip["reference"],
                neighbour=grip["neighbours"][0])


def pack(folder, accepted_version):
    """Extract only transferable values. Prove round-trip equality before exposing the bundle."""
    req = accepted_version["request"]
    e = deepcopy(req["edit"])
    g = e["grip"]
    effects = g["effects"]
    params = g["parameters"]
    base, = e["layers"]["recipe"]["layers"]
    color, rough, metal = [x["source"]["value"] for x in base["inputs"]]
    recipe = dict(schema="surface.catalog.blue-grip.v1", color=color, base_roughness=rough,
                  metallic=metal, target_roughness=e["target_roughness"], strength=params["strength"],
                  falloff_mm=params["falloff"], size=g["size"], chip_width_mm=effects["chip"]["width_mm"],
                  drain_amount=effects["drain"]["amount"], drain_length_mm=effects["drain"]["length_mm"],
                  drain_peak=effects["drain"]["peak"], drain_threshold=effects["drain"]["threshold"],
                  cage_mm=effects["projection"]["cage_mm"], seam_width_mm=effects["seam"]["width_mm"],
                  ao_radius_mm=effects["seam"]["ao"]["radius_mm"])
    doc = native(op="pack", source=accepted_version["source"], recipe=encode(recipe).decode())
    target = inputs(e, req["object"], req["slot"], e["name"])
    e["modes"] = dict(material="independent", mask="independent")
    g.pop("probes", None)
    require(native(op="resolve", manifest=encode(doc).decode(), expected_sha256=digest(doc),
                   recipe=encode(recipe).decode(), target=target, purpose=POLICY) == e,
            "unsupported source fields or lossy profile")
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=False)
    write(folder/"recipe.json", recipe)
    return write(folder/"manifest.json", doc)


def resolve(folder, expected_sha256, target, purpose=POLICY):
    """Only two fixed package filenames are ever read. Hash expectations must come from outside."""
    root = Path(folder)
    require(root.is_absolute() and not str(root).startswith("\\\\") and root.resolve() == root,
            "expected local physical directory")
    require({p.name for p in root.iterdir()} == {"manifest.json", "recipe.json"}, "unexpected or missing file")
    def canonical(filename):
        path = root/filename
        info = path.lstat()
        require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and
                not (info.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT) and info.st_size <= 32768,
                "not a small regular package file")
        data = path.read_bytes()
        require(data == encode(read(path)), "package must be strict canonical JSON")
        return data.decode()
    return native(op="resolve", manifest=canonical("manifest.json"), expected_sha256=expected_sha256,
                  recipe=canonical("recipe.json"), target=target, purpose=purpose)


def placement(lookup, root, profile, master_sha256, datablock):
    """Return the placement produced by asset find-assets. Do not synthesize an asset identity."""
    require(lookup["matched"] == 1 and lookup["scan"]["complete"] and not lookup["scan"]["issues"] and
            lookup["profile"]["state"] == "SAVED" and
            Path(lookup["profile"]["preferences_file"]) == profile/"config/userpref.blend" and
            sha(profile/"config/userpref.blend") == lookup["profile"]["sha256"], "ambiguous library lookup")
    item, = lookup["items"]
    result = item["placement"]
    lib = dict(name=LIBRARY, path=str(root))
    require(result and result["library"] == lookup["library"] == lib, "wrong library")
    asset = result["asset"]
    require(asset["type"] == "Material" and asset["source"] == "native" and
            Path(asset["file"]) == root/ASSET and asset["datablock"] == datablock and
            asset["expected_sha256"] == master_sha256 == sha(root/ASSET), "wrong native material source")
    return result
