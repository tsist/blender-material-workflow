"""Same-file process benchmark for synthetic receiver inputs. No Blender or plugin code."""
import hashlib
import io
import json
import os
from pathlib import Path
import re
import sys
from time import perf_counter_ns as clock

SCRIPT = Path(__file__).resolve()
NATIVE = SCRIPT.parents[2] / "native"
ROUTES = {
    "chip": {"R": "chip.exposure"}, "gM": {"R": "grip.coverage"}, "gR": {"R": "grip.roughness"},
    **{prefix+suffix: {k: layer+"."+channel for k, channel in targets.items()}
       for prefix, layer in (("p", "paint"), ("s", "steel"))
       for suffix, targets in (("C", {"RGB":"base_color"}), ("N", {"RGB":"normal"}),
                               ("O", {"R":"ao", "G":"roughness", "B":"metallic"}))},
    "pH": {"R": "paint.height"},
}


def check(expr, msg):
    if not expr:
        raise ValueError(msg)


def canonical(value):
    return json.dumps(value, separators=(",", ":"), sort_keys=True, ensure_ascii=False,
                      allow_nan=False).encode("utf-8")


def sha(data):
    return hashlib.sha256(data).hexdigest()


def read_image(path):
    info = path.lstat()
    check(path.is_file() and not path.is_symlink() and info.st_size <= 64*1024*1024, "PNG input")
    with path.open("rb") as f:
        data = f.read(info.st_size+1)
    check(len(data) == info.st_size, "changed length")
    return data


def leaf(s):
    check(s and not s.endswith((" ", ".")) and not any(c in s for c in "\\/:\0"), "file name")
    return s


def prepare(request, spec):
    # Matched valid Build path only, no implementation of other edits or error protocol.
    check(set(request) == {"schema","object","generation","branch","slot","edit","source",
                           "expected_sha256","expected_material"}, "request keys")
    edit = request["edit"]
    check(set(edit) == {"op","intake","name","strength"} and edit["op"] == "build" and
          0 <= edit["strength"] <= 1 and request["expected_material"] is None, "build")
    check(request["schema"] == "surface.request.v1" and
          re.fullmatch(r"[a-z0-9_-]{1,64}", request["branch"]) and
          re.fullmatch(r"[a-f0-9]{64}", request["expected_sha256"]) and
          0 <= request["generation"] < 2**63 and 0 <= request["slot"] <= 32766, "identity")
    for value, ext in ((edit["intake"], ".json"), (request["source"], ".blend")):
        p = Path(value)
        check(p.is_absolute() and p.suffix.lower() == ext and ":" not in value[2:] and
              not value.startswith(("/", "\\")), "file path")
    sample = spec["sampling"]
    for value in (edit["name"], request["object"], sample["uv"]):
        check(value.strip() and len(value.encode()) <= 63 and "\0" not in value, "identifier")
    check(spec["schema"] == "surface.intake.draft1" and sample["tile"] == 1001 and
          sample["filter"] == "linear" and sample["extension"] == "extend" and
          len(sample["size_px"]) == 2 and all(0 < n <= 4096 for n in sample["size_px"]) and
          len(spec["images"]) == 10 and spec["normal"]["green"] == "+Y" and
          spec["normal"]["basis_uv"] == sample["uv"] and spec["normal"]["space"] == "tangent" and
          spec["height"] == {"zero":0.5,"metres_per_unit":0.0004,"mode":"bump_once"} and
          spec["policy"] == {"required_routes":14,"ao":"separate","duplicate_destination":"block",
                              "grip_initial_strength":0}, "policy")
    parent = Path(edit["intake"]).parent
    root = parent / leaf(spec["root"])
    check(root.is_dir() and root.resolve().parent == parent.resolve(), "asset root")
    paths, files, names = {}, {}, set()
    for entry in spec["unbound"]:
        check(entry["allow_material_height"] is False and "routes" not in entry, "depth")
        names.add(leaf(entry["file"]).lower())
    for image in spec["images"]:
        key = image["id"]
        name = leaf(image["file"])
        check(len(image) == 5 and key not in paths and name.lower() not in names and
              name.lower().endswith(".png") and image["routes"] == ROUTES[key] and
              image["role"] == ("sRGB" if key in ("pC", "sC") else "Non-Color") and
              image["bits"] == (16 if key == "pH" else 8), "route")
        names.add(name.lower())
        path = root/name
        files[key] = sha(read_image(path))
        paths[key] = str(path)
    binding = {"files":files, "paths":paths, "spec":spec}
    return {"binding":binding, "id":sha(canonical([request,binding,"surface.plan.v1"]))}


