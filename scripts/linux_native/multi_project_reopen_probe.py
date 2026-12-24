# SPDX-License-Identifier: GPL-3.0-or-later
"""Independent checks on the public multi-object Compose source/partial/final files.

No plugin helper is used. Inspect actual geometry, UVs, object assignments,
old packed image bytes and both editable shader graphs in one fresh read-only
Blender process. The public test has two distinct empty target meshes and an
unrelated protected mesh.
"""
import argparse
from array import array
from hashlib import file_digest,sha256
import json
from pathlib import Path
import sys
import bpy

def key(p):
    with p.open('rb') as f:return file_digest(f,'sha256').hexdigest()

def values(coll,prop,kind,n):
    a=array(kind,[0])*(n*len(coll))
    if a:coll.foreach_get(prop,a)
    return sha256(a.tobytes()).hexdigest()

def signature(obj):
    m=obj.data
    return dict(mesh=m.name,world=[list(row) for row in obj.matrix_world],
                vertices=values(m.vertices,'co','f',3),
                edges=values(m.edges,'vertices','i',2),
                seam=sha256(bytes(int(e.use_seam) for e in m.edges)).hexdigest(),
                loop=values(m.loops,'vertex_index','i',1),
                poly=values(m.polygons,'loop_start','i',1),
                sides=values(m.polygons,'loop_total','i',1),
                assigned=values(m.polygons,'material_index','i',1),
                smooth=sha256(bytes(int(f.use_smooth) for f in m.polygons)).hexdigest(),
                uv={u.name:dict(coords=values(u.uv,'vector','f',2),active=u.active,render=u.active_render) for u in m.uv_layers},
                slots=[(s.link,s.material.name if s.material else None) for s in obj.material_slots])

def wire(a,b):
    assert len(b.links)==1 and b.links[0].from_socket==a and b.links[0].is_valid and not b.links[0].is_muted

def material_state(mat):
    state=dict(name=mat.name,asset=bool(mat.asset_data),diffuse=list(mat.diffuse_color),use_fake_user=mat.use_fake_user,
               metallic=mat.metallic,roughness=mat.roughness)
    if mat.node_tree:
        t=mat.node_tree;state['nodes']=[(n.name,n.bl_idname,n.mute) for n in sorted(t.nodes,key=lambda n:n.name)]
        state['links']=sorted((l.from_node.name,l.from_socket.identifier,l.to_node.name,l.to_socket.identifier,l.is_muted) for l in t.links)
    return state

def actual_material(name,obj,slot,expected_color):
    mat=obj.material_slots[slot].material;assert mat.name==name and not mat.library
    t=mat.node_tree
    group=next(n for n in t.nodes if n.get('sl_key')=='stack');shader=next(n for n in t.nodes if n.get('sl_key')=='shader')
    output=next(n for n in t.nodes if n.get('sl_key')=='output');assert output.is_active_output
    wire(shader.outputs['BSDF'],output.inputs['Surface'])
    wire(group.outputs['Base Color'],shader.inputs['Base Color'])
    wire(group.outputs['Roughness'],shader.inputs['Roughness'])
    state=json.loads(mat['surface_studio_edit'].as_string());spec=state['base']
    assert spec['uv'] in obj.data.uv_layers and len(spec['layers'])==1
    inner=group.node_tree;uv=next(n for n in inner.nodes if n.get('sl_key')=='uv');assert uv.uv_map==spec['uv']
    n=next(n for n in inner.nodes if n.get('sl_key')=='src:base.base_color')
    assert n.bl_idname=='ShaderNodeRGB'
    for x,y in zip(n.outputs[0].default_value[:3],expected_color):assert abs(x-y)<1e-6
    editor=mat['surface_layers_edit'];assert editor and not editor.use_module and editor.as_string()
    return dict(name=mat.name,explicit_uv=uv.uv_map,editable_graph=True,actual_color_linear=list(n.outputs[0].default_value[:3]),native_layer_nodes=len(inner.nodes))

def read(path,first,second,stage):
    assert bpy.ops.wm.open_mainfile(filepath=str(path),load_ui=False,use_scripts=False)=={'FINISHED'}
    scene=bpy.context.scene
    objs={o.name:signature(o) for o in scene.objects if o.type=='MESH'}
    assert first[0] in objs and second[0] in objs and len(objs)>=3
    images={}
    for im in bpy.data.images:
        if im.source not in ('FILE',):continue
        assert im.packed_file and len(im.packed_files)==1 and im.packed_file.size>0
        images[im.name]=(sha256(bytes(im.packed_file.data)).hexdigest(),im.colorspace_settings.name,im.filepath)
    assert images,'Expected protected packed test image'
    seen=[]
    if stage>=1:seen.append(actual_material(first[1],scene.objects[first[0]],0,first[2]))
    if stage>=2:seen.append(actual_material(second[1],scene.objects[second[0]],0,second[2]))
    mats={m.name:material_state(m) for m in bpy.data.materials if m.name not in (first[1],second[1])}
    return dict(objects=objs,packed=images,old_materials=mats,actual_layers=seen,scene_objects=sorted(scene.objects.keys()))

def probe(source,partial,final,first,second):
    paths=[source,partial,final];before=[key(p) for p in paths]
    assert len(set(before))==3
    data=[read(p,first,second,i) for i,p in enumerate(paths)]
    initial=data[0]
    for stage,x in enumerate(data[1:],1):
        assert x['packed']==initial['packed'] and x['old_materials']==initial['old_materials'] and x['scene_objects']==initial['scene_objects']
        assert x['objects'].keys()==initial['objects'].keys()
        for name,old in initial['objects'].items():
            base=dict(old);current=dict(x['objects'][name]);a=base.pop('slots');b=current.pop('slots')
            assert base==current,(name,'geometry/UV/placement changed')
            if name==first[0] or (stage==2 and name==second[0]):
                expected=first[1] if name==first[0] else second[1]
                assert (not a or a==[('DATA',None)]) and b==[('DATA',expected)],(name,a,b)
            else:assert a==b,(name,a,b)
    assert [key(p) for p in paths]==before
    return dict(protected_source=True,verified_intermediate_unchanged=True,final_unchanged=True,
                object_count=len(initial['objects']),both_actual_materials=data[2]['actual_layers'],
                same_geometry_uv_and_transforms=True,old_materials_and_images_unchanged=True,
                first_stage_correct_objects=True,source_partial_final_distinct=True)

if __name__=='__main__':
    p=argparse.ArgumentParser()
    for arg in ('source','partial','final'):p.add_argument(arg,type=Path)
    p.add_argument('--first-object',default='Review Sphere');p.add_argument('--first-material',default='Blue Coat')
    p.add_argument('--second-object',default='Unrelated Cube');p.add_argument('--second-material',default='Red Coat')
    p.add_argument('--first-color',nargs=3,type=float,default=[.04,.18,.5]);p.add_argument('--second-color',nargs=3,type=float,default=[.6,.01,.01])
    q=p.parse_args(sys.argv[sys.argv.index('--')+1:])
    assert bpy.app.background and bpy.app.version==(5,3,0) and bpy.app.build_hash==b'02f0899d78e3'
    assert not bpy.app.online_access and not bpy.context.preferences.filepaths.use_scripts_auto_execute
    result=probe(q.source,q.partial,q.final,(q.first_object,q.first_material,q.first_color),(q.second_object,q.second_material,q.second_color))
    print('NONAUTHOR_MULTI_PROJECT_REOPEN',json.dumps(result))
