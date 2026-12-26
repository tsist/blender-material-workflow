"""Author inputs live in one project. The delivery recipe remains surface.tile.v1."""
from copy import deepcopy
import math
import re

from ...jobs import digest, encode, require
from ..contract import check, dimensions, number, validate

SCHEMA = "surface.tile.author.v1"
MARK = "surface_tile_author"
STAMP = "surface_tile_author_digest"
WET_INPUTS = {"base_color", "roughness", "metallic", "height"}
WET_OUTPUTS = WET_INPUTS | {"normal", "ao", "coat_roughness", "coat_weight",
                            "displacement", "detail_normal"}


def ident(name):
    check(isinstance(name, str) and re.fullmatch(r"[a-z0-9][a-z0-9_.-]{0,62}", name),
          "expected a short, stable lower-case id")
    return name


def label(name):
    check(isinstance(name, str) and name and name.isprintable() and name == name.strip()
          and len(name.encode()) <= 63, "invalid part label")


def vector(value, n, a, b):
    return type(value) is list and len(value) == n and all(number(v, a, b) for v in value)


def cell_rect(spec, target):
    """Translate the author's grid to a possibly split PNG rectangle, top-left origin."""
    grid = spec.get("grid")
    if not grid:
        return None
    w, h = dimensions(spec["recipe"]["resolution"])
    sx, sy = grid["shift_px"]
    dx, dy = w // grid["columns"], h // grid["rows"]
    row = next(v for v in grid["cells"] if v["id"] == target)
    return [(row["col"] * dx + sx) % w, (row["row"] * dy + sy) % h, dx, dy]


def cell_at(spec, u, v):
    """UV coordinates (V up), with REPEAT on both axes. IDs never depend on list order."""
    check(number(u, -1e6, 1e6) and number(v, -1e6, 1e6), "invalid UV")
    g = spec["grid"]
    w, h = dimensions(spec["recipe"]["resolution"])
    x = math.floor((u % 1) * w) % w
    y = h - 1 - math.floor((v % 1) * h) % h
    i = (x - g["shift_px"][0]) % w // (w // g["columns"])
    j = (y - g["shift_px"][1]) % h // (h // g["rows"])
    return next(c for c in g["cells"] if (c["col"], c["row"]) == (i, j))


def grid_ids(g, w, h):
    check(isinstance(g, dict) and set(g) == {"rows", "columns", "shift_px", "cells"}, "grid fields")
    nx, ny, xy = g["columns"], g["rows"], g["shift_px"]
    check(all(type(n) is int and 1 <= n <= 4096 for n in (nx, ny)) and nx*ny <= 4096
          and not w % nx and not h % ny, "grid must divide the texture dimensions")
    check(type(xy) is list and len(xy) == 2 and
          all(type(n) is int and abs(n) < limit for n, limit in zip(xy, (w,h))), "invalid shift_px")
    check(type(g["cells"]) is list and len(g["cells"]) == nx*ny, "incomplete cell table")
    ids, used = set(), set()
    for c in g["cells"]:
        check(type(c) is dict and set(c) == {"id","col","row","mould","quarter"}, "cell fields")
        pos = c["col"], c["row"]
        check(all(type(c[k]) is int for k in ("col","row","quarter")) and 0 <= pos[0] < nx
              and 0 <= pos[1] < ny and c["quarter"] in range(4) and pos not in used,
              "ambiguous cell location or rotation")
        ident(c["mould"])
        check(ident(c["id"]) not in ids, "duplicate cell identity")
        ids.add(c["id"])
        used.add(pos)
    return ids


def refs(spec):
    """Yield only the image descriptors. Layout metadata cannot introduce file paths."""
    yield from spec["recipe"]["maps"].values()
    for layer in spec["layers"]:
        yield layer["mask"]
        yield from layer.get("maps", {}).values()


def portable(spec):
    record = deepcopy(spec)
    for r in refs(record):
        r["path"] = r["sha256"] + ".png"
    return record


def wet_recipe(r, maps):
    return dict(schema="surface.tile.v1", mode="maps", name=r["name"], size_m=r["size_m"],
                params=r["params"], resolution=r["resolution"], height=r["height"], maps=maps,
                relief=dict(r["height"], method="DISPLACEMENT", units_per_metre=1.,
                            subdivision=5, full_precision=True))