def decode(data, key, size):
    from PIL import Image
    with Image.open(io.BytesIO(data), formats=["PNG"]) as im:
        check(list(im.size) == size and not im.info.get("interlace") and
              "transparency" not in im.info and not im.is_animated, "PNG metadata")
        check(im.mode == {"gM":"L","pH":"I;16"}.get(key,"RGBA"), "fixture PNG type")
        im.load()
        raw = im.tobytes("raw", "I;16B") if key == "pH" else im.tobytes()
        hist = None
        if key in ("chip","gM"):
            counts = (im if im.mode == "L" else im.getchannel(0)).histogram()
            hist = [counts[0],sum(counts[1:-1]),counts[-1]]
        return {"decoded_sha256":sha(raw), "channels":len(im.getbands()),
                "mask_zero_partial_full":hist}


def dispatch(value):
    if value["op"] == "describe":
        return {"abi":1, "version":"0.1.0", "preset":"mask.grip.coverage.v1","routes":ROUTES}
    if value["op"] == "prepare":
        return prepare(value["request"], value["intake"])
    check(value["op"] == "freeze", "operation")
    binding = value["binding"]
    stats = {}
    for key, path in binding["paths"].items():
        data = read_image(Path(path))
        check(sha(data) == binding["files"][key], "file SHA")
        stats[key] = decode(data, key, binding["spec"]["sampling"]["size_px"])
    return stats


def worker():
    # Importing Pillow before timing separates interpreter startup from in-main time.
    if "--png" in sys.argv:
        from PIL import Image, PngImagePlugin
    t = clock()
    request = sys.stdin.buffer.read(8*1024*1024+1)
    check(len(request) <= 8*1024*1024, "protocol")
    result = {"ok":True, "data":dispatch(json.loads(request))}
    result["elapsed_us"] = (clock()-t)//1000
    sys.stdout.buffer.write(canonical(result) + b"\n")


