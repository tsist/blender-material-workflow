# SPDX-License-Identifier: GPL-3.0-or-later
"""Fixed source-only worker; it never accepts a user's .blend, script or output path."""
import hashlib
import json
from pathlib import Path
import sys
import bpy

sys.dont_write_bytecode=True
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/"tools"))
from surface_workflow.jobs import require
from surface_workflow.tiling import controls
from surface_workflow.tiling.worker import _build
require(bpy.app.version==(5,3,0) and bpy.app.build_hash==b"02f0899d78e3","Expected supported Blender build")
mode,folder=sys.argv[sys.argv.index("--")+1:]; d=Path(folder)
r=json.loads((d/"recipe.json").read_bytes()); sample=d/"sample.blend"
if mode=="create":
    bpy.ops.wm.read_factory_settings(use_empty=True)
    mat=_build(r,d); controls.equip(mat,r)
    bpy.ops.mesh.primitive_uv_sphere_add(segments=64,ring_count=32)
    obj=bpy.context.object
    obj.name="Surface UV Sample"
    for face in obj.data.polygons:face.use_smooth=True
    obj.data.materials.append(mat)
    require("FINISHED" in bpy.ops.wm.save_as_mainfile(filepath=str(sample),compress=True,relative_remap=False),"Save failed")
elif mode=="reopen":
    require("FINISHED" in bpy.ops.wm.open_mainfile(filepath=str(sample),load_ui=False,use_scripts=False),"Reopen failed")
    obj,=bpy.context.scene.objects; mat,=obj.data.materials
    require(obj.type=="MESH" and len(obj.data.uv_layers)==1 and obj.data.uv_layers.active.active_render and mat.name==r["name"]
            and not mat.library and not bpy.data.libraries and not bpy.data.texts,"Wrong receiver")
    tree=mat.node_tree
    recipe,gains=controls.state(mat)
    require(recipe==r and all(v==1.0 for v in gains.values()),"Graph/state changed")
    normal=next(n for n in tree.nodes if n.type=="NORMAL_MAP")
    shader=next(n for n in tree.nodes if n.type=="BSDF_PRINCIPLED")
    require(normal.space=="TANGENT" and normal.convention=="OPENGL" and
            normal.inputs["Color"].links[0].from_node==tree.nodes["normal"] and
            shader.inputs["Normal"].links[0].from_node==normal, "Wrong tangent +Y connection")
    out={}
    for key,ref in r["maps"].items():
        tex=tree.nodes[key]; im=tex.image
        require(im and im.packed_file and im.colorspace_settings.name==("sRGB" if key=="base_color" else "Non-Color")
                and tex.extension=="REPEAT" and not (d/ref["path"]).exists(), "Missing packed map or wrong color role")
        out[key]=hashlib.sha256(im.packed_file.data).hexdigest()
        require(out[key]==ref["sha256"],"Packed PNG differs from input")
    require("ao" not in out or not tree.nodes["ao"].outputs[0].is_linked,"AO must remain separate")
    for key in gains:
        pin=tree.nodes[controls.CONTROL+key].inputs[1];pin.default_value=.5
        require(controls.state(mat)[1][key]==.5,"Scalar control failed")
        pin.default_value=1.
    (d/"verified.json").write_text(json.dumps(dict(maps=out,editable_controls=sorted(gains),cold_reopen=True,
         normal="tangent +Y (OpenGL)",uv=obj.data.uv_layers.active.name,accepted=False)),encoding="utf8")
else:
    raise RuntimeError("Unknown mode")
