# SPDX-License-Identifier: GPL-3.0-or-later
"""Independent actual Blender read-back of the grip donor, original recipient and rebinding.

No Surface module imported. Check original corner history, resulting corner
values, geometry/UV/material-slot protection and actual rebuilt shader.
"""
from array import array
import json,struct,sys
from hashlib import sha256,file_digest
from pathlib import Path
import bpy


def key(p):
    with p.open('rb') as f:return file_digest(f,'sha256').hexdigest()
def f32(v):return struct.unpack('<f',struct.pack('<f',v))[0]
def read(p):return json.loads(p.read_bytes())
def vals(coll,prop,kind,count):
    x=array(kind,[0])*(count*len(coll))
    if x:coll.foreach_get(prop,x)
    return sha256(x.tobytes()).hexdigest()
def geometry(ob):
    m=ob.data;return {'vertices':vals(m.vertices,'co','f',3),'edges':vals(m.edges,'vertices','i',2),'loops':vals(m.loops,'vertex_index','i',1),
      'face_start':vals(m.polygons,'loop_start','i',1),'face_count':vals(m.polygons,'loop_total','i',1),'face_slots':vals(m.polygons,'material_index','i',1),
      'uv':{u.name:{'coords':vals(u.uv,'vector','f',2),'active':u.active,'render':u.active_render} for u in m.uv_layers},
      'seam':tuple(e.use_seam for e in m.edges),'smooth':tuple(p.use_smooth for p in m.polygons),'world':[list(r) for r in ob.matrix_world],
      'protected':{'name':ob.material_slots[0].material.name,'link':ob.material_slots[0].link,'diffuse':list(ob.material_slots[0].material.diffuse_color),
      'faces':[p.index for p in m.polygons if p.material_index==0]},'active':m.uv_layers.active.name}
def open_file(path,name):
    assert bpy.ops.wm.open_mainfile(filepath=str(path),load_ui=False,use_scripts=False)=={'FINISHED'}
    assert not bpy.data.libraries and not any(t.filepath or t.library or t.use_module for t in bpy.data.texts)
    assert all(im.packed_file for im in bpy.data.images if im.source=='FILE')
    obj=bpy.context.scene.objects[name];m=obj.data
    assert len(obj.material_slots)==2 and obj.material_slots[1].link=='DATA' and obj.material_slots[0].material.name=='Protected trim'
    assert set(u.name for u in m.uv_layers)=={'GripUV','GuideUV'} and m.uv_layers.active.name=='GuideUV' and m.uv_layers['GuideUV'].active_render
    return obj

def field(obj,tag):
    attr=obj.data.attributes['grip.'+tag];assert attr.domain==('CORNER' if tag in ('add','erase') else 'FACE') and attr.data_type=='FLOAT'
    if attr.domain=='CORNER':return [tuple(attr.data[i].value for i in p.loop_indices) for p in obj.data.polygons]
    return [it.value for it in attr.data]
def field_values(obj):return {k:field(obj,k) for k in ('add','erase','guard','contact','coverage')}
def event_fields(events,count):
    result={k:[(0.,0.,0.) for _ in range(count)] for k in ('add','erase')}
    for e in events:
        for face in e['faces']:result[e['op']][face['face']]=tuple(f32(v) for v in face['values'])
    return result

