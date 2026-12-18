"""Synchronous surface.portable and surface.portable-check. No publication operation."""
import argparse
import os
import json
from pathlib import Path
import re
import stat
import subprocess
import sys
import time
import uuid

HERE = Path(__file__).resolve().parent
if not __package__:
    sys.path.insert(0, str(HERE.parents[1]))
    __package__ = "surface_workflow.portable"
from ..exchange.cli import environment
from ..jobs import Runtime, read, write
from .guard import (HOST, POLICY, SCHEMA, digest, encode, file_hash, hashed, keys, need,
                    png, relative, safe, storage, trace_check)

PROJECT = HERE.parents[2]
HOST_EXE = Path(os.environ.get("SURFACE_BLENDER") or PROJECT/"runtime/blender/releases/5.3.0/blender-5.3.0-windows-x64/blender.exe")
PREVIEW_EXE = HERE/"target/release/surface-portable.exe"
PINS = "route object uv definition_sha256 trace_sha256".split()


def local(value):
    path = Path(value)
    need(path.is_absolute() and re.fullmatch(r"[a-zA-Z]:", path.drive)
         and not any(":" in part or part == ".." for part in path.parts[1:])
         and path.resolve() == path, "LOCAL_PHYSICAL_PATH_REQUIRED")
    return path


def file(value, expected, suffix):
    path = local(value)
    info = path.lstat()
    need(path.suffix.lower() == suffix and stat.S_ISREG(info.st_mode)
         and not (info.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT)
         and info.st_nlink == 1 and file_hash(path) == hashed(expected), "FILE_OR_HASH_MISMATCH")
    return path


def worker(run, mode, job, timeout):
    need(mode in {"extract","build","cold","verify","reference","preview"}, "UNKNOWN_WORKER")
    root = run/mode
    root.mkdir()
    task = root/"job.json"
    write(task, dict(job, timeout=timeout))
    argv = [str(HOST_EXE), "--background", "--factory-startup", "--disable-autoexec",
            "--offline-mode", "-t", "2", "--python-exit-code", "1", "--python",
            str(HERE/"worker.py"), "--", str(task)]
    log = root/"host.log"
    with log.open("xb") as stream:
        rc = subprocess.run(argv, cwd=root, env=environment(root), stdout=stream, stderr=subprocess.STDOUT,
                            timeout=timeout, creationflags=subprocess.CREATE_NO_WINDOW).returncode
    lines = log.read_text(encoding="utf8", errors="replace").splitlines()
    if rc or any(re.search(r"(?i)(^|\|\s+)error[: ]", s) for s in lines):
        error = next((s for s in reversed(lines) if re.fullmatch(r"ValueError: [A-Z0-9_]+",s)), "WORKER_FAILED")
        raise ValueError(mode+" "+error+" (see "+mode+"/host.log)")
    result = read(root/"result.json")
    need(result["host"] == HOST and result["mode"] == mode and
         result["surface_imported"] is (mode in ("build","extract","verify")), "WORKER_IDENTITY")
    return result


def validate_pins(p):
    need(p["route"] in ("bundle", "native"), "UNKNOWN_ROUTE")
    for field in ("object", "uv"):
        need(isinstance(p[field], str) and p[field].strip() and len(p[field].encode()) <= 63,
             "MISSING_TARGET")
        safe(p[field])
    for field in ("definition_sha256", "trace_sha256", "source_sha256"):
        hashed(p[field])


def preview(rt, path):
    row = dict(path=str(path), sha256=file_hash(path))
    need(rt.native("evidence", images=[row]) == [[320, 320]], "BAD_PREVIEW")
    return rt.native("mask", file=row, points=[])


def canonical(data, timeout):
    result = subprocess.run([str(PREVIEW_EXE)], input=data, timeout=timeout, capture_output=True,
                            creationflags=subprocess.CREATE_NO_WINDOW)
    need(result.returncode == 0, "PREVIEW_CODEC_FAILED")
    return result.stdout


