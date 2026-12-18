"""No package access. Produce native edits and faults in a factory process."""
from pathlib import Path
import json
from math import radians
import sys
import bpy

root = Path(sys.argv[-1])
assert bpy.app.background and not bpy.app.online_access
assert not any(k.startswith("surface_workflow") for k in sys.modules)
src = json.loads((root/"patch.result.json").read_text(encoding="utf8"))["candidate"]
for mode in ("manual","posed","unknown","broken","shared_mat","shared_group","lost","drift"):
    bpy.ops.wm.open_mainfile(filepath=src,load_ui=False,use_scripts=False)
    obj = bpy.data.objects["Coupling"]
    assert not obj.data.uv_layers
    mat = obj.material_slots[0].material
    stack = next(n for n in mat.node_tree.nodes if n.type=="GROUP")
    tree = stack.node_tree
    if mode == "manual":
        stack.inputs["dust"].default_value = 0
    elif mode == "posed":
        obj.scale = (.86,1.3,1.4)
        obj.rotation_euler = (radians(51),radians(5),radians(-38))
        obj.location = (.041,-.027,.003)
    elif mode == "unknown":
        tree.nodes["noise:grain"].normalize = False
    elif mode == "broken":
        tree.links.remove(tree.nodes["weight:dust"].inputs[0].links[0])
    elif mode == "shared_mat":
        bpy.data.objects["Unrelated"].data.materials[0] = mat
    elif mode == "shared_group":
        other = bpy.data.objects["Unrelated"].data.materials[0]
        other.node_tree.nodes.new("ShaderNodeGroup").node_tree = tree
    elif mode == "drift":
        obj.data.attributes["Patch"].data[0].value = 1.
    else:
        obj.data.attributes["Patch"].name = "missing"
    path = root/(mode+".blend")
    assert not path.exists()
    assert "FINISHED" in bpy.ops.wm.save_as_mainfile(filepath=str(path),copy=True,compress=True)
assert not any(k.startswith("surface_workflow") for k in sys.modules)
