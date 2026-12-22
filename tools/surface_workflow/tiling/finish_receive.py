"""Smoke-test selection and assignment with the same content manifest as the sidebar."""
from pathlib import Path
from hashlib import sha256
import bpy
from ..jobs import require,sha
from .. import builtin_library
from .controls import state, CONTROL


def run(job):
    t=job['token']
    path=Path(t['source'])
    require(sha(path)==t['expected'],"changed file")
    if t['mode']=='tile-retrieve':
        bpy.ops.wm.read_factory_settings(use_empty=True)
        root=builtin_library.default_root()
        matches=[a for a in builtin_library.list_assets(root) if root/a['file']==path and a['sha256']==t['expected']]
        require(len(matches)==1,"need a unique matching content pack entry")
        row=matches[0]
        bpy.ops.mesh.primitive_uv_sphere_add()
        obj=bpy.context.object
        obj.data.uv_layers.active.name="Receiver active UV"
        mat=builtin_library.use_asset(row["id"],obj=obj,expected_sha256=t['expected'])
        require(obj.active_material==mat and mat.name==row["material"],"wrong assignment")
        state(mat)
        target=Path(job["folder"])/"receiver.blend"
        require(not target.exists() and "FINISHED" in bpy.ops.wm.save_as_mainfile(
                    filepath=str(target),compress=True,check_existing=True),"save failed")
        return dict(asset=row,file=str(target),sha256=sha(target))
    require('FINISHED' in bpy.ops.wm.open_mainfile(filepath=str(path),load_ui=False,use_scripts=False),"open failed")
    obj,=bpy.context.scene.objects
    m=obj.active_material
    require(m.name==job['asset']['material'] and m.get("surface_builtin_sha256")==job["asset"]["sha256"]
            and not m.library and not any(block.library for block in bpy.data.user_map()),"wrong source")
    r,g=state(m)
    for key,item in r['maps'].items():
        im=m.node_tree.nodes[key].image
        require(im.packed_file and sha256(im.packed_file.data).hexdigest()==item["sha256"],"lost packed map")
    for name in g:
        x=m.node_tree.nodes[CONTROL+name].inputs[1]
        x.default_value=.25
        require(state(m)[1][name]==.25,"edit failed")
        x.default_value=g[name]
    require(state(m)==(r,g),"failed restore")
    return dict(images=len(r['maps']),controls=list(g),material=m.name,uv=obj.data.uv_layers.active.name,
                restored=True,linked=False,embedded_preview=list(m.preview.image_size) if m.preview else None)
