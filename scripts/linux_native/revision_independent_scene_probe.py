# SPDX-License-Identifier: GPL-3.0-or-later
"""Independently reopen a known two-surface white and two packed authored blends.

Compare actual geometry/UV/placements with all files read-only. Each authored
channel must contain the actual original manifest PNG bytes and connect to the
real Principled BSDF using the expected UV and color space. No Surface helpers.
"""
import argparse
from array import array
from hashlib import sha256
import json
from pathlib import Path
import sys
import bpy

HERE=Path(__file__).resolve().parent;sys.path.insert(0,str(HERE));sys.dont_write_bytecode=True
from revision_independent_map_probe import load,key,png,expected_delta

def vals(seq,field,code,count):
    items=array(code,[0])*(count*len(seq))
    if items:seq.foreach_get(field,items)
    return sha256(items.tobytes()).hexdigest()

def mesh(ob):
    m=ob.data
    return {'geometry':{'vertices':vals(m.vertices,'co','f',3),'edges':vals(m.edges,'vertices','i',2),
        'loops':vals(m.loops,'vertex_index','i',1),'face_start':vals(m.polygons,'loop_start','i',1),
        'face_count':vals(m.polygons,'loop_total','i',1),'face_slots':vals(m.polygons,'material_index','i',1),
        'seam':list(e.use_seam for e in m.edges),'smooth':list(f.use_smooth for f in m.polygons)},
        'uv':{u.name:dict(active=u.active,render=u.active_render,coords=vals(u.uv,'vector','f',2)) for u in m.uv_layers},
        'name':m.name,'world':[list(r) for r in ob.matrix_world],
        'face_count':len(m.polygons),'slot_faces':sum(f.material_index==0 for f in m.polygons)}

def upstream(socket):
    assert len(socket.links)==1,socket.name
    l=socket.links[0];assert l.is_valid and not l.is_muted
    return l.from_node,l.from_socket

def decode_map(node,role,manifest,target):
    assert node.bl_idname=='ShaderNodeTexImage' and not node.mute,node.name
    im=node.image;assert im and im.source=='FILE' and len(im.packed_files)==1 and im.packed_file and tuple(im.size)==(64,64),role
    original=manifest.parent/target['maps'][role]['path'];encoded=bytes(im.packed_file.data)
    assert sha256(encoded).hexdigest()==key(original)==target['maps'][role]['sha256'],(target['object'],role,'packed PNG differs')
    assert im.colorspace_settings.name==('sRGB' if role=='base_color' else 'Non-Color'),(role,im.colorspace_settings.name)
    vec=node.inputs['Vector']
    if vec.is_linked:
        source,out=upstream(vec)
        assert (source.bl_idname=='ShaderNodeUVMap' and source.uv_map=='AtlasUV') or (source.bl_idname=='ShaderNodeTexCoord' and out.name=='UV'),(source.bl_idname,out.name)
    # The known fixture has exactly one stored UV, hence default image UV is unambiguous.
    # Independently compare actual Blender pixel values for non-color roughness and metallic.
    witnesses={}
    if role!='base_color':
        data=png(original)[4];pix=array('f',[0])*(64*64*4);im.pixels.foreach_get(pix)
        for x,y in [(0,0),(4,6),(11,10),(12,10),(19,21),(22,18),(23,20),(43,45),(63,63)]:
            want=data[y][x]/65535;got=pix[(y*64+x)*4];assert abs(got-want)<.0002,(role,x,y,got,want)
            witnesses[f'{x},{y}']=got
    return {'packed_sha256':sha256(encoded).hexdigest(),'color_space':im.colorspace_settings.name,'texture_data_pixels':witnesses}

def check_mat(obj,manifest,target):
    assert len(obj.material_slots)>0 and obj.data.uv_layers.active.name=='AtlasUV' and len(obj.data.uv_layers)==1
    mat=obj.material_slots[0].material;assert mat and not mat.library and mat.node_tree
    t=mat.node_tree;out=[n for n in t.nodes if n.bl_idname=='ShaderNodeOutputMaterial' and n.is_active_output];assert len(out)==1
    bsdf,bsdf_socket=upstream(out[0].inputs['Surface']);assert bsdf.bl_idname=='ShaderNodeBsdfPrincipled' and bsdf_socket.name=='BSDF'
    maps={}
    for role,dest in [('base_color','Base Color'),('roughness','Roughness'),('metallic','Metallic')]:
        node,output=upstream(bsdf.inputs[dest]);assert output.name=='Color',role
        maps[role]=decode_map(node,role,manifest,target)
    return maps

def read(p,manifest=None):
    assert bpy.ops.wm.open_mainfile(filepath=str(p),load_ui=False,use_scripts=False)=={'FINISHED'}
    assert not bpy.data.libraries and not bpy.data.actions and not bpy.data.texts
    names={o.name for o in bpy.context.scene.objects if o.type=='MESH'};assert names=={'Facade Panel','Sill Panel'}
    geometry={};actual={}
    targets=load(manifest)[1] if manifest else None
    for name in sorted(names):
        ob=bpy.context.scene.objects[name];assert not ob.modifiers and not ob.constraints and not ob.library and not ob.data.shape_keys
        assert ob.data.uv_layers.active.name=='AtlasUV' and len(ob.data.uv_layers)==1
        geometry[name]=mesh(ob)
        if targets:actual[name]=check_mat(ob,manifest,targets[(name,0)])
    return geometry,actual

def probe(white,author_before,author_after,before,after):
    files=[white,author_before,author_after,before,after];hashes=[key(p) for p in files]
    base,_=read(white);old,a=read(author_before,before);new,b=read(author_after,after)
    assert base==old==new and hashes==[key(p) for p in files], 'Original white or author geometry/UV or bytes changed'
    # Actual Blender pixels must reproduce the signed change in the expected 2D positions.
    for name in a:
        for role in a[name]:
            x,y=a[name][role],b[name][role]
            if (name,role)==('Facade Panel','roughness'):
                assert x['packed_sha256']!=y['packed_sha256']
                for loc,first in x['texture_data_pixels'].items():
                    u,v=map(int,loc.split(','));assert abs(y['texture_data_pixels'][loc]-first-expected_delta(u,v)/65535)<.0004
            else:assert x==y
    return {'three_files_read_only':True,'actual_geometry_uv_faces_same':True,'targets':[{"name":name,"vertices_edge_face_hashes":g['geometry'],"uv":g['uv'],"assigned_face_count":g['slot_faces']} for name,g in base.items()],
        'all_actual_shader_channels_match_manifest':True,'actual_Blender_data_image_texels':{'before':a,'after':b}}

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    for x in ('white','author-before','author-after','before','after'):p.add_argument('--'+x,required=True,type=Path)
    args=p.parse_args(sys.argv[sys.argv.index('--')+1:])
    assert bpy.app.background and bpy.app.version==(5,3,0) and bpy.app.build_hash==b'02f0899d78e3'
    assert not bpy.app.online_access and not bpy.context.preferences.filepaths.use_scripts_auto_execute
    print('NONAUTHOR_REVISION_PROJECTS',json.dumps(probe(**vars(args))))
