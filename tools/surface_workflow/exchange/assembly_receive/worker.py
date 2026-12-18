"""Run in an offline factory Blender process, never import Surface Workflow."""
import os
from pathlib import Path
import sys
sys.dont_write_bytecode = True
HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parent))

import bpy
import contract
import geometry
import shader
from contract import HOST, check, compare_bevel, json, local, save, sha, validate
from geometry import snapshot
from shader import build, inspect


def main(job):
    version = ".".join(map(str, bpy.app.version)) + " " + bpy.app.build_hash.decode()
    check(version == HOST and bpy.app.background and not bpy.app.online_access
          and not bpy.context.preferences.filepaths.use_scripts_auto_execute, "HOST_ISOLATION")
    d = job["manifest"]
    validate(d, d["white_sha256"])
    blend = Path(job["blend"])
    building = "source" in job
    source = Path(job["source"]) / "white.blend" if building else blend
    pin = d["white_sha256"] if building else job["expected"]
    check(sha(local(source)) == pin, "SOURCE_DRIFT")
    check("FINISHED" in bpy.ops.wm.open_mainfile(filepath=str(source), load_ui=False,
                                                use_scripts=False), "OPEN_FAILED")
    check(bpy.context.scene.render.threads == 1, "THREADS")
    files = [HERE, *(Path(module.__file__).resolve() for module in (contract, geometry, shader))]
    check(all(p.parent == HERE.parent for p in files), "WORKER_SOURCE")
    result = dict(host=version, pid=os.getpid(), script=str(HERE), script_sha256=sha(HERE),
                  files={p.name:sha(p) for p in files}, threads=bpy.context.scene.render.threads,
                  addons=sorted(bpy.context.preferences.addons.keys()), source_sha256=pin)
    targets = d["targets"]
    if building:
        before, coverage, result["before_bevel"] = snapshot(targets, False)
        result.update(before=before, implicit_first_slots=[t["object"] for t in targets
                      if not bpy.data.objects[t["object"]].material_slots])
        for index, t in enumerate(targets):
            build(t, index, source.parent)
        # Discard stale render destinations, never persist the input directory.
        bpy.context.scene.render.filepath = "//render/"
    state, scope, result["bevel"] = snapshot(targets, True)
    if building:
        result["max_bevel_ulp"] = compare_bevel(result["before_bevel"], result["bevel"])
        if state != before or coverage != scope:
            save(Path("drift.json"), [before, state, coverage, scope])
            raise ValueError("WHITE_DRIFT")
        check(not blend.exists(), "OUTPUT_EXISTS")
    else:
        check(bpy.context.scene.render.filepath.replace("\\", "/") == "//render/",
              "RENDER_DESTINATION")
    result.update(geometry=state, coverage=scope, targets=inspect(targets),
                  external=bpy.utils.blend_paths(), space=bpy.data.colorspace.working_space,
                  surface_modules=sorted(k for k in sys.modules if "surface_workflow" in k))
    check(not result["surface_modules"], "PLUGIN_PRESENT")
    if building:
        check("FINISHED" in bpy.ops.wm.save_as_mainfile(filepath=str(blend), relative_remap=False,
              compress=True, check_existing=False), "SAVE_FAILED")
    check(sha(local(source)) == pin, "SOURCE_DRIFT")
    result["blend_sha256"] = sha(local(blend))
    save(Path("result.json"), result)
    print("ASSEMBLY_RECEIVE", result["pid"], sha(Path("result.json")), flush=True)


if __name__ == "__main__":
    main(json.loads(Path(sys.argv[-1]).read_text(encoding="utf8")))
