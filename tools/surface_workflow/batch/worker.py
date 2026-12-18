"""Exactly one batch stage per factory process. The parent alone publishes results."""
import sys
sys.dont_write_bytecode = True

from contextlib import ExitStack
from pathlib import Path

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from surface_workflow.batch import scene
from surface_workflow.batch.protocol import attempt, authorize, bind, token
from surface_workflow.jobs import Failure, Runtime, digest, lock, require, sha, write
from surface_workflow.transfer.frozen import Frozen
from surface_workflow.rebind.host import save_new


def process(root, job, files):
    require(bpy.app.background and bpy.app.version == (5, 3, 0)
            and bpy.app.build_hash == b"02f0899d78e3" and not bpy.app.online_access
            and not bpy.context.preferences.filepaths.use_scripts_auto_execute,
            "unexpected Blender build or runtime")
    directory = root.parent.parent
    state = files.json(directory / "state.json", job["state_sha256"])
    authorize(root, job, state)
    request, binding = bind(files, Path(job["request"]), job["request_sha256"], Path(bpy.app.binary_path))
    require(digest(binding) == state["intent"], "input or implementation changed")
    targets = request["targets"]
    mode = job["token"]["stage"]
    rt = Runtime(bpy.app.binary_path, root, job["timeout"])
    source = request["source"]

    def committed(part, stage):
        folder = attempt(directory, part["job_id"]) / stage
        proof = files.json(folder / "result.json", part["result_sha256"])
        return folder, proof["data"]

    if mode != "plan":
        _, plan = committed(state["parts"][0], "plan")
    if mode == "verify":
        part = state["parts"][1]
        folder, written = committed(part, "write")
        source = str(folder / "candidate.blend")
        files.pin(source, written["candidate_sha256"])
    require("FINISHED" in bpy.ops.wm.open_mainfile(filepath=source, load_ui=False, use_scripts=False),
            "cannot open batch input")
    if mode == "verify":
        return scene.observe(rt, targets, plan, token(state, part["job_id"], 1), cold_root=root)
    observed, builds = scene.compile_all(rt, request, root, None if mode=="plan" else plan)
    if mode == "plan":
        return observed
    require(mode == "write" and observed == plan, "input drift after planning")
    scene.assign(targets, builds, job["token"])
    actual = scene.observe(rt, targets, plan, job["token"])
    path = root / "candidate.blend"
    pending = root / "pending.blend"
    save_new(pending)
    pending.rename(path)  # atomic, no replacement on the supported Windows host
    return dict(actual, candidate_sha256=sha(path))


def main():
    key, = sys.argv[sys.argv.index("--")+1:]
    root = Path.cwd()
    with lock(root.parent / "worker.lock"), ExitStack() as stack:
        files = Frozen(stack)
        job = files.json(root / "job.json", key)
        require(not (root / "result.json").exists() and not (root / "candidate.blend").exists(),
                "occupied batch stage")
        try:
            data = process(root, job, files)
        except Failure as exc:
            write(root / "refusal.json", dict(job_sha256=key, code=exc.code, message=str(exc)[:1024]))
            raise
        stamp = write(root / "result.json", dict(job_sha256=key, token=job["token"], data=data))
        print("SURFACE_BATCH " + stamp, flush=True)


if __name__ == "__main__":
    main()
