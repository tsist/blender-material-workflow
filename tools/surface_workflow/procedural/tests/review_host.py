"""Verify bound targets against the actual independent review copies."""
from pathlib import Path
import sys
sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parents[2]))
import bpy

from surface_workflow.jobs import read, sha, write
from surface_workflow.procedural.review import status

assert bpy.app.background and not bpy.app.online_access and bpy.app.build_hash == b"02f0899d78e3"
results = {}
for key, target in read(sys.argv[-1]).items():
    assert sha(target["candidate"]) == target["sha256"]
    bpy.ops.wm.open_mainfile(filepath=target["candidate"],load_ui=False,use_scripts=False)
    t, = target["targets"]
    results[key] = status(bpy.context.scene.objects[t["object"]],t["slot"],t)
write(Path.cwd()/"slots.json",results)
