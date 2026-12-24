"""Rebuild a public assembly on a pinned white copy. No author or add-on dependencies."""
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import uuid

if __package__:
    from .contract import check, compare_bevel, inputs, local, save, sha
else:
    from contract import check, compare_bevel, inputs, local, save, sha

HERE = Path(__file__).resolve().parent


def environment(root):
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith(
           ("BLENDER_", "PYTHON", "OCIO"))}
    for name in ("TMP", "TEMP", "LOCALAPPDATA", "APPDATA", "BLENDER_USER_RESOURCES",
                 "BLENDER_USER_CONFIG", "BLENDER_USER_DATAFILES", "BLENDER_USER_SCRIPTS",
                 "BLENDER_USER_CACHE", "BLENDER_USER_EXTENSIONS"):
        path = root / name
        path.mkdir()
        env[name] = str(path)
    if sys.platform == "linux":
        for variable, name in (("HOME","home"),("TMPDIR","tmp"),("XDG_CONFIG_HOME","xdg-config"),
                               ("XDG_DATA_HOME","xdg-data"),("XDG_CACHE_HOME","xdg-cache")):
            folder = root / name
            folder.mkdir()
            env[variable] = str(folder)
    env.update(PYTHONDONTWRITEBYTECODE="1", OMP_NUM_THREADS="2", OPENBLAS_NUM_THREADS="1",
               MKL_NUM_THREADS="1", CUDA_CACHE_DISABLE="1", __GL_SHADER_DISK_CACHE="0")
    return env


def run(blender, folder, script, job, timeout):
    folder.mkdir()
    save(folder / "job.json", job)
    argv = [str(blender), "--background", "--factory-startup", "--disable-autoexec",
            # Exact tangent digests require a deterministic reduction order.
            "--offline-mode", "-t", "1", "--python-exit-code", "1", "--python",
            str(script), "--", str(folder / "job.json")]
    start = time.monotonic()
    log = folder / "host.log"
    with log.open("xb") as out:
        result = subprocess.run(argv, env=environment(folder), cwd=folder, timeout=timeout,
                                stdout=out, stderr=subprocess.STDOUT)
    save(folder / "process.json", dict(argv=argv, elapsed=time.monotonic()-start,
                                      returncode=result.returncode, script_sha256=sha(script)))
    if result.returncode:
        lines = log.read_text(encoding="utf8", errors="replace").splitlines()
        detail = next((s for s in reversed(lines) if "Error:" in s and
                       not s.startswith("Error: script failed")), "failed")
        raise ValueError(f"{folder.name}: {detail} ({log})")
    return json.loads((folder / "result.json").read_text(encoding="utf8"))


def execute(params, *, blender, jobs_dir, timeout=600, core=None):
    """Create a fresh, all-or-nothing result. core is reserved for CLI compatibility."""
    start = time.monotonic()
    blender = local(Path(blender))
    root = Path(jobs_dir)
    check(root.is_absolute() and ".." not in root.parts, "ABSOLUTE_JOBS_REQUIRED")
    for directory in [*reversed(root.parents), root]:
        if not directory.exists():
            directory.mkdir(exist_ok=True)
        local(directory, folder=True)
    work = root / ("receive-" + uuid.uuid4().hex[:16])
    work.mkdir()
    script = HERE / "worker.py"
    files = {name:sha(HERE / name) for name in ("contract.py", "geometry.py", "shader.py", "worker.py")}
    try:
        save(work / "request.json", params)
        stage = work / "input"
        d = inputs(params, stage)
        pending = work / "pending"
        pending.mkdir()
        blend = pending / "assembly.blend"
        task = dict(manifest=d, blend=str(blend))
        built = run(blender, work / "build", script, dict(task, source=str(stage)), timeout)
        check(sha(local(blend)) == built["blend_sha256"], "OUTPUT_DRIFT")
        # The entire actual input used by Blender is gone at its previous path.
        # The cold job gets no source paths, not even the manifest directory.
        stage.rename(work / "detached")
        check(not stage.exists(), "INPUT_STILL_ONLINE")
        cold = run(blender, work / "reopen", script, dict(task, expected=built["blend_sha256"]), timeout)
        check(cold["files"] == built["files"] == files
              and cold["pid"] != built["pid"] and built["script"] == cold["script"] == str(script)
              and cold["script_sha256"] == built["script_sha256"] == sha(script), "WORKER_IDENTITY")
        check(cold["geometry"] == built["before"] == built["geometry"], "GEOMETRY_OR_ASSIGNMENT_DRIFT")
        check(cold["targets"] == built["targets"] and cold["coverage"] == built["coverage"],
              "MATERIAL_DRIFT")
        check(inputs(params) == d, "INPUT_DRIFT")
        check(sha(local(blend)) == built["blend_sha256"] == cold["blend_sha256"], "OUTPUT_DRIFT")
        result = dict(blend=str(work / "result" / blend.name), blend_sha256=cold["blend_sha256"],
                      host=cold["host"], independent_reopen=True, coverage=cold["coverage"],
                      targets=cold["targets"], white_sha256=d["white_sha256"],
                      manifest_sha256=params["expected_sha256"], author_sha256_claim=d["author_sha256"],
                      author_verified=False, receipt=str(work / "result" / "receipt.json"), local_only=True,
                      max_bevel_ulp=compare_bevel(built["before_bevel"], cold["bevel"]),
                      stages={k: sha(work / k / "result.json") for k in ("build", "reopen")},
                      elapsed=time.monotonic()-start)
        save(pending / "receipt.json", result)
        # Keep the result and receipt in the same atomic rename.
        pending.rename(work / "result")
        return result
    except Exception as exc:
        save(work / "failure.json", dict(error=str(exc), elapsed=time.monotonic()-start))
        raise


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    for flag in ("--request", "--jobs-dir", "--blender"):
        parser.add_argument(flag, type=Path, required=True)
    parser.add_argument("--timeout", type=int, default=600)
    args = parser.parse_args()
    from contract import unique
    data = json.loads(args.request.read_text(encoding="utf-8-sig"), object_pairs_hook=unique)
    print(json.dumps(execute(data, blender=args.blender, jobs_dir=args.jobs_dir, timeout=args.timeout)))
