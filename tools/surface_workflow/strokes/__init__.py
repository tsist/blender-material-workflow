"""Reproducible local edits of an ordinary scalar layer mask. No bpy required."""
from contextlib import ExitStack
from pathlib import Path
import re
import shutil
import uuid

from ..jobs import CORE, Failure, Runtime, digest, encode, require, write
from ..recipes.compile import fields
from ..transfer.frozen import Frozen, check_hash, local

SCHEMA = "surface.strokes.v1"
RECEIPT = "surface.strokes.receipt.v1"


def _file(files, ref):
    fields(ref, "path sha256")
    path = local(ref["path"], ".png")
    require(path.stat().st_size <= 67108864, "PNG limit exceeded", "RESOURCE_LIMIT")
    files.pin(path, check_hash(ref["sha256"]))
    return path


def _request(files, p):
    fields(p, "schema op image source strokes undo", "protect")
    require(p["schema"] == SCHEMA and p["op"] == "paint", "expected paint request")
    require(isinstance(p["image"], str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,47}", p["image"]),
            "invalid layer image id", "INVALID_REQUEST")
    require(len(encode(p)) <= 2_097_152, "stroke request limit", "RESOURCE_LIMIT")
    for key in ("source", "protect"):
        if key in p:
            _file(files, p[key])


def _save(files, path, data):
    return dict(path=str(path), sha256=files.pin(path, write(path, data)))


def _verify(rt, files, ref):
    fields(ref, "path sha256")
    receipt = local(ref["path"], ".json")
    data = files.json(receipt, check_hash(ref["sha256"]))
    fields(data, "schema replay output report core_sha256")
    require(data["schema"] == RECEIPT and receipt.name == "receipt.json", "expected stroke receipt")
    root = receipt.parent
    for key, name in (("replay", "replay.json"), ("output", "mask.png")):
        fields(data[key], "path sha256")
        require(Path(data[key]["path"]) == root/name, "wrong stroke artifact")
    p = files.json(root/"replay.json", check_hash(data["replay"]["sha256"]))
    _request(files, p)
    for key in ("source", "protect"):
        if key in p:
            require(Path(p[key]["path"]) == root/(key+".png"), "disconnected stroke input")
    _file(files, data["output"])
    replayed = rt.native("strokes", body=p)
    require(replayed["sha256"] == data["output"]["sha256"] and digest(replayed) == digest(data["report"]),
            "stroke replay mismatch", "CONFLICT")
    return p, data


def _paint(rt, files, params, old, core_key):
    _request(files, params)
    # Compute the entire result before opening any output. The second process
    # repeats the operation against the private copies, never the live artwork.
    report = rt.native("strokes", body=params)
    root = rt.root.parent/"strokes"/uuid.uuid4().hex
    require(root.resolve() == root, "indirect stroke directory")
    root.mkdir(parents=True)
    p = dict(params)
    for key in ("source", "protect"):
        if key in p:
            dest = root/(key+".png")
            with open(p[key]["path"], "rb") as src, dest.open("xb") as out:
                shutil.copyfileobj(src, out)
            files.pin(dest, p[key]["sha256"])
            p[key] = dict(p[key], path=str(dest))
    replay = _save(files, root/"replay.json", p)
    output = root/"mask.png"
    actual = rt.native("strokes", body=p, output=str(output))
    require(digest(actual) == digest(report), "mask changed after preview", "CONFLICT")
    mask = dict(path=str(output), sha256=files.pin(output, report["sha256"]))
    base = dict(schema=RECEIPT, replay=replay, output=mask, report=report, core_sha256=core_key)
    receipt = _save(files, root/"receipt.json", base)
    verify = _save(files, root/"verify.json", dict(schema=SCHEMA, op="verify", receipt=receipt))
    result = dict(base, phase="verified", receipt=receipt, verify=verify,
                  draft_images={p["image"]:dict(mask, role="Non-Color")})
    if old["sha256"] != mask["sha256"]:
        result["change"] = dict(mask, op="replace_image", image=p["image"], expected_sha256=old["sha256"])
    return result


def execute(params, *, blender, jobs_dir, timeout=600, core=None):
    """Consume the SHA-pinned JSON body supplied by the Surface CLI."""
    try:
        require(core is None or Path(core) == CORE, "only the bundled Surface core is supported")
        require(type(timeout) in (int, float) and 0 < timeout <= 86400, "invalid timeout")
        require(isinstance(params, dict) and params.get("schema") == SCHEMA, "expected "+SCHEMA, "INVALID_REQUEST")
        base = Path(jobs_dir)
        require(re.match(r"^[A-Za-z]:[\\/]", str(base)) and ":" not in str(base)[2:] and base.resolve() == base,
                "direct absolute jobs directory required")
        rt = Runtime(blender, base, timeout)
        with ExitStack() as stack:
            files = Frozen(stack)
            key = files.pin(CORE)
            op = params.get("op")
            if op == "paint":
                result = _paint(rt, files, params, params["source"], key)
            elif op in ("verify", "undo"):
                fields(params, "schema op receipt" + (" ids" if op == "undo" else ""))
                p, data = _verify(rt, files, params["receipt"])
                if op == "verify":
                    result = dict(data, phase="verified", receipt=params["receipt"], replay_core_sha256=key)
                else:
                    ids = params["ids"]
                    require(isinstance(ids, list) and ids, "undo requires stroke ids", "INVALID_REQUEST")
                    result = _paint(rt, files, dict(p, undo=p["undo"] + ids), data["output"], key)
            else:
                raise Failure("use paint, undo or verify", "INVALID_REQUEST")
        return dict(result, op=op, request_sha256=digest(params), accepted=False, timings=rt.timings)
    except Failure:
        raise
    except Exception as exc:
        from ..transfer.cli import code_of
        raise Failure(f"strokes: {type(exc).__name__}: {exc}", code_of(exc)) from exc
