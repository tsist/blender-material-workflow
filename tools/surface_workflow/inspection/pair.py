"""One checklist, two cold renders and a read-only white witness."""
from hashlib import sha256
from math import ceil, floor
from pathlib import Path
import json
import subprocess
import sys
from time import monotonic

from ..jobs import digest, encode, require
from . import contract, evidence


def implementation(files, build):
    base = contract.HERE.parent
    build["pixel_python_sha256"] = files.pin(_python(build["blender"]))
    # Capture both the material readers and their host-side dependencies.
    for sub in ("", "batch", "exchange", "exchange/assembly_receive", "exchange/assembly_export",
                "host", "layers", "studio", "rebind", "grip", "lineage"):
        for path in (base/sub).glob("*.py"):
            build["code"][str(path)] = files.pin(path)


def _python(blender):
    return Path(blender).parent/"5.3/python/bin/python.exe"


def _diagnostics(rt, deadline, plan, images, domain):
    # Direct clients need no local numpy or OpenImageIO install. Always use
    # the same Blender Python as the public Windows launcher.
    python = _python(rt.blender)
    if Path(sys.executable).resolve() == python:
        return _compare(plan, images, domain)
    remaining = deadline-monotonic()
    require(remaining > 0, "inspection timed out", "TIMEOUT")
    proc = subprocess.run([str(python), "-I", "-B", str(contract.HERE/"pair_pixels.py")],
                          input=encode([plan, images, domain]), capture_output=True, timeout=remaining)
    require(proc.returncode == 0, "pixel verification failed: " + proc.stderr.decode("utf8","replace")[-512:])
    return json.loads(proc.stdout)


def _pixels(frame, view):
    # The public CLI runs Blender's bundled Python. Re-decode both inputs on
    # verify as well, independently of the pixel witness made while rendering.
    import numpy as np
    import OpenImageIO as oiio

    reader = oiio.ImageInput.open(frame["file"])
    require(reader is not None, "cannot open pair image")
    try:
        spec = reader.spec()
        require((spec.width,spec.height) == (view["width"],view["height"]) and spec.nchannels in (3,4),
                "pair image shape drift")
        rgb = np.ascontiguousarray(reader.read_image(format=oiio.UINT8)[:,:,:3])
        require(sha256(rgb).hexdigest() == frame["pixels_sha256"] and
                np.max(np.ptp(rgb,axis=(0,1))) > 2, "wrong decoded RGB or flat image")
        return rgb
    finally:
        reader.close()


def _region(delta, box):
    """Top-left origin, bounds half-open. Display-space diagnostics only."""
    import numpy as np
    h, w = delta.shape[:2]
    left, top, right, bottom = box
    x, y, end_x, end_y = floor(left*w), floor(top*h), ceil(right*w), ceil(bottom*h)
    crop = delta[y:end_y, x:end_x]
    plane = crop.max(axis=2)
    peak = int(plane.max())
    row, col = np.unravel_index(plane.argmax(), plane.shape)
    return dict(bounds_px=[x, y, end_x, end_y], mae_rgb8=round(float(crop.mean()), 6),
                max_rgb8=peak, peak_xy=[x+int(col),y+int(row)] if peak else None,
                changed_pixels=int(np.count_nonzero(plane)))


def _compare(plan, sides, domain):
    import numpy as np
    frames, controls = [], {}
    for n, ((v, light, engine), a, b) in enumerate(zip(contract.shots(plan), sides["author"],
                                                      sides["receiver"], strict=True)):
        require(all(a[k] == b[k] for k in ("view","light","engine","camera_sha256","lighting_sha256","checks")),
                "different actual camera, lighting, engine or checkpoints")
        delta = np.abs(_pixels(a,v).astype(np.int16) - _pixels(b,v))
        difference = dict(space="display_RGB8", frame=_region(delta, [0,0,1,1]),
                          checks={c["id"]:_region(delta, c["area"]) for c in v["checks"]})
        key = dict(index=n, view=v["id"], light=light, engine=engine)
        frames.append(dict(**key, scope=v["scope"], domain=domain, author=a, receiver=b, difference=difference))
        for check in a["checks"]:
            controls.setdefault(check, []).append(dict(**key,author_sha256=a["sha256"],receiver_sha256=b["sha256"]))
    return frames, controls


def _side(side, origin, cold):
    # Deliberately project a minimal worker request. The receiver never gets
    # the author path, a registration path, or even the handoff folder.
    data = dict(kind="pair", side=side, targets=origin["targets"], registered=[],
                geometry_sha256=origin["geometry_sha256"], coverage_sha256=digest(origin["coverage"]),
                bevel=cold["bevel"])
    if side == "white":
        return dict(**data, candidate=origin["white"], candidate_sha256=origin["white_sha256"])
    data["meshes"] = {k:v for k,v in cold["geometry"]["objects"].items() if v["type"] == "MESH"}
    info = origin[side]
    if side == "receiver":
        return dict(**data, candidate=info["file"], candidate_sha256=info["expected_sha256"],
                    receiver_targets_sha256=origin["receiver_targets_sha256"])
    data["registered"] = info["targets"]
    return dict(**data, candidate=info["candidate"], candidate_sha256=info["candidate_sha256"])


