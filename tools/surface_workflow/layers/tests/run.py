"""Run the two independent fixtures, failure cases and stock Blender subprocesses."""
from pathlib import Path
import json
import os
import struct
import subprocess
import sys
import zlib
from copy import deepcopy

HERE = Path(__file__).resolve().parent
TOOLS = HERE.parents[2]
ROOT = TOOLS.parent
AUDIT = ROOT / "runtime/audit/material-b2-layers-20261217"
sys.path[:0] = [str(TOOLS), str(TOOLS / "surface_workflow/tests/receiver")]
from isolated import launch, write_json, sha
from surface_workflow.layers import with_final_weight

EXE = AUDIT / "target/release/surface-layers.exe"
ORIGINAL = ROOT / "runtime/audit/material-b-native-20261217/readme-run/sample"


def load(p):
    return json.loads(p.read_bytes())


def port(lid, channel, source):
    if not isinstance(source, dict):
        source = dict(kind="constant", value=source)
    return dict(port=lid + "." + channel, channel=channel, source=source)


def layer(lid, kind, strength=1, **ports):
    return dict(id=lid, kind=kind, enabled=True, strength=strength,
                inputs=[port(lid, k, v) for k, v in ports.items()])


def raw(key, layers, uv, registration):
    return dict(op="layers.prepare", recipe=dict(schema="surface.layers.v1", id=key, revision=1, uv=uv,
                registration=registration, images=[], unbound=[], layers=layers), paths={})


def ten(folder):
    # The only fixture-specific mapping lives here. It never enters library code.
    src = load(ORIGINAL / "intake.json")
    hashes = load(ORIGINAL / "hashes.json")
    sample = src["sampling"]
    request = raw("test.bench", [layer("steel", "base"), layer("paint", "over"),
                  layer("grip", "roughness", 0.75)], sample["uv"], sample["registration"])
    spec = request["recipe"]
    for k in ("normal", "height", "unbound"):
        spec[k] = src[k]
    for im in src["images"]:
        name = "A/" + im["file"]
        p = folder / im["file"]
        p.write_bytes((ORIGINAL / name).read_bytes())
        request["paths"][im["id"]] = str(p)
        bindings = []
        for c, dest in im["routes"].items():
            prefix, ch = dest.split(".")
            binding = dict(port=dest, component=c)
            bindings.append(binding)
            owner = {"steel": 0, "paint": 1, "chip": 1, "grip": 2}[prefix]
            spec["layers"][owner]["inputs"].append(port(prefix, ch, dict(kind="image", image=im["id"], component=c)))
        spec["images"].append(dict(id=im["id"], bits=im["bits"], role=im["role"], bindings=bindings,
            size_px=sample["size_px"], registration=sample["registration"], uv=sample["uv"], sha256=hashes[name]))
    return request


def png(path, w, h, bits, rgb, texel):
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    raw = b"".join(b"\x00" + b"".join(texel(x, y) for x in range(w)) for y in reversed(range(h)))
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, bits, 2 if rgb else 0, 0, 0, 0))
                     + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


def hybrid(folder):
    # Non-square images. Deliberately misleading filenames. The packed target
    # roughness uses B, the substrate uses R; mask is an external scalar.
    packed = folder / "polish-mask-misleading.png"
    png(packed, 60, 40, 8, True, lambda x, y: bytes((170 if y < 20 else 210, 40, 51)))
    def img(c):
        return dict(kind="image", image="sheet", component=c)
    check = dict(kind="checker", low=0.0, high=1.0, scale=4)
    req = raw("test.composite", [
        layer("ceramic", "base", base_color=[.025, .09, .16], metallic=0, roughness=img("R"), ao=.7),
        layer("glaze", "over", .75, base_color=[.9, .24, .024], roughness=img("B"), coverage=check),
        layer("haze", "over", .5, base_color=[.1, .65, .42], roughness=.84)],
        "CoatingUV", "tile-b.r2")
    req["recipe"]["images"].append(dict(id="sheet", sha256=sha(packed), size_px=[60, 40], bits=8,
        role="Non-Color", uv="CoatingUV", registration="tile-b.r2",
        bindings=[dict(port="ceramic.roughness", component="R"), dict(port="glaze.roughness", component="B")],
        landmarks=[dict(x=1, y=0, codes=[170,40,51]), dict(x=53, y=35, codes=[210,40,51])]))
    req["paths"]["sheet"] = str(packed)
    variants = {}
    for bits in (8,16):
        path = folder / f"roughness-misleading-{bits}.png"
        def mask(x,y):
            v = (0 if x < 16 else 128 if x < 31 else 255) if y < 15 else (255 if x < 16 else 0)
            return bytes([v]) if bits == 8 else struct.pack(">H", 32769 if v == 128 else v * 257)
        png(path, 47, 31, bits, False, mask)
        variants["hybrid" if bits == 8 else "sixteen"] = with_final_weight(req, image_id="reused",
            layer_id="polish", path=str(path), bits=bits, size_px=[47,31], sha256=sha(path),
            uv="CoatingUV", registration="tile-b.r2", target=0,
            landmarks=[dict(x=1,y=0,codes=[0]), dict(x=3,y=28,codes=[2**bits-1])])
    for key in ("reorder","noGlaze","noHaze","noPolish","zero"):
        variants[key] = deepcopy(variants["hybrid"])
        layers = variants[key]["recipe"]["layers"]
        if key == "reorder":
            layers[1], layers[2] = layers[2], layers[1]
        elif key == "zero":
            layers[1]["strength"] = 0
        else:
            layers[{"noGlaze":1,"noHaze":2,"noPolish":3}[key]]["enabled"] = False
    return variants


