# SPDX-License-Identifier: GPL-3.0-or-later
"""Fresh offline Blender hierarchy witness on already isolated assembly copies."""
from pathlib import Path
import sys,json,hashlib
import bpy
source,expected,output=sys.argv[sys.argv.index("--")+1:]
assert bpy.app.version==(5,3,0) and bpy.app.build_hash==b"02f0899d78e3" and bpy.app.background
assert not bpy.app.online_access and not bpy.context.preferences.filepaths.use_scripts_auto_execute
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
assert sha(source)==expected
assert bpy.ops.wm.open_mainfile(filepath=source,load_ui=False,use_scripts=False)=={"FINISHED"}
assert not bpy.data.libraries and not bpy.data.texts and not bpy.data.actions and len(bpy.data.scenes)==1
assert not bpy.data.node_groups and not bpy.data.sounds and not bpy.data.movieclips
sc=bpy.context.scene
assert not sc.compositor_effects and not (sc.sequence_editor and sc.sequence_editor.strips_all)
assert sc.unit_settings.scale_length==1
assert not bpy.utils.blend_paths(),"Loose external paths"
for b in bpy.data.user_map():
    assert not b.library and not b.override_library and not getattr(b,"animation_data",None)
    assert not list(b.keys()),"User data properties outside bounded local assembly"
bpy.context.view_layer.update()
assert len(sc.objects)<=16 and len(bpy.data.objects)==len(sc.objects)
objs={}
for ob in sc.objects:
    assert ob.type in {"MESH","EMPTY"} and not ob.animation_data and not ob.modifiers and not ob.constraints
    assert ob.instance_type=="NONE" and not ob.hide_render and (not ob.parent or ob.parent_type=="OBJECT")
    if ob.type=="MESH":
        assert ob.data.users==1 and not ob.data.shape_keys and len(ob.data.vertices)<=100000
        assert all(s.link=="DATA" for s in ob.material_slots)
    objs[ob.name]=dict(type=ob.type,parent=ob.parent.name if ob.parent else None,
        groups=sorted(c.name for c in ob.users_collection),
        world=[list(v) for v in ob.matrix_world],basis=[list(v) for v in ob.matrix_basis])
cols={c.name:dict(children=sorted(x.name for x in c.children),
                  objects=sorted(o.name for o in c.objects)) for c in bpy.data.collections}
assert sha(source)==expected
Path(output).write_text(json.dumps(dict(scene=sc.name,root=[c.name for c in sc.collection.children],
                  root_objects=sorted(o.name for o in sc.collection.objects),objects=objs,collections=cols),
                  sort_keys=True,allow_nan=False))