def check_package(run, path, expected, rt, pins):
    root = path.parent
    need(path.name == "manifest.json" and {p.name for p in root.iterdir()} ==
         {"material.blend", "manifest.json", "preview.png"}, "UNEXPECTED_PACKAGE_FILES")
    file(path, expected, ".json")
    m = read(path, expected)
    need(encode(m) == path.read_bytes(), "NONCANONICAL_MANIFEST")
    keys(m, "schema host policy pins blend_sha256 preview_sha256 rgba8_sha256 audit")
    need(m["schema"] == SCHEMA and m["host"] == HOST and encode(m["policy"]) == encode(POLICY),
         "DISTRIBUTION_DENIED")
    p = m["pins"]
    keys(p, " ".join(PINS + ["source_sha256"]))
    validate_pins(p)
    need(all(p[k] == v for k,v in pins.items()), "WRONG_SOURCE")
    trace_check(m["audit"]["provenance"]["trace"], p)
    # All paths other than the exact private packed filename are rejected.
    fields = dict(m["audit"]["summary"])
    name = relative(fields.pop("path"))
    safe(fields)
    safe(m["audit"]["provenance"])
    need(m["audit"]["paths"] == [name], "PATH_MISMATCH")
    blend = file(root/"material.blend", m["blend_sha256"], ".blend")
    write(run/"storage.json", dict(blocks=storage(blend), local_paths=0))
    image = file(root/"preview.png", m["preview_sha256"], ".png")
    need(image.stat().st_size <= 2 << 20, "PREVIEW_TOO_LARGE")
    content = image.read_bytes()
    png(content)
    need(canonical(content, rt.timeout) == content and preview(rt, image) == m["rgba8_sha256"],
         "PREVIEW_CHANGED")
    job = dict(p, file=str(blend), expected_sha256=m["blend_sha256"])
    cold = worker(run, "cold", job, rt.timeout)
    author = worker(run, "verify", job, rt.timeout)
    need(cold["pid"] != author["pid"] and cold["audit"] == author["audit"] == m["audit"]
         and author["graph"] == fields["graph"] and author["recipe"] == fields["recipe"],
         "INDEPENDENT_REOPEN_MISMATCH")
    for f,h in ((image,m["preview_sha256"]), (blend,m["blend_sha256"]), (path,expected)):
        need(file_hash(f) == h, "PACKAGE_CHANGED")
    return m


def make(run, params, rt):
    need(set(params) in (set(PINS+["expected_sha256","file"]),
                         set(PINS+["expected_sha256","file","solo","solo_sha256"])), "BAD_PARAMETERS")
    p = {k:params[k] for k in PINS}
    p["source_sha256"] = params["expected_sha256"]
    validate_pins(p)
    source = file(params["file"], p["source_sha256"], ".blend")
    supplied = {source:p["source_sha256"]}
    if "solo" in params:
        solo = file(params["solo"], params["solo_sha256"], ".blend")
        need(solo != source, "WRONG_SOLO")
        supplied[solo] = params["solo_sha256"]
    stage = run/".staging"
    stage.mkdir()
    job = dict(params, **p)
    original = worker(run, "extract", job, rt.timeout)
    rebuilt = worker(run, "build", dict(p, transfer_sha256=original["transfer_sha256"]), rt.timeout)
    blend = file(stage/"material.blend", rebuilt["blend_sha256"], ".blend")
    storage(blend)
    new = rebuilt["audit"]
    reference = worker(run, "reference", job, rt.timeout)
    rendered = worker(run, "preview", dict(job, material=str(blend), name=new["summary"]["name"],
                      provenance=new["provenance"], blend_sha256=rebuilt["blend_sha256"]), rt.timeout)
    need(len({r["pid"] for r in (original,rebuilt,reference,rendered)}) == 4, "PROCESS_IDENTITY")
    need(original["uv_before"] == original["uv_after"] == rendered["uv_before"] ==
         reference["uv_before"] == rendered["uv_after"] == reference["uv_after"], "UV_DRIFT")
    need(rendered["render"]["pixels"] == reference["render"]["pixels"], "RENDER_DRIFT")
    raw = file(run/"preview/image.png", rendered["render"]["sha256"], ".png")
    ref = file(run/"reference/image.png", reference["render"]["sha256"], ".png")
    preview_file = stage/"preview.png"
    data = canonical(raw.read_bytes(), rt.timeout)
    png(data)
    with preview_file.open("xb") as f:
        f.write(data)
    rgba = preview(rt, ref)
    need(preview(rt, raw) == rgba == preview(rt, preview_file), "PIXEL_MISMATCH")
    m = dict(schema=SCHEMA, host=HOST, policy=POLICY, pins=p, blend_sha256=rebuilt["blend_sha256"],
             preview_sha256=digest(data), rgba8_sha256=rgba, audit=new)
    sha = write(stage/"manifest.json", m)
    check_package(run, stage/"manifest.json", sha, rt, p)
    for f,h in supplied.items():
        need(file_hash(f) == h, "SOURCE_CHANGED")
    dest = run/("local-"+sha[:16])
    stage.rename(dest)
    need(file_hash(dest/"material.blend") == rebuilt["blend_sha256"] and
         file_hash(dest/"manifest.json") == sha and file_hash(dest/"preview.png") == digest(data),
         "DELIVERY_CHANGED")
    return dest, sha, m, dict(uv_sha256=original["uv_before"]["sha256"],
                              rendered_equal=True, input_weak=original["weak"], solo=original["solo"])