def invoke(request, ok=True):
    cp = subprocess.run([str(EXE)], input=json.dumps(request).encode(), capture_output=True, timeout=30)
    obj = json.loads(cp.stdout)
    assert (cp.returncode == 0) == ok == obj["ok"], (cp.returncode, obj)
    return obj["data"] if ok else obj["error"]


def negative(cases, out):
    failures = {}
    for key in ("missingHeight", "missingPort", "unknownUnit", "wrongGreen", "basis", "duplicate",
                "duplicateLayer", "swapGB", "wrongRole", "unboundDepth", "wrongFile", "missingTile", "extraPath",
                "registration", "wrongUV", "wrongBits", "unknownSource", "reverseRoles", "corrupt", "shift",
                "chromatic", "leak", "maskStrength", "badHemisphere", "interchangedMask", "ambiguousMask"):
        req = deepcopy(cases["hybrid" if key in ("shift","chromatic","leak","maskStrength") else "ten"])
        spec, paths = req["recipe"], req["paths"]
        ll = spec["layers"]
        images = {i["id"]:i for i in spec["images"]}
        if key == "missingHeight": del paths["pH"]
        if key == "missingPort": ll[1]["inputs"] = [p for p in ll[1]["inputs"] if p["channel"]!="height"]
        if key == "unknownUnit": spec["height"]["units"] = "unknown"
        if key == "wrongGreen": spec["normal"]["green"] = "unknown"
        if key == "basis": spec["normal"]["basis_uv"] = "wrong"
        if key == "duplicate": ll[1]["inputs"].append(ll[1]["inputs"][0])
        if key == "duplicateLayer": ll.append(ll[1])
        if key == "swapGB":
            for p in ll[0]["inputs"]:
                if p["channel"] in ("metallic","roughness"):
                    p["source"]["component"] = "G" if p["channel"]=="metallic" else "B"
        if key == "wrongRole": images["gM"]["role"]="sRGB"
        if key == "unboundDepth": spec["unbound"][0]["allow_material_height"]=True
        if key == "wrongFile": paths["sO"],paths["pO"]=paths["pO"],paths["sO"]
        if key == "missingTile": paths["pO"]=str(out / "absent.png")
        if key == "extraPath": paths["undeclared"] = paths["pO"]
        if key == "registration": images["sO"]["registration"]="other"
        if key == "wrongUV": images["pH"]["uv"]="other"
        if key == "wrongBits": images["pH"]["bits"]=8
        if key == "unknownSource": ll[0]["inputs"][0]["source"]["kind"]="auto"
        if key == "reverseRoles": paths["gR"],paths["gM"]=paths["gM"],paths["gR"]
        if key=="badHemisphere":
            path=out/"invalidNormal.png"
            png(path,64,64,8,True,lambda x,y:bytes([127,127,126]))
            paths["pN"],images["pN"]["sha256"]=str(path),sha(path)
        if key=="interchangedMask":
            ll[2]["inputs"][0]["source"],ll[2]["inputs"][1]["source"]=ll[2]["inputs"][1]["source"],ll[2]["inputs"][0]["source"]
        if key=="ambiguousMask":
            ll[1]["inputs"].append(port("paint","coverage",.5))
        if key == "corrupt":
            p=out/"truncated.png"
            p.write_bytes(Path(paths["sN"]).read_bytes()[:-20])
            paths["sN"], images["sN"]["sha256"]=str(p),sha(p)
        if key in ("shift","chromatic"):
            path=out/(key+".png")
            if key=="shift":
                png(path,47,31,8,False,lambda x,y:bytes([255 if y<15 else 0]))
            else:
                png(path,47,31,8,True,lambda x,y:bytes([3,4,5]))
                images["reused"]["landmarks"]=[]
            paths["reused"],images["reused"]["sha256"]=str(path),sha(path)
        if key=="leak": ll[-1]["inputs"].append(port("polish","metallic",1))
        if key=="maskStrength": ll[-1]["strength"]=.5
        failures[key]=invoke(req,False)
    assert "landmark" in failures["shift"] and "grayscale" in failures["chromatic"]
    write_json(out/"rejected.json",failures)


