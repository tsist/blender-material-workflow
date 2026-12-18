"""Closed checklist. All offsets and spans are world metres, Z up."""
from math import dist, isfinite
from pathlib import Path
import re

from ..jobs import require

HERE = Path(__file__).resolve().parent
BUILD = "5.3.0 02f0899d78e3"


def project_tools():
    # Isolated audit stages and the installed package share the same project CLI.
    for root in HERE.parents:
        if (root/"blenderctl.ps1").is_file() and (root/"tools/blenderctl/rendering.py").is_file():
            return root/"tools"
    raise RuntimeError("workspace blenderctl + lighting tools required")


def fields(obj, names):
    require(isinstance(obj, dict) and set(obj) == set(names.split()), "expected only "+names, "INVALID_REQUEST")


def label(value, size=1024):
    return isinstance(value, str) and value.strip() and len(value) <= size and "\0" not in value


def _id(value, seen):
    require(isinstance(value, str) and re.fullmatch("[a-z][a-z0-9_-]{0,47}", value)
            and value not in seen, "missing/duplicate id: " + str(value))
    seen.add(value)


def _number(value):
    return type(value) in (int, float) and -1e5 <= value <= 1e5 and isfinite(value)


def _axis(view):
    eye, aim = view["eye"], view["aim"]
    for v in (eye, aim):
        require(isinstance(v, list) and len(v) == 3 and all(map(_number, v)), "invalid eye or aim")
    length = dist(eye, aim)
    require(length > .0001 and _number(view["span"]) and .0001 < view["span"] < 1e4,
            "invalid camera distance/span")
    axis = [(a-b)/length for a,b in zip(eye, aim)]
    depth = sum(x*y for x,y in zip(aim, axis))
    return axis, [x-depth*y for x,y in zip(aim, axis)]


def validate(plan, targets, *, pair=False):
    fields(plan, "schema scene context samples exposure views")
    require(plan["schema"] == "surface.inspection.plan.v1" and label(plan["scene"], 255)
            and type(plan["samples"]) is int and 1 <= plan["samples"] <= 128
            and _number(plan["exposure"]) and -6 <= plan["exposure"] <= 6, "invalid plan or settings")
    context = plan["context"]
    require(isinstance(context, list) and all(label(x, 255) for x in context)
            and len(set(context)) == len(context) and not {t["object"] for t in targets}.intersection(context),
            "context must exclude receipt targets")
    views = plan["views"]
    require(isinstance(views, list) and 1 <= len(views) <= 16, "expected 1..16 views")
    ids, points, cameras = set(), set(), []
    for v in views:
        fields(v, "id scope eye aim span width height lights engines checks")
        _id(v["id"], ids)
        require(v["scope"] in ("whole", "detail") and all(type(v[k]) is int and 96 <= v[k] <= 2048
                for k in ("width", "height")), "invalid scope/resolution")
        direction, center = _axis(v)
        for axis, old, width in cameras:
            # Equal projections with different names, camera depths or pixel counts are one view.
            require(dist(direction, axis) > 1e-4 or dist(center, old) > .0005*width
                    or abs(width-v["span"]) > .0005*width, "duplicate orthographic view")
        cameras.append((direction, center, v["span"]))
        for key, allowed in (("lights", {"left","right"}), ("engines", {"CYCLES","BLENDER_EEVEE"})):
            choices = v[key]
            require(isinstance(choices, list) and 1 <= len(choices) <= 2 and
                    all(isinstance(x, str) and x in allowed for x in choices)
                    and len(set(choices)) == len(choices), "invalid or repeated "+key)
        require(isinstance(v["checks"], list) and 1 <= len(v["checks"]) <= 16, "missing checks")
        for c in v["checks"]:
            fields(c, "id object slot area question")
            _id(c["id"], points)
            box = c["area"]
            require(label(c["question"]) and label(c["object"], 255) and c["object"] not in context
                    and type(c["slot"]) is int and 0 <= c["slot"] <= 32766
                    and isinstance(box, list) and len(box) == 4 and all(map(_number,box))
                    and 0 <= box[0] < box[2] <= 1 and 0 <= box[1] < box[3] <= 1,
                    "invalid checkpoint "+c["id"])
    if pair:
        selected = {(t["object"],t["slot"]) for t in targets}
        require(all((c["object"],c["slot"]) in selected for v in views for c in v["checks"]),
                "checkpoint outside delivered slots")
    else:
        require(any(v["scope"] == "whole" for v in views), "whole view required")
    require(len(list(shots(plan))) <= 32, "at most 32 renders")


def shots(plan):
    for v in plan["views"]:
        for light in v["lights"]:
            for engine in v["engines"]:
                yield v, light, engine


def spec(plan, view, engine, camera, layer, frame):
    cpu = engine == "CYCLES"
    return dict(scene=plan["scene"], view_layer=layer, camera=camera, engine=engine,
                frames=[frame], width=view["width"], height=view["height"], samples=plan["samples"],
                device=dict(backend="CPU" if cpu else "GRAPHICS"), format="PNG", depth="8",
                transparent=False, compositor=False, passes=[], motion_blur=0,
                color=dict(view="AgX", look="AgX - Medium High Contrast", exposure=plan["exposure"], gamma=1),
                denoise=cpu, **(dict(denoising_use_gpu=False) if cpu else {}))