def execute(action, params, *, blender, jobs_dir, timeout=180):
    start = time.monotonic()
    uid = uuid.uuid4().hex
    answer = dict(schema_version="1.0", command="surface."+str(action), job_id=uid,
                  ok=False, artifacts={}, error=None, data=dict(POLICY))
    run = None
    try:
        need(action in ("portable","portable-check") and isinstance(params, dict) and
             not set(params).intersection({"publish","redistribute","license","use","purpose","release"}),
             "DISTRIBUTION_DENIED")
        need(Path(blender) == HOST_EXE and HOST_EXE.resolve() == HOST_EXE and HOST_EXE.is_file(),
             "UNTRUSTED_BLENDER")
        need(PREVIEW_EXE.is_file() and PREVIEW_EXE.resolve() == PREVIEW_EXE, "BUILD_PORTABLE_FIRST")
        need(type(timeout) is int and timeout > 0, "BAD_TIMEOUT")
        params = dict(params)
        slot = params.pop("slot", 0)
        need(type(slot) is int and slot == 0, "DATA_SLOT_ZERO_REQUIRED")
        folder = local(jobs_dir)/"portable"/uid
        need(folder.resolve() == folder, "UNSAFE_JOBS_DIR")
        folder.mkdir(parents=True)
        run = folder
        answer["artifacts"]["folder"] = str(run)
        rt = Runtime(str(HOST_EXE), run, timeout)
        if action == "portable":
            dest, sha, m, measurements = make(run, params, rt)
        else:
            path = local(params.pop("manifest"))
            sha = hashed(params.pop("expected_sha256"))
            need(set(params) <= set(PINS + ["source_sha256"]), "BAD_PARAMETERS")
            m = check_package(run, path, sha, rt, params)
            dest, measurements = path.parent, {}
        answer.update(ok=True, data=dict(POLICY, **measurements, manifest=str(dest/"manifest.json"),
                      manifest_sha256=sha, blend=str(dest/"material.blend"), blend_sha256=m["blend_sha256"],
                      preview=str(dest/"preview.png"), pins=m["pins"], rgba8_sha256=m["rgba8_sha256"],
                      summary=m["audit"]["summary"], independent_reopen=True, cold=str(run/"cold/result.json")))
    except Exception as exc:
        answer["error"] = dict(code="VALIDATION_FAILED", message=str(exc))
    answer["artifacts"]["wall_s"] = round(time.monotonic()-start, 3)
    if run:
        write(run/"receipt.json", answer)
    return answer


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--jobs-dir", type=Path, required=True)
    parser.add_argument("--timeout", type=int, default=180)
    parser.add_argument("action", choices=("portable","portable-check"))
    parser.add_argument("--params", type=Path, required=True)
    args = parser.parse_args()
    result = execute(args.action, read(args.params), blender=HOST_EXE, jobs_dir=args.jobs_dir,
                     timeout=args.timeout)
    print(json.dumps(result))
    raise SystemExit(0 if result["ok"] else 1)


if __name__ == "__main__":
    main()
