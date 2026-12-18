"""Invoke only via the isolated trial driver, never from a live scene."""
import sys
sys.dont_write_bytecode = True
from pathlib import Path
import bpy

sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from surface_workflow.jobs import require, sha, read, write
from surface_workflow.rebind import fixture, host

mode, dest, *args = sys.argv[sys.argv.index("--")+1:]
root = Path(dest).resolve()
require(root.is_relative_to(Path(__file__).resolve().parents[3] /
        "runtime/audit/material-b3-rebind-20261217"),"not a private trial directory")
require(bpy.app.background and not bpy.app.online_access and
        not bpy.context.preferences.filepaths.use_scripts_auto_execute and
        bpy.app.version == (5,3,0) and bpy.app.build_hash == b"02f0899d78e3","wrong host")
if mode in ("initial","wide"):
    require(sha(bpy.data.filepath)=="0eb691276d7d16ba5fdef18ee560c62aea74d6a40255af904a180c575d536f20",
            "unexpected drill source")
    fixture.setup(root,mode=="wide")
elif mode == "snapshot":
    stamp = host.snapshot(root, read(Path(args[0])))
    print("SURFACE_REBIND_SNAPSHOT " + stamp, flush=True)
elif mode == "inventory":
    info=read(Path(args[0]))
    obj=host._object(info["source"],info["sha256"],info["object"],info["slot"])
    write(root/"protected.json",host.other_slots(obj,info["slot"]))
elif mode == "transfer":
    host.transfer(root, read(Path(args[0])))
elif mode == "negative":
    fixture.negatives(root, read(Path(args[0])))
elif mode == "drift":
    # Only in an unsaved scratch process. Keep UV name, faces and the whole old
    # material. Mirror every assigned corner, then ask the real v2 planner to revise.
    obj=host._object(bpy.data.filepath,args[0],fixture.SOURCE,fixture.SLOT)
    layer=obj.data.uv_layers["GripUV"]
    for face in obj.data.polygons:
        if face.material_index==fixture.SLOT:
            for i in face.loop_indices:
                uv=layer.uv[i].vector
                uv.x=1-uv.x
    obj.data.update()
    host.save_new(root/"same-name-drift.blend")
else:
    raise ValueError(mode)