def validate_spec(spec, *, packed=False):
    check(type(spec) is dict and {"recipe", "layers", "seed"} <= set(spec) <=
          {"recipe", "layers", "seed", "grid", "wet", "placements"}, "author specification fields")
    check(type(spec["seed"]) is int and 0 <= spec["seed"] < 2**63, "invalid seed")
    r = spec["recipe"]
    check(isinstance(r,dict) and type(r.get("maps")) is dict and type(r.get("resolution")) is list
          and type(r.get("params")) is dict, "provide explicit maps, [width,height] and params")
    check(not set(r) & {"mapping","tangent","end_projection","preview","studio","engines"},
          "author uses active UV only; render options belong to the receiving step")
    wet = "wet" in spec
    if wet:
        opt = spec["wet"]
        check(type(opt) is dict and set(opt) == {"film_m","radius_px","sigma_px"} and
              number(opt["film_m"],0,.001) and type(opt["radius_px"]) is int and
              1 <= opt["radius_px"] <= 12 and number(opt["sigma_px"],.5,4), "invalid finite wet film")
        check(set(r) == {"schema","maps","name","size_m","params","height","resolution"} and
              r["schema"] == "surface.tile.substrate.v1" and set(r["maps"]) == WET_INPUTS,
              "wet substrate needs dry color, metal, roughness and physical height")
        validate(wet_recipe(r, {key:{} for key in WET_OUTPUTS}))
    else:
        check(r.get("mode") == "maps" and "split_sigma_px" not in r.get("relief", {}),
              "supply a resolved maps recipe")
        validate(r)
    w, h = r["resolution"]
    check(not wet or w*h <= 4096*2048, "wet solve budget is 8 Mi texels")
    cells = grid_ids(spec["grid"], w, h) if "grid" in spec else None
    ids = set()
    layers = spec["layers"]
    check(type(layers) is list and 1 <= len(layers) <= 128, "need 1..128 editable parts")
    for part in layers:
        check(type(part) is dict and {"id","kind","label","mask"} <= set(part), "incomplete part")
        key = ident(part["id"])
        check(key not in ids and (cells is None or key in cells), "unknown or duplicate part identity")
        ids.add(key)
        label(part["label"])
        base = {"id","kind","label","mask"}
        if part["kind"] == "tint":
            check(not wet and set(part) == base | {"gain"} and vector(part["gain"],3,0,4),
                  "tint needs 3 linear gains within 0..4 on a resolved tile")
        else:
            check(part["kind"] in ("cover","switch") and set(part) == base | {"enabled","maps"}
                  and type(part["enabled"]) is bool and type(part["maps"]) is dict,
                  "invalid coverage operation")
            ks = set(part["maps"])
            check(bool(ks) and ks <= set(r["maps"]) - {"microheight"}, "invalid coverage channels")
            if wet:
                check(part["kind"] == "cover" and ks == WET_INPUTS, "wet cover needs all four dry signals")
            elif part["kind"] == "switch":
                check(len(layers) == 1 and not r.get("relief") and
                      {"height","normal","base_color","roughness","metallic"} <= ks and
                      ks >= set(r["maps"]) - {"mask","wear","microheight"},
                      "a baked switch needs one complete, aligned signal group")
            else:
                check(ks <= {"base_color","roughness","metallic","coat_weight","coat_roughness"},
                      "thin coverage cannot replace structural channels")
    if "placements" in spec:
        seen = set()
        check(type(spec["placements"]) is list and 1 <= len(spec["placements"]) <= 4096,
              "invalid placement table")
        for p in spec["placements"]:
            check(type(p) is dict and set(p) == {"id","uv","radius_m"} and
                  ident(p["id"]) not in seen and vector(p["uv"],2,0,1) and max(p["uv"]) < 1 and
                  number(p["radius_m"],1e-8,max(r["size_m"])), "invalid or duplicate placement")
            seen.add(p["id"])
    for ref in refs(spec):
        check(type(ref) is dict and set(ref) == {"path","sha256"} and type(ref["path"]) is str and
              type(ref["sha256"]) is str and re.fullmatch("[a-f0-9]{64}",ref["sha256"]),
              "expected PNG path and lowercase SHA-256")
        check(not packed or ref["path"] == ref["sha256"] + ".png", "invalid embedded reference")
    check(len(encode(spec)) <= 1_500_000 and len(list(refs(spec))) <= 512, "author record budget")
    return spec


def new_record(project, spec):
    return dict(schema=SCHEMA, project=ident(project), revision=0, parent=None, edit=None,
                spec=portable(validate_spec(spec)))


def change(record, edit):
    check(type(edit) is dict and "id" in edit, "select one part")
    result = deepcopy(record)
    layer = next((item for item in result["spec"]["layers"] if item["id"] == edit["id"]),None)
    check(layer is not None, "unknown part or no trusted editable mask")
    field = "gain" if layer["kind"] == "tint" else "enabled"
    check(set(edit) == {"id",field}, "edit exactly one gain or enabled state")
    check(layer[field] != edit[field], "unchanged setting")
    layer[field] = edit[field]
    validate_spec(result["spec"], packed=True)
    result.update(revision=record["revision"]+1, parent=digest(record), edit=edit)
    return result,layer


def check_record(record):
    check(isinstance(record,dict) and set(record)=={"schema","project","revision","parent","edit","spec"}
          and record["schema"]==SCHEMA, "unknown author version")
    ident(record["project"])
    n=record["revision"]
    check(type(n) is int and 0 <= n < 2**31 and
          ((n == 0 and record["parent"] is None and record["edit"] is None) or
           (n > 0 and type(record["parent"]) is str and re.fullmatch("[a-f0-9]{64}",record["parent"])
            and type(record["edit"]) is dict)), "invalid parent revision")
    validate_spec(record["spec"],packed=True)
    require(len(encode(record)) <= 2_000_000,"author record too large")
    return record