def shader(obj,weight_sha,raw_sha,size):
    mat=obj.material_slots[1].material;assert mat and not mat.library
    root=mat.node_tree;stack=root.nodes['stack'];tree=stack.node_tree
    h=root.nodes['shader'].inputs['Roughness'];assert len(h.links)==1 and h.links[0].from_socket==stack.outputs['Roughness']
    tex=tree.nodes['tex:gripWeight'];im=tex.image;assert list(im.size)==size and tex.interpolation=='Closest' and im.colorspace_settings.name=='Non-Color' and im.packed_file
    assert tree.nodes['uv'].uv_map=='GripUV' and tex.inputs['Vector'].links[0].from_node==tree.nodes['uv']
    assert sha256(bytes(im.packed_file.data)).hexdigest()==weight_sha
    data=bytes(round(x*255) for x in im.pixels[::4]);assert len(data)==size[0]*size[1] and sha256(data).hexdigest()==raw_sha
    # The actual wired editable shader's roughness amounts, not only a JSON report.
    base=tree.nodes['src:base.roughness'].outputs[0].default_value;value=tree.nodes['src:grip.roughness'].outputs[0].default_value
    assert abs(base-.58)<1e-6 and abs(value-.21)<1e-6
    text=mat['surface_studio_edit'];record=json.loads(text.as_string());assert not text.filepath and not text.use_module
    fam=record['family'];assert fam['strength']==.75 and fam['falloff']==0. and fam['roughness']==.21
    assert record['weight']==weight_sha and record['map_hashes']['weight']==raw_sha
    assert fam['record']['mask']['mode']=='linked' and fam['record']['material']['mode']=='linked'
    return {'roughness_value':value,'roughness_base':base,'packed_png_sha256':weight_sha,'actual_r8_pixels_sha256':raw_sha,
        'family':fam['record'],'instance':fam['record']['instance_id']}

def probe(root):
    prior=root/'prior-evidence';source=read(prior/'donor-snapshot/snapshot.json');mapped=read(prior/'mapped/proof.json');report=read(root/'report.json');inp=read(root/'inputs.json')
    files=[prior/'source/donor-final/donor.blend',prior/'source/target.blend',root/'independent/recipient.blend'];hashes=[key(p) for p in files]
    assert hashes==[inp['donor']['sha256'],inp['target']['sha256'],report['candidate_sha256']]
    donor=open_file(files[0],'Donor panel');assert len(donor.data.polygons)==13 and sum(p.material_index==1 for p in donor.data.polygons)==12
    source_fields=field_values(donor);j=json.loads(donor['surface_corner_events'].as_string());assert j['events']==source['journal']['events'] and len(j['events'])==3
    check=event_fields(j['events'],13);assert all(source_fields[k]==check[k] for k in check)
    ds=source['grip']['maps']['weight'];s=shader(donor,ds['sha256'],ds['raw_sha256'],[64,64])
    blank=open_file(files[1],'Recipient panel');before=geometry(blank);old=field_values(blank);assert len(blank.data.polygons)==37 and sum(p.material_index==1 for p in blank.data.polygons)==36
    assert not blank.material_slots[1].material and 'surface_corner_events' not in blank and not any(v for k in ('add','erase') for x in old[k] for v in x)
    recipient=open_file(files[2],'Recipient panel');new=field_values(recipient);after=geometry(recipient);assert before==after
    assert all(old[k]==new[k] for k in ('contact','guard','coverage'));log=json.loads(recipient['surface_corner_events'].as_string());assert log['events']==mapped['events']
    want=event_fields(log['events'],37);assert all(want[k]==new[k] for k in want)
    r=report['seven']['weight'];ns=shader(recipient,r['sha256'],r['raw_sha256'],[96,64])
    assert ns['family']['mask']==s['family']['mask'] and ns['family']['material']==s['family']['material'] and ns['instance']!=s['instance']
    assert hashes==[key(p) for p in files]
    return {'actual_source_12_and_final_36_triangles':True,'all_corner_fields_replayed_and_stored':True,'both_uv_layers_and_active_guide_preserved':True,
        'actual_protected_slot_mesh_and_coverage_unchanged':True,'actual_graph_weight_data_verified':True,'pins_and_linked_revisions_preserved':True,'separate_instance':True,
        'source_shader':{k:v for k,v in s.items() if k!='family'},'recipient_shader':{k:v for k,v in ns.items() if k!='family'}}

if __name__=='__main__':
    assert bpy.app.background and bpy.app.version==(5,3,0) and bpy.app.build_hash==b'02f0899d78e3' and not bpy.app.online_access and not bpy.context.preferences.filepaths.use_scripts_auto_execute
    print('NONAUTHOR_GRIP_REBIND_ACTUAL_PROJECTS',json.dumps(probe(Path(sys.argv[sys.argv.index('--')+1]))))
