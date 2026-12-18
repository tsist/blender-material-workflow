"""No production CLI. Each action runs in a new factory Blender process."""
import json
import os
from pathlib import Path
import sys
sys.dont_write_bytecode = True
import bpy

args = sys.argv[sys.argv.index("--")+1:]
task, out = args[0], Path(args[1])
assert bpy.app.background and bpy.app.version==(5,3,0) and bpy.app.build_hash==b"02f0899d78e3"
assert not bpy.app.online_access and not bpy.context.preferences.filepaths.use_scripts_auto_execute
assert not any("workflow" in a.module or a.module.startswith("bl_ext.user") for a in bpy.context.preferences.addons)
sys.path.insert(0,str(Path(__file__).resolve().parent))


def dump(file,data):
    with file.open("x",encoding="utf8") as stream:
        json.dump(data,stream,allow_nan=False,ensure_ascii=False,indent=1)


def save(file):
    assert not file.exists()
    assert bpy.ops.wm.save_as_mainfile(filepath=str(file),compress=True)=={"FINISHED"}


dump(out/(task+".process.json"),dict(pid=os.getpid(),build=bpy.app.build_hash.decode(),online=bpy.app.online_access))
if task=="example":
    from example import extract_example
    extract_example(out,out.parent/"trial03"/"B0.blend")
elif task=="fixtures":
    from fixture import build
    for code in ("A","B0","B1"):
        build(code,out,dump,save)
else:
    from material import run
    run(task,out,dump,save)
