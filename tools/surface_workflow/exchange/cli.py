"""Standalone adapter. Public dispatcher can import execute without starting any process."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
import uuid

if __package__:
    from .common import (SCHEMA, HOST, NORMAL, PROFILE, check, read, save, sha,
                         native, spec, verified)
else:
    from common import (SCHEMA, HOST, NORMAL, PROFILE, check, read, save, sha,
                        native, spec, verified)

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parents[2]
BLENDER = PROJECT / "runtime/blender/releases/5.3.0/blender-5.3.0-windows-x64/blender.exe"


def environment(root):
    env = {k: v for k,v in os.environ.items() if not k.startswith(
        ("BLENDER_", "PYTHONPATH", "PYTHONHOME", "OCIO"))}
    for key, folder in [("TMP", "tmp"), ("TEMP", "tmp"), ("LOCALAPPDATA", "local"),
                        ("APPDATA", "roaming"), ("BLENDER_USER_RESOURCES", "user"),
                        ("BLENDER_USER_CONFIG", "config"), ("BLENDER_USER_DATAFILES", "data"),
                        ("BLENDER_USER_SCRIPTS", "scripts"), ("BLENDER_USER_CACHE", "cache"),
                        ("BLENDER_USER_EXTENSIONS", "extensions")]:
        target = root / folder
        target.mkdir(parents=True, exist_ok=True)
        env[key] = str(target)
    env.update(PYTHONDONTWRITEBYTECODE="1", OMP_NUM_THREADS="2", OPENBLAS_NUM_THREADS="1",
               CUDA_CACHE_DISABLE="1", __GL_SHADER_DISK_CACHE="0")
    return env


def worker(blender, target, script, job, timeout):
    target.mkdir()
    save(target / "job.json", job)
    argv = [str(blender), "--background", "--factory-startup", "--disable-autoexec",
            "--offline-mode", "-t", "2", "--python-exit-code", "1", "--python",
            str(HERE / script), "--", str(target / "job.json")]
    with (target / "host.log").open("xb") as log:
        result = subprocess.run(argv, cwd=target, env=environment(target), timeout=timeout,
                                stdout=log, stderr=subprocess.STDOUT)
    if result.returncode:
        lines = (target / "host.log").read_text(encoding="utf8",errors="replace").splitlines()
        error = next((s for s in reversed(lines)
                      if "Error:" in s and not s.startswith("Error: script failed")), "worker failed")
        raise ValueError(f"{target.name} {error} ({target / 'host.log'})")
    return read(target / "result.json")


def inspect(blender, run, p, timeout):
    # Use the existing surface.inspect dispatcher in its own clean environment.
    root = run / "inspect"
    root.mkdir()
    params = dict(file=p["file"], object=p["object"], slot=0,
                  expected_sha256=p["expected_sha256"])
    save(root/"job.json", params)
    proc = subprocess.run([sys.executable, "-B", str(HERE / "cli.py"), "_inspect",
                           str(blender), str(timeout)], cwd=root, env=environment(root),
                          capture_output=True, timeout=timeout+10)
    check(proc.returncode == 0, proc.stderr.decode("utf8", "replace")[-600:])
    report = read(root / "result.json")
    check(report["ok"], str(report["error"]))
    target = report["data"]["target"]
    info = target["surface"]
    check(target["geometry"]["assigned"] == target["geometry"]["polygons"]
          and target["link"] == "DATA", "SINGLE_STATIC_DATA_SLOT_METRES_REQUIRED")
    check(info and target["geometry"]["users"] == target["material_users"] == 1
          and not info["issues"] and not info["changes"] and info["geometry_checked"]
          and all(i["packed"] for i in info["images"].values()), "V2_INSPECTION_FAILED")
    check(info["observed"]["uv"] == p["uv"] == info["sampling"]["uv"], "AUTHOR_UV_MISMATCH")
    return info


def boundary_policy(params, has_gate):
    strict = params.get("require_face_boundaries", False)
    check(type(strict) is bool, "EXPECTED_BOOLEAN")
    if has_gate is False:
        return []
    check(not strict, "FACE_BOUNDARIES_REQUIRE_NATIVE_GRAPH")
    return ["FACE_GATE_FLATTENED_LINEAR_FILTER" if has_gate else "LEGACY_FACE_GATE_UNKNOWN"]


def export(run, p, blender, core, timeout):
    check(p.get("slot",0) == 0, "SLOT_ZERO_ONLY")
    n = p.get("resolution",512)
    check(type(n) is int and 64 <= n <= 2048, "BAD_RESOLUTION")
    src = Path(p["file"])
    check(src.is_absolute() and sha(src) == p["expected_sha256"], "SOURCE_CHANGED")
    info = inspect(blender, run, p, timeout)
    has_gate = bool(info["face_gate"])
    warnings = boundary_policy(p, has_gate)
    task = dict(file=str(src), object=p["object"], uv=p["uv"], resolution=n,
                expected_sha256=p["expected_sha256"], core=str(core),
                render=p.get("render",False), weights=p.get("diagnostics",False))
    author = run / "author"
    result = worker(blender, author, "author.py", task, timeout)
    version = run / ".staging"
    version.mkdir()
    geo = version / "geometry.json"
    shutil.copyfile(author/"geometry.json", geo)
    maps = {}
    for key in result["channels"]:
        raw = author / "raw" / (key + ".f32")
        check(sha(raw) == result["passes"][key]["sha256"], "PASS_CHANGED " + key)
        desc = spec(key)
        stats = native(core, "pack", key, n, raw, version / desc["path"])
        maps[key] = dict(desc, **stats)
    normal = dict(NORMAL, uv=p["uv"]) if "normal" in maps else None
    source = dict(blend_sha256=p["expected_sha256"], layers=info["order"],
                  instance=info["instance_id"], recipe_sha256=info["recipe_sha256"],
                  graph_sha256=info["structure_sha256"], pixels_sha256=info["pixels_sha256"],
                  height=info["observed"]["height"], channels=sorted(maps), face_gate=has_gate)
    manifest = dict(schema=SCHEMA, host=HOST, profile=PROFILE, object=p["object"],
                    slot=0, uv=p["uv"], resolution=n, source=source, maps=maps, normal=normal,
                    geometry=dict(path=geo.name, sha256=sha(geo), chart=result["chart"]))
    path = version / "manifest.json"
    save(path, manifest)
    digest = sha(path)
    verified(path, digest, core)
    check(sha(src) == p["expected_sha256"], "SOURCE_CHANGED")
    dest = run / ("v1-" + digest[:16])
    version.rename(dest)
    return dict(manifest=str(dest / path.name), manifest_sha256=digest, maps=list(maps), warnings=warnings)


def rebuild(run, p, blender, timeout):
    path = Path(p["manifest"])
    check(path.is_absolute(), "ABSOLUTE_MANIFEST_REQUIRED")
    digest = p["expected_sha256"]
    d, _ = verified(path, digest)
    warnings = boundary_policy(p, d["source"].get("face_gate"))
    version = run / ".staging"
    version.mkdir()
    for name in ["manifest.json", "geometry.json"] + [x["path"] for x in d["maps"].values()]:
        shutil.copyfile(path.parent / name, version / name)
    target = version / "manifest.json"
    verified(target, digest)
    base = dict(manifest=str(target), digest=digest)
    build = worker(blender, run / "build", "receive.py", dict(base, op="build"), timeout)
    cold = dict(base, op="cold", blend_sha256=build["blend_sha256"],
                render=p.get("render",False), capture=p.get("diagnostics",False))
    check_result = worker(blender, run / "cold", "receive.py", cold, timeout)
    verified(target, digest)
    dest = run / ("received-" + digest[:16])
    version.rename(dest)
    return dict(blend=str(dest/"receiver.blend"), blend_sha256=build["blend_sha256"],
                manifest_sha256=digest, cold=str(run / "cold/result.json"),
                maps=sorted(check_result["files"]), warnings=warnings)


def execute(action, params, *, blender, jobs_dir, timeout=180, core=None):
    start = time.monotonic()
    run = Path(jobs_dir).resolve() / "exchange" / uuid.uuid4().hex
    run.mkdir(parents=True)
    answer = dict(schema_version="1.0", command="surface." + action, job_id=run.name,
                  artifacts=dict(folder=str(run)), ok=False, error=None, data=None)
    try:
        check(action in ("export","rebuild"), "BAD_ACTION")
        if action == "export":
            check(core and Path(core).is_absolute() and Path(core).is_file(), "EXCHANGE_CORE_REQUIRED")
            data = export(run, params, blender, core, timeout)
        else:
            data = rebuild(run, params, blender, timeout)
        answer.update(ok=True, data=data)
    except Exception as exc:
        answer["error"] = dict(code="EXCHANGE_FAILED", message=str(exc))
    answer["artifacts"]["wall_s"] = round(time.monotonic()-start,3)
    save(run / "receipt.json", answer)
    return answer


def main():
    if sys.argv[1:2] == ["_inspect"]:
        sys.path.insert(0,str(PROJECT / "tools"))
        from surface_workflow.api import execute as surface
        save("result.json", surface("inspect",read("job.json"),blender=sys.argv[2],
                                    jobs_dir=Path.cwd(),timeout=int(sys.argv[3])))
        return
    parser = argparse.ArgumentParser()
    parser.add_argument("--jobs-dir", type=Path, required=True)
    parser.add_argument("--timeout", type=int, default=180)
    commands = parser.add_subparsers(dest="action", required=True)
    for action in ("export","rebuild"):
        cmd = commands.add_parser(action)
        cmd.add_argument("--expected-sha256",required=True)
        cmd.add_argument("--render",action="store_true")
        cmd.add_argument("--diagnostics",action="store_true")
        cmd.add_argument("--require-face-boundaries",action="store_true")
        if action == "export":
            cmd.add_argument("--core",required=True)
            cmd.add_argument("--file",required=True)
            cmd.add_argument("--object",required=True)
            cmd.add_argument("--uv",required=True)
            cmd.add_argument("--resolution",type=int,default=512)
        else:
            cmd.add_argument("--manifest",required=True)
    args = vars(parser.parse_args())
    result = execute(args.pop("action"), args, blender=BLENDER, jobs_dir=args.pop("jobs_dir"),
                     timeout=args.pop("timeout"), core=args.pop("core",None))
    print(json.dumps(result))
    raise SystemExit(0 if result["ok"] else 1)


if __name__ == "__main__":
    main()
