"""Closed request shapes and one atomic, replayable edit per candidate."""
from copy import deepcopy
from pathlib import Path

from ..jobs import digest, encode, require
from ..transfer.frozen import check_hash, local

SCHEMA = "surface.procedural.v1"
REF = "source expected_sha256 object slot expected_material"


def fields(obj, keys):
    require(isinstance(obj, dict) and set(obj) == set(keys.split()), "expected fields: "+keys,
            "INVALID_REQUEST")


def name(s):
    require(isinstance(s, str) and s.strip() == s and 0 < len(s.encode()) <= 63
            and not any(ord(c)<32 for c in s), "expected exact local name", "INVALID_REQUEST")


def pin(files, ref):
    name(ref["object"])
    if ref["expected_material"] is not None:
        name(ref["expected_material"])
    require(type(ref["slot"]) is int and 0 <= ref["slot"] < 32767, "invalid slot")
    files.pin(local(ref["source"], ".blend"), check_hash(ref["expected_sha256"]))


def validate(p, files):
    require(isinstance(p,dict) and p.get("schema") == SCHEMA and
            p.get("op") in ("plan","run","inspect","verify"), "invalid procedural request", "INVALID_REQUEST")
    require(len(encode(p)) < 1_500_000, "request too large", "RESOURCE_LIMIT")
    extra = {"plan":" edit","run":" edit plan_sha256","inspect":"","verify":" expected_record"}
    fields(p, "schema op "+REF+extra[p["op"]])
    pin(files,p)
    if p["op"] in ("inspect","verify"):
        name(p["expected_material"])
        if p["op"] == "verify":
            check_hash(p["expected_record"])
        return
    if p["op"] == "run":
        check_hash(p["plan_sha256"])
    e = p["edit"]
    op = e["op"]
    keys = {"create":"recipe paths","reuse":"donor","refresh":"expected_record",
            "edit":"expected_record change","adopt":"expected_record layer value"}
    require(op in keys, "unsupported procedural operation")
    if op == "reuse" and "fit" in e:
        keys[op] += " fit"
        f = e["fit"]
        fields(f, "uv agent_confirmed basis")
        name(f["uv"])
        require(f["agent_confirmed"] is True and isinstance(f["basis"],str)
                and 0 < len(f["basis"].strip()) <= 2048, "confirm target UV, orientation and placement")
    fields(e,"op name "+keys[op])
    name(e["name"])
    if op in ("create","reuse"):
        require(p["expected_material"] is None, "creation requires an empty DATA slot")
        if op == "reuse":
            donor = e["donor"]
            fields(donor, REF+" expected_record")
            name(donor["expected_material"])
            check_hash(donor["expected_record"])
            pin(files,donor)
            require(not Path(donor["source"]).samefile(p["source"]), "separate recipient required")
        else:
            images = e["recipe"]["images"]
            paths = e["paths"]
            require(isinstance(images,list) and len(images) <= 64 and isinstance(paths,dict)
                    and {x["id"] for x in images} == set(paths), "incomplete image declarations")
            for row in images:
                files.pin(local(paths[row["id"]], ".png"),check_hash(row["sha256"]))
    else:
        name(p["expected_material"])
        check_hash(e["expected_record"])
        if op == "edit":
            c = e["change"]
            options = {"strength":"layer value","enabled":"layer value","field":"field parameter value",
                       "amount":"layer id value","append":"layer correction",
                       "replace_image":"image expected_sha256 path sha256"}
            require(c["op"] in options, "unknown edit")
            fields(c,"op "+options[c["op"]])
            if c["op"] == "replace_image":
                files.pin(local(c["path"],".png"),check_hash(c["sha256"]))


def select(rows, key, value):
    matches = [r for r in rows if r[key] == value]
    require(len(matches) == 1, "missing or ambiguous identity: " + str(value))
    return matches[0]


def edit_recipe(recipe, paths, e, changes):
    spec = deepcopy(recipe)
    event = dict(op=e["op"])
    if e["op"] == "reuse":
        if recipe["uv"] is None:
            require("fit" not in e, "no texture fit on a UV-free template")
        else:
            require("fit" in e, "explicit target UV fit required for reuse")
            event["fit"] = e["fit"]
            spec["uv"] = e["fit"]["uv"]
            if spec.get("normal"):
                spec["normal"]["basis_uv"] = spec["uv"]
            for row in spec["images"]:
                row["uv"] = spec["uv"]
        return spec,event
    if e["op"] == "adopt":
        require(type(e["value"]) in (float,int) and changes == {e["layer"]:e["value"]},
                "adopt requires one exact observed native strength")
        c = dict(op="strength", layer=e["layer"], value=e["value"])
    elif e["op"] == "edit":
        c = e["change"]
    else:
        return spec,event
    op = c["op"]
    event["change"] = {k:v for k,v in c.items() if k != "path"}
    if op in ("strength","enabled"):
        obj = select(spec["layers"],"id",c["layer"])
        require(obj["kind"] in ("over","roughness"), "not a public layer")
        key = op
    elif op == "field":
        obj = select(spec["fields"],"id",c["field"])
        key = c["parameter"]
        require(key in ("period_mm","seed","contrast","detail","roughness"), "unknown field edit")
    elif op in ("amount","append"):
        corrections = select(spec["masks"],"layer",c["layer"])["corrections"]
        if op == "append":
            corrections.append(c["correction"])
        else:
            obj, key = select(corrections,"id",c["id"]), "amount"
    elif op == "replace_image":
        row = select(spec["images"],"id",c["image"])
        require(c["expected_sha256"] == row["sha256"], "stale image version")
        row["sha256"], paths[c["image"]] = c["sha256"], c["path"]
    else:
        raise ValueError("unsupported edit")
    if op not in ("append","replace_image"):
        event["before"], obj[key] = obj[key], c["value"]
    require(spec != recipe, "no change")
    spec["revision"] += 1
    return spec,event


def intent(p, implementation):
    return digest(dict(request={k:v for k,v in p.items() if k not in ("op","plan_sha256")},
                       implementation=implementation))