def build_and_discover(out):
    """No global toolchain changes, network, or cargo target next to the sources."""
    rust = ROOT / "runtime/tools/rust"
    home = rust / "cargo"
    cargo = home / "bin/cargo.exe"
    target = AUDIT / "target"
    scratch = out / "tmp"
    scratch.mkdir()
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", TMP=str(scratch), TEMP=str(scratch),
               CARGO_HOME=str(home), RUSTUP_HOME=str(rust/"rustup"), CARGO_TARGET_DIR=str(target),
               PATH=str(home/"bin") + os.pathsep + os.environ["PATH"])
    for action in ("test", "build"):
        with (out / f"cargo-{action}.log").open("xb") as log:
            subprocess.run([str(cargo),action,"--offline","--frozen","--release"], cwd=HERE.parent/"native",
                           env=env,stdout=log,stderr=subprocess.STDOUT,check=True,timeout=300)
    data = subprocess.check_output(["pwsh","-NoLogo","-NonInteractive","-File",str(ROOT/"blenderctl.ps1"),
            "--jobs-dir",str(out/"jobs"),"discover","--product","surface","--actions"], env=env,cwd=ROOT,timeout=90)
    doc = json.loads(data)
    write_json(out/"discover.json",doc)
    assert doc["ok"] and doc["data"]["selected_blender"]["version"]=="5.3.0"
    return Path(doc["data"]["selected_blender"]["file"])


def main():
    if not sys.flags.dont_write_bytecode or not __debug__:
        raise RuntimeError("run with python -B, without -O")
    run = sys.argv[1]
    if not run.isalnum():
        raise ValueError("new alphanumeric run id required")
    out = AUDIT / run
    out.mkdir(parents=True)
    blender = build_and_discover(out)
    folder = out / "frozen"
    folder.mkdir()
    cases = {"ten":ten(folder), **hybrid(folder), "minimal":load(HERE.parent/"minimal.json")}
    for key, strength, coverage in (("zeroS",0,1), ("halfS",.5,1), ("fullS",1,1), ("quarterW",.5,.5)):
        request = deepcopy(cases["minimal"])
        request["recipe"]["layers"].append(layer("effect", "roughness", strength, roughness=.15, coverage=coverage))
        cases[key] = request
    for key, req in cases.items():
        write_json(out/(key+".input.json"),req)
        write_json(out/(key+".compiled.json"),invoke(req))
    # Valid at the generic PNG decoder. The one-sampler-per-ID adapter must
    # reject using the same texture for linear roughness and discrete W.
    shared = deepcopy(cases["hybrid"])
    target = next(p for p in shared["recipe"]["layers"][-1]["inputs"] if p["channel"] == "roughness")
    target["source"] = dict(kind="image", image="reused", component="R")
    row = next(i for i in shared["recipe"]["images"] if i["id"] == "reused")
    row["bindings"].append(dict(port=target["port"], component="R"))
    write_json(out/"mixed-filter.input.json", shared)
    write_json(out/"mixed-filter.compiled.json", invoke(shared))
    gate = with_final_weight(cases["minimal"], image_id="W", layer_id="grip",
        path=cases["hybrid"]["paths"]["reused"], bits=8, size_px=[47,31],
        sha256=row["sha256"], uv="CoatingUV", registration="tile-b.r2", target=.15)
    write_json(out/"face-gate.compiled.json", invoke(gate))
    negative(cases,out)
    launch(blender, out, HERE/"gate.py", "gate_build")
    for task in ("build","receive","cold","verify","measure"):
        launch(blender, out, HERE/"stock.py", task)
        if task=="build":
            folder.rename(out/"inputsOffline")
        elif task=="receive":
            (out/"source.blend").rename(out/"sourceOffline.blend")
        print(task, flush=True)
    launch(blender, out, HERE/"gate.py", "gate_read")
    from compare import compare
    compare(out)
    # Make the original absolute bindings immediately reusable for integration.
    # No filesystem mutation takes place until the offline stages have completed.
    (out/"inputsOffline").rename(folder)
    print(out)


if __name__=="__main__":
    main()
