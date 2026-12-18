"""One offline Blender process per stage, with a fresh read of the requested file."""
import sys
sys.dont_write_bytecode = True
import hashlib
import os
from contextlib import ExitStack
from pathlib import Path

import bpy
import OpenImageIO as oiio
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from surface_workflow.inspection.contract import BUILD, HERE, project_tools, shots, spec, validate
from surface_workflow.jobs import digest, read, require, sha, write
from surface_workflow.rebind.host import save_new

TOOLS = project_tools()
sys.path[1:1] = [str(TOOLS/"blenderctl"), str(TOOLS)]
import rendering
from surface_workflow.inspection import rig


def pixels(path):
    reader = oiio.ImageInput.open(str(path))
    try:
        rgb = np.ascontiguousarray(reader.read_image(format=oiio.UINT8)[:,:,:3])
        require(np.max(np.ptp(rgb, axis=(0,1))) > 2, "flat frame")
        return hashlib.sha256(rgb.tobytes()).hexdigest()
    finally:
        reader.close()


def render(scene, job, asset, rows, folder):
    frames = []
    for n,(v,side,engine) in enumerate(shots(job["plan"])):
        row = rows[v["id"]]
        rig.select(scene, row, side)
        out = folder / ("%03d" % n)
        out.mkdir()
        manifest = spec(job["plan"],v,engine,row["camera"]["name"],asset["layer"],asset["frame"])
        params = dict(file=job["file"], expected_sha256=job["sha256"], manifest=manifest)
        with ExitStack() as stack:
            hashes = rendering.preflight(params,out,rendering.normalize_run(manifest),stack)
            require(not hashes, "unexpected external dependencies")
            report = rendering.run(params,out,prepared_hashes=hashes)
        rig.confirm(scene, row, side)
        threads = 1 if job["origin"]["kind"] == "pair" else 2
        require(scene.render.engine == engine and scene.render.threads == threads
                and (engine != "CYCLES" or scene.cycles.device == "CPU"), "actual render settings drift")
        image, = report["outputs"]
        path = Path(image["file"])
        frames.append(dict(view=v["id"], light=side, engine=engine, camera_sha256=digest(row["camera"]),
                           lighting_sha256=digest(row["rigs"][side]), file=str(path), sha256=image["sha256"],
                           pixels_sha256=pixels(path), report_sha256=sha(out/"render-report.json"),
                           checks=[c["id"] for c in v["checks"]]))
        print("RENDERED", n, v["id"], side, engine, flush=True)
    return frames


def run(folder, job):
    require(bpy.app.background and not bpy.app.online_access and bpy.app.version == (5,3,0)
            and bpy.app.build_hash == b"02f0899d78e3"
            and not bpy.context.preferences.filepaths.use_scripts_auto_execute
            and Path(__file__).resolve() == HERE/"worker.py"
            and Path(rig.__file__).resolve() == HERE/"rig.py"
            and Path(rendering.__file__).resolve() == TOOLS/"blenderctl/rendering.py",
            "wrong host or code location")
    plan, origin = job["plan"], job["origin"]
    pair = origin["kind"] == "pair"
    validate(plan, origin["targets"], pair=pair)
    file = Path(job["file"])
    require(sha(file) == job["sha256"] and
            "FINISHED" in bpy.ops.wm.open_mainfile(filepath=str(file), load_ui=False, use_scripts=False)
            and Path(bpy.data.filepath) == file, "cannot open pinned file")
    scene = bpy.context.scene
    asset = rig.inventory(scene, plan, origin["registered"] if pair else origin["targets"])
    extra = {}
    if pair:
        from surface_workflow.inspection import pair_host
        require(scene.render.threads == 1, "deterministic assembly checks need a single thread")
        if job["stage"] != "white":
            asset["pair"], extra["bevel_ulp"] = pair_host.inspect(scene, origin, job["stage"])
    if pair and job["stage"] == "white":
        require(origin["side"] == "white", "wrong white witness")
        data = pair_host.white(origin, asset)
    elif job["stage"] == "prepare":
        require(str(file) == origin["candidate"] and job["sha256"] == origin["candidate_sha256"],
                "must derive directly from candidate")
        rig.setup(scene, plan, asset, pair=pair)
        if pair:
            scene.render.threads = 1
        views = rig.measure(scene, plan, asset)
        child = folder/"review.blend"
        save_new(child)
        data = dict(asset=asset, views=views, child=str(child), child_sha256=sha(child))
    else:
        require(job["stage"] == "render" and file == folder.parent/"prepare/review.blend",
                "invalid render source")
        views = rig.measure(scene, plan, asset)
        require(digest(asset) == job["asset_sha256"], "mesh, UV, material or image drift on independent reopen")
        require(digest(views) == job["views_sha256"], "camera/light or visibility drift on independent reopen")
        data = dict(asset_sha256=digest(asset), views_sha256=digest(views),
                    frames=render(scene,job,asset,views,folder))
    require(sha(file) == job["sha256"], "source changed while running")
    return dict(stage=job["stage"], file=str(file), sha256=job["sha256"], build=BUILD,
                pid=os.getpid(), worker=str(HERE/"worker.py"), rig=str(rig.__file__),
                renderer=str(rendering.__file__), preset=str(rig.presets.__file__), data=data, **extra)


if __name__ == "__main__":
    key, = sys.argv[sys.argv.index("--")+1:]
    root = Path.cwd()
    job = read(root/"job.json",key)
    require(root.name == job["stage"] and root.parent.name == job["id"], "unexpected stage")
    result = run(root, job)
    stamp = write(root/"result.json",dict(job_sha256=key, **result))
    print("INSPECTION " + stamp, flush=True)
