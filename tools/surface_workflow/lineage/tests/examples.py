"""Reproducible data only. No Blender or shared work in progress required."""
from copy import deepcopy
from functools import partial
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from surface_workflow.lineage import (SCHEMA, apply_request, candidate_bytes, encode,
                                      require_ready, resolve_candidate, run, snapshot)


def item(kind, semantic, unit, value, *depends, name=""):
    return dict(kind=kind, semantic=semantic, unit=unit, value=value, depends=list(depends), name=name)


def definitions(revision=1):
    coat = dict(kind="material", id="coat", revision=revision, name="机箱喷漆",
                order=["steel", "paint", "bump", "guard", "grip.mask"], items={
        "steel": item("layer", "steel", "opaque", {"role": "sC"}),
        "paint": item("layer", "paint", "opaque", {"role": "pC"}, "steel", name="喷漆"),
        "bump": item("parameter", "paint_height", "mm", 0.4 if revision == 1 else 0.21, "paint"),
        "guard": item("anchor", "exclusion", "bool", False, name="保护区"),
        "grip.mask": item("mask_port", "mask.grip", "ratio", 1, "guard"),
    })
    mask = dict(kind="mask", id="mask.grip", revision=revision, name="提手抛光",
                order=["strength", "coverage_scale"], items={
        "strength": item("parameter", "strength", "ratio", 0.75),
        "coverage_scale": item("parameter", "coverage_scale", "ratio", 1 if revision == 1 else 0.5),
    }, inputs={
        "contact": dict(kind="face_set", semantic="contact", unit="bool"),
        "coverage": dict(kind="scalar_field", semantic="coverage", unit="ratio"),
        "guard": dict(kind="anchor", semantic="exclusion", unit="bool"),
    })
    return {"material": coat, "mask": mask}


def binding(mapping="b"*64, target="Case_B"):
    return dict(target=target, mapping_sha256=mapping, mask_site="grip.mask", inputs={
        k: dict(port, id=identifier) for (k, port), identifier in
        zip(definitions()["mask"]["inputs"].items(), (target+".inner", "grip.coverage", "guard"), strict=True)
    })


def pin(value):
    return dict(op="pin", site="mask", id="strength", value=value, origin="user")


def stroke(key, action, x, y, value):
    return dict(op="stroke", event=dict(id=key, op=action, points=[dict(x=x, y=y, value=value)],
                                       payload={"brush": "texel.v1", "tile": 1001}))


def repairs():
    layer = item("layer", "base_color_patch", "opaque", {
        "rect": [14, 23, 26, 36], "linear_rgb": [0.8, 0.18, 0.025]}, "paint")
    return [pin(0), stroke("thumb", "add", 12, 25, 240),
            stroke("margin", "erase", 52, 34, 255),
            dict(op="stroke", event=dict(id="back", op="undo", target="margin")),
            dict(op="stroke", event=dict(id="again", op="redo", target="margin")),
            stroke("next", "add", 13, 25, 180),
            dict(op="layer", layer=dict(id="local.touchup", after="paint", item=layer))]


def install(snaps, modes, instance="case-B", mapping="b"*64, raster=None):
    if raster is None:
        raster = dict(width=64, height=64, source_sha256="c"*64,
                      base_hex=("00"*21+"80"*22+"ff"*21)*64)
    command = dict(schema=SCHEMA, op="bind", instance_id=instance, binding=binding(mapping),
                   raster=raster, payload={"grip": {"opaque": ["id.weight", 0]}})
    for key, linked in zip(("material", "mask"), modes, strict=True):
        command[key] = dict(base=snaps[key], mode="linked" if linked else "independent")
    return command


def changes(current, new, keys):
    return {k: dict(from_sha256=current["record"][k]["base"]["sha256"], to=new[k]) for k in keys}


def generate(execute, out):
    out.mkdir(parents=True)
    def save(name, data):
        with (out/name).open("xb") as f:
            f.write(encode(data))

    versions = {}
    for rev in (1, 2):
        versions[rev] = {}
        for key, definition in definitions(rev).items():
            raw, identity = candidate_bytes(execute, definition)
            path = out/f"{key}-v{rev}.candidate.json"
            path.write_bytes(raw)
            save(f"{key}-v{rev}.receipt.json", identity)
            versions[rev][key] = resolve_candidate(execute, [path.read_bytes()], identity)
    for flags in ("00", "01", "10", "11"):
        modes = tuple(v == "1" for v in flags)
        cmd = install(versions[1], modes)
        save(flags+"-bind.json", cmd)
        first = require_ready(execute(cmd))
        cmd = apply_request(first, edits=repairs())
        save(flags+"-repair.json", cmd)
        repaired = require_ready(execute(cmd))
        upgrades = changes(repaired, versions[2], [k for k in versions[2] if
                           repaired["record"][k]["mode"] == "linked"])
        cmd = apply_request(repaired, upgrades=upgrades)
        save(flags+"-apply.json", cmd)
        result = require_ready(execute(cmd))
        save(flags+"-result.json", result)
        assert result["record"]["mask"]["local"]["items"]["strength"]["value"] == 0
        assert result["effective"]["material"]["order"][2] == "local.touchup"
        for i, key in enumerate(("material", "mask")):
            assert result["record"][key]["base"] == versions[1+int(modes[i])][key]
        if flags == "11":
            bad = deepcopy(definitions(2)["mask"])
            bad["items"]["strength"]["value"] = 0.8
            cmd["upgrades"]["mask"]["to"] = snapshot(execute, bad)
            save("conflict.json", cmd)
            failure = execute(cmd)
            assert failure["state"] == "blocked" and "record" not in failure
            save("conflict-result.json", failure)
    print("four independent input sets and one blocked upgrade verified")


if __name__ == "__main__":
    generate(partial(run, Path(sys.argv[1])), Path(sys.argv[2]))