def measure(op, impl, call, exe):
    import subprocess
    if impl == "python_direct":
        start = clock()
        data = dispatch(call)
        return data, {"wall_us":(clock()-start)/1000}
    cmd = [str(exe)] if impl == "rust" else [sys.executable, "-B", str(SCRIPT), "--worker"]
    if impl == "python_process" and op == "freeze":
        cmd.append("--png")
    start = clock()
    child = subprocess.run(cmd, input=canonical(call), capture_output=True, timeout=120,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if child.returncode:
        raise RuntimeError(child.stderr.decode("utf-8", "replace")[-1600:])
    result = json.loads(child.stdout)
    wall = (clock()-start)/1000
    check(result.get("ok") and "data" in result, result.get("error"))
    return result["data"], {"elapsed_us":result["elapsed_us"], "wall_us":wall}


def run_case(exe, root, size, count, warmups):
    import statistics
    source, manifest = root/"fixture.blend", root/"intake.json"
    spec = json.loads(manifest.read_bytes())
    check(spec["sampling"]["size_px"] == [size,size], "wrong resolution")
    request = {"schema":"surface.request.v1","branch":"bench","generation":0,
               "source":str(source),"expected_sha256":sha(source.read_bytes()),"object":"Case_A",
               "slot":0,"expected_material":None,
               "edit":{"op":"build","intake":str(manifest),"name":"BenchFinish","strength":0.5}}
    calls = {"prepare":{"op":"prepare","request":request,"intake":spec}}
    prepared = dispatch(calls["prepare"])
    calls["freeze"] = {"op":"freeze","binding":prepared["binding"]}
    if size == 64:
        calls = {"describe":{"op":"describe"}, **calls}
    reference = {op:dispatch(call) for op,call in calls.items()}
    impls = ("rust", "python_process", "python_direct")
    case = {"manifest_sha256":sha(manifest.read_bytes()), "build":request,
            "matched":reference,"measurements":{}}
    for op, call in calls.items():
        measurements = {impl:[] for impl in impls}
        for i in range(-warmups, count):
            idx = i % len(impls)
            for impl in impls[idx:]+impls[:idx]:
                data, metrics = measure(op, impl, call, exe)
                if data != reference[op]:
                    diff = [k for k in set(data)|set(reference[op]) if data.get(k)!=reference[op].get(k)]
                    raise RuntimeError(f"{size} {op} {impl} mismatch: {diff}")
                if i >= 0:
                    measurements[impl].append(metrics)
        summary = {impl:{key:round(statistics.median(m[key] for m in runs), 2)
                         for key in runs[0]} for impl, runs in measurements.items()}
        case["measurements"][op] = {"median":summary, "runs":measurements,
                                     "request_sha256":sha(canonical(call))}
        print(size, op, summary, flush=True)
    check(sha(source.read_bytes()) == request["expected_sha256"] and
          sha(manifest.read_bytes()) == case["manifest_sha256"] and dispatch(calls["prepare"]) == prepared,
          "input changed during run")
    return case


def main():
    import argparse
    import platform
    import ssl
    import tomllib
    import zlib
    from PIL import Image, PngImagePlugin, __version__ as pillow_version
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--small", type=Path, required=True)
    parser.add_argument("--large", type=Path, required=True)
    parser.add_argument("--exe", type=Path, default=NATIVE/"target/release/surface-core.exe")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--runs", type=int, default=9)
    parser.add_argument("--warmups", type=int, default=2)
    args = parser.parse_args()
    check(args.runs >= 3 and args.warmups >= 1, "At least 3 samples after warming up")
    check(args.out.is_absolute(), "absolute output directory required")
    args.out.mkdir(parents=True, exist_ok=False)
    exe = args.exe.resolve(strict=True)
    sources = [SCRIPT,exe,NATIVE/"Cargo.toml",NATIVE/"Cargo.lock",*sorted((NATIVE/"src").glob("*.rs"))]
    def digests():
        return {str(p):sha(p.read_bytes()) for p in sources}
    deps = tomllib.loads((NATIVE/"Cargo.lock").read_text("utf8"))["package"]
    result = {"runs":args.runs, "warmups":args.warmups, "protocol":"canonical compact UTF-8 JSON",
              "environment":{"python":sys.version, "pillow":pillow_version,
                             "ssl":ssl.OPENSSL_VERSION, "zlib":zlib.ZLIB_RUNTIME_VERSION,
                             "host":platform.platform(), "machine":platform.machine(),
                             "cpu":platform.processor(), "logical_threads":os.cpu_count(),
                             "dependencies":{p["name"]:p["version"] for p in deps
                                             if p["name"] in ("surface-core","png","sha2","serde_json")}},
              "sha256":digests(), "cases":{}}
    for n,path in ((64,args.small),(2048,args.large)):
        result["cases"][str(n)] = run_case(exe,path.resolve(strict=True),n,args.runs,args.warmups)
    check(result["sha256"] == digests(), "implementation changed during run")
    with (args.out/"bench.json").open("x", encoding="utf-8") as f:
        json.dump(result,f,ensure_ascii=False,indent=2,allow_nan=False)
        f.write("\n")


if __name__ == "__main__":
    worker() if "--worker" in sys.argv else main()
