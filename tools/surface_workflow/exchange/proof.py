"""Repeatable B2 fixture run, including rejection paths. Never touches accepted B2 files."""
import argparse
from pathlib import Path
import shutil
from cli import execute, PROJECT, BLENDER, worker
from common import check, native, read, save, sha, verified

BASE = PROJECT / "runtime/audit/material-b2-integration-20261217"
SAMPLES = {"ten": ("release02/ten.json", "Case_A"), "five": ("hybrid/repair.json", "Case_B")}


def success(result):
    check(result["ok"], result["error"])
    return result["data"]


def run_case(root, core, key, resolution):
    source, obj = SAMPLES[key]
    b2 = read(BASE / source)["data"]["receipt"]
    root.mkdir()
    options = dict(blender=BLENDER, jobs_dir=root/"jobs", timeout=180)
    args = dict(file=b2["candidate"], expected_sha256=b2["candidate_sha256"], uv="FinishUV",
                object=obj, render=True, diagnostics=True, resolution=resolution)
    export = execute("export", args, core=core, **options)
    save(root/"export.json", export)
    result = success(export)
    path, digest = Path(result["manifest"]), result["manifest_sha256"]
    verified(path, digest, core)
    request = dict(manifest=str(path), expected_sha256=digest, render=True, diagnostics=True)
    rebuild = execute("rebuild", request, **options)
    save(root/"rebuild.json", rebuild)
    built = success(rebuild)
    check(sha(built["blend"]) == built["blend_sha256"], "RECEIVER_DIGEST")
    print(key, "dual-engine reconstruction complete", flush=True)
    negatives(root, core, options, args, export, rebuild)


def negatives(root, core, options, args, export, rebuild):
    failed = {}
    def reject(label, result, tag):
        check(not result["ok"] and tag in result["error"]["message"], [label, result])
        folder = Path(result["artifacts"]["folder"])
        check(not list(folder.glob("received-*")) and not list(folder.glob("v1-*")),
              "INVALID_VERSION_ESCAPED")
        failed[label] = dict(message=result["error"]["message"], folder=str(folder))
    digest = export["data"]["manifest_sha256"]
    path = Path(export["data"]["manifest"])
    data = read(path,digest)
    origin = path.parent
    built = rebuild["data"]
    author = Path(export["artifacts"]["folder"]) / "author"
    job = dict(blend=built["blend"], blend_sha256=built["blend_sha256"], digest=digest,
               core=str(core))
    neg = root / "invalid"
    neg.mkdir()
    def variant(name, omitted, label, tag, mutate=None):
        dst = neg / name
        dst.mkdir()
        d = read(path,digest)
        for file in origin.iterdir():
            if file.name not in [omitted, "manifest.json"]:
                shutil.copyfile(file, dst/file.name)
        if mutate:
            mutate(dst, d)
        test = dst / "manifest.json"
        save(test,d)
        request = dict(manifest=str(test),expected_sha256=sha(test))
        reject(label,execute("rebuild",request,**options),tag)
        return dst
    variant("missing","roughness.png","missing","MISSING_OR_UNSAFE roughness.png")
    def corrupt(dst, d):
        raw = bytearray((origin/"base_color.png").read_bytes())
        raw[len(raw)//2] ^= 2
        (dst/"base_color.png").write_bytes(raw)
    variant("bad","base_color.png","same_size_damage","MAP_SHA base_color",corrupt)
    variant("space",None,"space","CHANNEL_CONTRACT roughness",
            lambda _,d: d["maps"]["roughness"].update(space="sRGB"))
    variant("unsafe",None,"unsafe","CHANNEL_CONTRACT ao",
            lambda _,d: d["maps"]["ao"].update(path="../ao.png"))
    reject("stale",execute("rebuild",dict(manifest=str(path),expected_sha256="0"*64),**options),
           "SHA_MISMATCH")
    reject("missing_digest",execute("rebuild",dict(manifest=str(path),expected_sha256=None),**options),
           "EXPECTED_SHA256_REQUIRED")
    variant("missing_role",None,"missing_role","BAD_ROLES",
            lambda _,d: d["maps"].pop("ao"))
    if data["source"]["face_gate"]:
        strict = dict(manifest=str(path), expected_sha256=digest, require_face_boundaries=True)
        reject("strict_rebuild",execute("rebuild",strict,**options),
               "FACE_BOUNDARIES_REQUIRE_NATIVE_GRAPH")
        reject("strict_export",execute("export",dict(args,require_face_boundaries=True),core=core,
                                       **options),"FACE_BOUNDARIES_REQUIRE_NATIVE_GRAPH")
    if "normal" in data["maps"]:
        def flip(dst, d):
            native(core, "flip", "normal", data["resolution"], origin/"normal.png",dst/"normal.png")
        dst = variant("flip","normal.png","flip_bytes","MAP_SHA normal",flip)
        job["flipped"] = str(dst/"normal.png")
        def rehash(dst,d):
            file = dst/"normal.png"
            shutil.copyfile(job["flipped"],file)
            d["maps"]["normal"].update(sha256=sha(file),bytes=file.stat().st_size)
        variant("rebased","normal.png","flip_rehashed","NORMAL_GREEN_FLIPPED",rehash)
        variant("basis",None,"wrong_basis","NORMAL_BASIS",
                lambda _,d: d["normal"].update(uv="WrongUV"))
    else:
        job["wrong"] = str(author/"raw/WrongUV.json")
        reject("wrong_request",execute("export",dict(args,uv="WrongUV"),core=core,**options),
               "AUTHOR_UV_MISMATCH")
    save(root/"rejections.json",failed)
    worker(BLENDER, root/"faults", "faults.py", job, 180)
    verified(path,digest,core)
    check(sha(args["file"]) == args["expected_sha256"] and sha(built["blend"]) == built["blend_sha256"],
          "ORIGINAL_CHANGED")
    print(root.name,"negative controls complete",flush=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out",type=Path,required=True)
    parser.add_argument("--core",type=Path,required=True)
    parser.add_argument("--resolution",type=int,choices=(512,1024,2048),default=512)
    args = parser.parse_args()
    root = args.out.resolve()
    root.mkdir(parents=True)
    for key in SAMPLES:
        run_case(root/key,args.core.resolve(),key,args.resolution)
    from compare import evaluate
    evaluate(root)


if __name__ == "__main__":
    main()
