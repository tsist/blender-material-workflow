# SPDX-License-Identifier: GPL-3.0-or-later
"""Read only the declared model/UV/assigned faces in a disposable trusted project snapshot."""
import json,sys
from pathlib import Path
import bpy
HERE=Path(__file__).resolve().parent
sys.dont_write_bytecode=True;sys.path[:0]=[str(HERE),str(HERE.parents[1]/"tools")]
from receive_catalog_project_state import mesh_hash
from surface_workflow.jobs import require,digest,encode
from surface_workflow.linux_compose import check_images
require(bpy.app.version==(5,3,0) and bpy.app.build_hash==b"02f0899d78e3" and bpy.app.background and
    not bpy.app.online_access and not bpy.context.preferences.filepaths.use_scripts_auto_execute,"Need fixed offline Blender 5.3")
root,side=sys.argv[sys.argv.index("--")+1:];d=Path(root);source=d/(side+".blend")
require(bpy.ops.wm.open_mainfile(filepath=str(source),load_ui=False,use_scripts=False)=={"FINISHED"},"Cannot open staged project")
require(not bpy.data.libraries and not bpy.data.actions and not bpy.data.texts,"Trusted local static project without linked libraries, animation or Text required")
check_images(bpy.data.images);rows=[]
for t in json.loads((d/"targets.json").read_bytes()):
    ob=bpy.context.scene.objects.get(t['object']);i=t['slot'];uv=t['uv']
    require(ob and ob.type=="MESH" and not ob.library and not ob.override_library and
        not ob.modifiers and not ob.constraints and not ob.data.shape_keys,"Expected simple static mesh: "+t["object"])
    m=ob.data;require(len(m.loops)<=1000000 and m.uv_layers.get(uv) and m.polygons,"Missing UV or excessive/empty mesh")
    faces=[q.index for q in m.polygons if q.material_index==i]
    require(faces and (i<len(ob.material_slots) or (side=="white" and i==0 and not ob.material_slots)),"No such occupied face range")
    if side!="white":require(ob.material_slots[i].material is not None,"Missing actual authored material")
    rows.append(dict(object=ob.name,mesh=m.name,slot=i,uv=uv,assigned_faces=len(faces),face_index_sha256=digest(faces),
        geometry_uv_sha256=digest(mesh_hash(m)),world=[list(r) for r in ob.matrix_world]))
(d/(side+"-read.json")).write_bytes(encode(rows))

