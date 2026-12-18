"""Private Blender entry point. Always launched in an empty factory process."""
import os
from hashlib import sha256
from pathlib import Path
import sys
import time

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2]))

import bpy
from surface_workflow.exchange.common import HOST, check, encode, read, save, sha
from surface_workflow.exchange.assembly_export import geometry, signals


def run(job):
    start = time.monotonic()
    check(bpy.app.background and not bpy.app.online_access
          and not bpy.context.preferences.filepaths.use_scripts_auto_execute
          and ".".join(map(str,bpy.app.version))+" "+bpy.app.build_hash.decode()==HOST,
          "FACTORY_HOST_REQUIRED")
    check(Path(geometry.__file__).resolve().parent==Path(signals.__file__).resolve().parent==HERE,
          "WRONG_WORKER_SOURCE")
    p = job["params"]
    author = job["role"]=="author"
    source, digest = (p["file"], p["expected_sha256"]) if author else (p["white"],p["white_sha256"])
    check(sha(source)==digest, "BLEND_CHANGED")
    check("FINISHED" in bpy.ops.wm.open_mainfile(filepath=source,load_ui=False,use_scripts=False),
          "OPEN_FAILED")
    targets = p["targets"]
    inventory = geometry.inventory(targets,author)
    data = dict(pid=os.getpid(), host=HOST, worker=str(HERE/"worker.py"), source_sha256=digest,
                surface_package=str(Path(geometry.__file__).resolve().parents[2]),inventory=inventory,
                request_sha256=sha256(encode(p)).hexdigest(),
                slot_counts={o.name:len(o.material_slots) for o in bpy.context.scene.objects if o.type=="MESH"})
    reference = None
    if author:
        ref = read(Path.cwd().parent/"white"/"result.json",job["white_result"])
        check(ref["source_sha256"]==p["white_sha256"], "WRONG_WHITE_WITNESS")
        check(ref["request_sha256"]==data["request_sha256"], "REQUEST_CHANGED")
        # Report all preflight failures. Evaluated bevel UV roundoff may
        # coexist with unsupported shading, and must not mask either reason.
        errors = []
        try:
            geometry.compare(ref["inventory"],inventory)
        except ValueError as exc:
            errors.append(str(exc))
        for name, old in ref["slot_counts"].items():
            new = data["slot_counts"].get(name)
            check(old==new or (old==0 and new==1), "SLOT_COUNT_DRIFT "+name)
        reference = ref["frames"]
        data["materials"] = []
        for t in targets:
            try:
                data["materials"].append(signals.inspect(t))
            except ValueError as exc:
                errors.append(f'{t["object"]}/{t["slot"]}: {exc}')
        check(not errors, " | ".join(errors))
    data["frames"] = geometry.frames(targets,job["core"],reference)
    if author:
        for i,t in enumerate(targets):
            print("BAKE",i,t,flush=True)
            signals.bake(bpy.context.scene.objects[t["object"]], t, data["materials"][i],
                         p["resolution"],Path.cwd()/f"t{i:03}")
        geometry.compare(inventory,geometry.inventory(targets,True))
    check(sha(source)==digest, "BLEND_CHANGED")
    data["wall_s"] = round(time.monotonic()-start,4)
    save("result.json",data)


if __name__=="__main__":
    run(read(sys.argv[-1]))
