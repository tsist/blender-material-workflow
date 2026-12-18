"""Shared request, attempt and evidence identities. No Blender imports."""
from pathlib import Path
import re

from ..jobs import HERE, CORE, digest, require
from ..transfer.frozen import check_hash, local

STEPS = ("plan", "write", "verify")
PHASES = ("registered", "planned", "written", "verified")
MODULE = Path(__file__).resolve().parent


def implementation(files, blender):
    # Include the batch worker, not just the single-target engine's adapter hash.
    paths = [p for folder in ("", "batch", "host", "grip", "layers", "studio", "lineage")
             for p in (HERE / folder).glob("*.py")]
    for folder, names in (("transfer", "__init__ frozen runtime cli steps"),
                          ("portable", "__init__ guard"), ("rebind", "__init__ host")):
        paths.extend(HERE / folder / (name + ".py") for name in names.split())
    return dict(core=str(CORE), core_sha256=files.pin(CORE), blender=str(blender),
                blender_sha256=files.pin(blender), build="5.3.0 02f0899d78e3",
                adapter={p.relative_to(HERE).as_posix(): files.pin(p) for p in paths})


def _pin_png(files, path, key):
    png = local(path, ".png")
    require(png.stat().st_size <= 67108864, "PNG limit exceeded", "RESOURCE_LIMIT")
    files.pin(png, check_hash(key))


def bind(files, path, key, blender):
    request = files.json(path, key)
    targets = request.get("targets")
    require(set(request) == {"schema", "source", "expected_sha256", "targets"}
            and request["schema"] == "surface.batch.v1" and isinstance(targets, list)
            and 1 <= len(targets) <= 64, "expected surface.batch.v1 with 1..64 targets", "INVALID_REQUEST")
    files.pin(local(request["source"], ".blend"), check_hash(request["expected_sha256"]))
    pairs, names = set(), set()
    operation = None
    for i, t in enumerate(targets):
        require(isinstance(t, dict) and set(t) == {"object", "slot", "expected_material", "edit"}
                and isinstance(t["object"], str) and type(t["slot"]) is int
                and isinstance(t["edit"], dict) and isinstance(t["edit"].get("name"), str),
                f"target {i}: expected object, slot, expected_material and edit", "INVALID_REQUEST")
        edit = t["edit"]
        op = edit.get("op")
        require((op == "compose" and t["expected_material"] is None and edit.get("grip") is None)
                or (op == "retouch" and isinstance(t["expected_material"], str)),
                f"target {i}: expected empty plain compose or named retouch", "INVALID_REQUEST")
        require(operation is None or operation == op, "cannot mix compose and retouch", "INVALID_REQUEST")
        operation = op
        pair, name = (t["object"], t["slot"]), edit["name"]
        require(pair not in pairs and name not in names, f"target {i}: duplicate slot or material name",
                "INVALID_REQUEST")
        pairs.add(pair)
        names.add(name)
        if op == "retouch":
            # Rust prepare validates the closed v2 change. Only a replacement
            # has an external dependency; old PNGs come from the pinned blend.
            change = edit.get("change")
            require(isinstance(change, dict), f"target {i}: expected change", "INVALID_REQUEST")
            if change.get("op") == "replace_image":
                _pin_png(files, change["path"], change["sha256"])
            continue
        layers = edit["layers"]
        paths, images = layers["paths"], layers["recipe"]["images"]
        require(isinstance(paths, dict) and isinstance(images, list)
                and len(paths) == len(images) <= 128 and set(paths) == {r["id"] for r in images},
                f"target {i}: image set mismatch", "INVALID_REQUEST")
        for row in images:
            _pin_png(files, paths[row["id"]], row["sha256"])
    binding = dict(request=str(path), request_sha256=key, source=request["source"],
                   source_sha256=request["expected_sha256"], engine=implementation(files, blender))
    return request, binding


def single(request, target):
    return dict(schema="surface.request.v2", branch="batch", generation=0,
                source=request["source"], expected_sha256=request["expected_sha256"], **target)


def attempt(root, job):
    require(isinstance(job, str) and re.fullmatch("[0-9a-f]{32}", job), "invalid batch job", "CONFLICT")
    folder = root / job
    require(folder.resolve() == folder, "indirect batch directory", "CONFLICT")
    return folder


def token(state, job, index):
    return dict(request_id=state["request_id"], intent=state["intent"], job_id=job,
                stage=STEPS[index], prefix=digest(state["parts"][:index]))


def identity(write_token, i):
    return digest([write_token, i])[:32]


def authorize(root, job, state):
    """A delayed worker must still own this stage under the per-attempt lock."""
    i = len(state["parts"])
    require(i < len(STEPS) and root == attempt(root.parent.parent, state["job_id"]) / STEPS[i]
            and root.parent.parent.name == "id-" + state["request_id"]
            and job["token"] == token(state, state["job_id"], i)
            and job["request"] == state["request"] and job["request_sha256"] == state["request_sha256"]
            and not state["error"] and state["phase"] == PHASES[i]
            and (i == 0 or not state["preview"]), "expired batch permit", "CONFLICT")