def capture(root, files, rt, common, cold, saved):
    deadline = monotonic()+rt.timeout
    origin, plan = common["origin"], common["plan"]
    stages, pids, derivatives, images = {}, {}, {}, {}
    views = None
    for side in ("white","author","receiver"):
        folder = root if side == "white" else root/side
        if folder != root and saved is None:
            folder.mkdir()
        job = dict(common, id=folder.name, pair_id=root.name, origin=_side(side, origin, cold),
                   binding_sha256=digest(origin))
        stages[side], pids[side], prepared, frames = evidence.stages(
            folder, files, rt, job, saved["stages"][side] if saved is not None else None, deadline=deadline)
        if side == "white":
            white = prepared
            require(white["geometry_sha256"] == origin["geometry_sha256"]
                    and white["coverage"] == origin["coverage"], "wrong white coverage")
            continue
        asset = prepared["asset"]
        require(asset["pair"]["geometry_sha256"] == white["geometry_sha256"]
                and all(asset[k] == white[k] for k in ("scene","layer","frame","subjects")),
                "scene, frame or geometry differs from white")
        if views is None:
            views = prepared["views"]
        require(digest(views) == digest(prepared["views"]), "different actual views, lights or ray hits")
        evidence.coverage(folder, files, rt, plan, prepared, frames)
        derivatives[side] = dict(file=prepared["child"], sha256=prepared["child_sha256"],
                                 asset_sha256=digest(asset), shaders_sha256=digest(asset["pair"]["shaders"]))
        images[side] = frames
    require(derivatives["author"]["sha256"] != derivatives["receiver"]["sha256"],
            "identical derivative files")
    domain = origin["coverage"]["domain"]
    frames, controls = _diagnostics(rt, deadline, plan, images, domain)
    return dict(stages=stages, pids=pids, white_witness=white, views=views, derivatives=derivatives,
                frames=frames, controls=controls, domain=domain, coverage=origin["coverage"],
                has_whole_view=any(v["scope"] == "whole" for v in plan["views"]),
                accepted=False, independent_reopen=True)


def judgement(review, controls, domain):
    contract.fields(review, "reviewer decision domain findings")
    require(review["domain"] == domain and isinstance(review["findings"],dict)
            and review["findings"].keys() == controls.keys(), "wrong scope or incomplete review")
    findings = {}
    for key, images in controls.items():
        item = review["findings"][key]
        contract.fields(item, "verdict notes images observations")
        observations = item["observations"]
        require(digest(item["images"]) == digest(images) and isinstance(observations,list)
                and len(observations) == len(images), "need one observation per image pair: " + key)
        for row in observations:
            contract.fields(row, "author receiver comparison")
            require(all(contract.label(s,1024) for s in row.values()), "empty pair observation: " + key)
        findings[key] = {k:item[k] for k in ("verdict","notes","images")}
    evidence.judgement(dict(reviewer=review["reviewer"], decision=review["decision"], findings=findings),
                       controls)


def delivery(plan, proof, review, selected):
    """Require a reviewed full matrix, keeping diagnostic captures usable."""
    contract.fields(selected, "whole back seam close")
    views = {v["id"]:v for v in plan["views"]}
    require(proof["domain"] == "all_mesh_faces" and proof["has_whole_view"]
            and not proof["targets_without_check"] and review["decision"] == "pass",
            "full pairs, all checkpoints and a passing review required")
    require(all(isinstance(k,str) and k in views for k in selected.values())
            and len(set(selected.values())) == 4, "name four distinct inspected views")
    for role, key in selected.items():
        v = views[key]
        require(v["scope"] == ("whole" if role in ("whole","back") else "detail")
                and set(v["engines"]) == {"CYCLES","BLENDER_EEVEE"},
                "wrong scope or missing engine: " + role)
    require(len(views[selected["whole"]]["lights"]) == 2, "whole view requires both lights")
    axes = [contract._axis(views[selected[k]])[0] for k in ("whole","back")]
    require(sum(a*b for a,b in zip(*axes)) < 0, "back view must face the other side")
    seen = {(c["object"],c["slot"],e) for v in views.values()
            for c in v["checks"] for e in v["engines"]}
    require(all((t["object"],t["slot"],engine) in seen for t in proof["origin"]["targets"]
                for engine in ("CYCLES","BLENDER_EEVEE")), "missing slot in one engine")
