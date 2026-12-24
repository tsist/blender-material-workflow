# SPDX-License-Identifier: GPL-3.0-or-later
"""Independent read-only mesh, UV, material and packed-PNG checks for the disposable two-object Compose test fixture."""
import bpy, sys, json, hashlib
from array import array
from pathlib import Path
def digestraw(values):
    return hashlib.sha256(values).hexdigest()
def serial(coll, prop, dtype, n):
    a=array(dtype,[0])*(n*len(coll))
    coll.foreach_get(prop,a)
    return digestraw(a.tobytes())
def actual(f):
    assert bpy.ops.wm.open_mainfile(filepath=str(f),load_ui=False,use_scripts=False)=={'FINISHED'}
    out={}
    for o in bpy.context.scene.objects:
        if o.type!='MESH':continue
        m=o.data
        out[o.name]={'world':list(v for row in o.matrix_world for v in row),'mesh':m.name,
                     'verts':serial(m.vertices,'co','f',3),'edges':serial(m.edges,'vertices','i',2),
                     'corners':serial(m.loops,'vertex_index','i',1),'poly0':serial(m.polygons,'loop_start','i',1),
                     'sides':serial(m.polygons,'loop_total','i',1),'assigned':serial(m.polygons,'material_index','i',1),
                     'uv':{u.name:serial(u.uv,'vector','f',2) for u in m.uv_layers},
                     'slots':[(s.link,s.material.name if s.material else None) for s in o.material_slots]}
    return out
def rsum(f):
    with Path(f).open('rb') as fh: return hashlib.file_digest(fh,'sha256').hexdigest()
args=sys.argv[sys.argv.index('--')+1:]
base,candidate,row=map(Path,args[:3])
state=json.loads(row.read_bytes())
assert bpy.app.background and bpy.app.version==(5,3,0) and bpy.app.build_hash==b'02f0899d78e3' and not bpy.app.online_access and not bpy.context.preferences.filepaths.use_scripts_auto_execute
base_sha, cand_sha=rsum(base),rsum(candidate)
assert base_sha!=cand_sha and base_sha==state['base']['request']['expected_sha256']
def embedded():
    im=bpy.data.images['Embedded fixture'];assert im.source=='FILE' and len(im.packed_files)==1 and im.packed_file.size>0
    return digestraw(bytes(im.packed_file.data))
base_obs=actual(base); source_image=embedded()
cand_obs=actual(candidate); assert embedded()==source_image
assert set(base_obs)==set(cand_obs)=={'Review Sphere','Unrelated Cube'}
for k in base_obs:
    a,b=dict(base_obs[k]),dict(cand_obs[k])
    if k=='Review Sphere':
        sa,sb=a.pop('slots'),b.pop('slots')
        assert not sa and sb==[('DATA','Review Paint')],(sa,sb)
    assert a==b,(k,a,b)
assert cand_obs['Unrelated Cube']['slots']==[('DATA','Untouched Material')]
mat=bpy.data.materials['Review Paint'];assert len(mat.node_tree.nodes)>2
nodecount=len(mat.node_tree.nodes);stack=next(n for n in mat.node_tree.nodes if n.get('sl_key')=='stack')
auth=json.loads(mat['surface_studio_edit'].as_string()); layer=json.loads(mat['surface_layers_edit'].as_string())
assert len(stack.node_tree.nodes)>2 and bool(layer)
assert auth['base']['uv']=='CoatingUV' and any(n.type=='OUTPUT_MATERIAL' for n in mat.node_tree.nodes)
assert any(l.to_node.type=='OUTPUT_MATERIAL' and l.to_socket.name=='Surface' for l in mat.node_tree.links)
assert rsum(base)==base_sha and rsum(candidate)==cand_sha
assert state['phase']=='accepted'
receipt=json.loads((row.parent/state['receipt_file']).read_bytes())
assert receipt['candidate_sha256']==cand_sha and state['head']['sha256']==cand_sha
print('NONAUTHOR_PROJECT_QA',json.dumps(dict(build=str(bpy.app.version),objects=sorted(cand_obs),geometry_and_uv_same=True,source_unchanged=True,candidate_unchanged=True,original_packed_png_identical=True,original_material='Untouched Material',new_material=mat.name,candidate_nodes=nodecount,layer_nodes=len(stack.node_tree.nodes),uv=auth['base']['uv'],accepted_generation=state['head']['generation'])))
