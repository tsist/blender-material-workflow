# SPDX-License-Identifier: GPL-3.0-or-later
"""Trusted worker for the public material-library loader. No arbitrary projects."""
import hashlib
import json
from pathlib import Path
import sys
import bpy

sys.dont_write_bytecode=True
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/"tools"))
from surface_workflow import builtin_library as catalog
from surface_workflow.jobs import require,sha,encode
from surface_workflow.tiling import controls

require(bpy.app.version==(5,3,0) and bpy.app.build_hash==b"02f0899d78e3","Expected Blender build 02f0899d78e3")
mode,work=sys.argv[sys.argv.index("--")+1:]
d=Path(work); pack=d/"pack"; file=d/"receiver.blend"
row=json.loads((d/"selected.json").read_bytes())
if mode=="assign":
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.mesh.primitive_uv_sphere_add(segments=32,ring_count=16)
    obj=bpy.context.object
    obj.data.uv_layers.active.name="Receiver active UV"
    mat=catalog.use_asset(row["id"],root=pack,obj=obj,expected_sha256=row["sha256"])
    require(obj.active_material==mat and mat.name==row["material"],"Wrong material assigned")
    controls.state(mat)  # this receiver promises an editable Surface finish, not a generic node tree
    require("FINISHED" in bpy.ops.wm.save_as_mainfile(filepath=str(file),compress=True,relative_remap=False),"Save failed")
elif mode=="check":
    require(not (pack/row["file"]).exists() and not (pack/"index.json").exists(),"Source still present in transfer stage")
    require("FINISHED" in bpy.ops.wm.open_mainfile(filepath=str(file),load_ui=False,use_scripts=False),"Reopen failed")
    obj,=bpy.context.scene.objects; mat,=obj.data.materials
    require(obj.type=="MESH" and obj.active_material==mat and obj.data.uv_layers.active.name=="Receiver active UV",
            "Wrong receiver or UV")
    require(mat.name==row["material"] and mat.get("surface_builtin_id")==row["id"] and
            mat.get("surface_builtin_sha256")==row["sha256"] and not bpy.data.texts and
            not bpy.data.libraries and not any(b.library for b in bpy.data.user_map()),"Wrong local material")
    catalog._validate(mat)
    recipe,gains=controls.state(mat)
    maps={}
    for key,ref in recipe["maps"].items():
        image=mat.node_tree.nodes[key].image
        require(image and image.packed_file,"Missing packed PNG")
        maps[key]=hashlib.sha256(image.packed_file.data).hexdigest()
        require(maps[key]==ref["sha256"],"Packed bytes changed: "+key)
    for k,v in gains.items():
        pin=mat.node_tree.nodes[controls.CONTROL+k].inputs[1]
        changed=.25 if v!=.25 else .5
        pin.default_value=changed
        require(controls.state(mat)[1][k]==changed,"Uneditable control")
        pin.default_value=v
    require(controls.state(mat)==(recipe,gains),"Original edit not restored")
    (d/"verified.json").write_bytes(encode(dict(cold_reopen=True,maps=maps,controls=sorted(gains),
            uv=obj.data.uv_layers.active.name,linked=False,receiver_sha256=sha(file))))
else:
    raise ValueError("Invalid mode")
