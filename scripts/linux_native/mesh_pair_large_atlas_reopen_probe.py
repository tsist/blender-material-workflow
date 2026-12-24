# SPDX-License-Identifier: GPL-3.0-or-later
"""Read-only check of the final packed receiver against the supplied public low OBJ.

Open in a fresh Blender process using a candidate copy whose //maps directory
does not exist. Read only the low input fixture and producer's bake receipt for
comparison. Never load a source project or use an authoring module.
"""
from array import array
import gc
from hashlib import sha256,file_digest
from io import BytesIO
import json
from pathlib import Path
import struct
import sys
import zlib
import bpy
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parent))
from mesh_pair_large_map_probe import rows

def need(cond,msg):assert cond,msg

def exact_source(raw):
    vertices=[]; uv=[]; faces=[]
    for line in raw.decode('utf-8-sig').splitlines():
        line=line.partition('#')[0].strip()
        if not line:continue
        tokens=line.split();k=tokens[0]
        if k=='v':vertices.append(tuple(float(x) for x in tokens[1:]))
        elif k=='vt':uv.append(tuple(float(x) for x in tokens[1:]))
        elif k=='f':faces.append([tuple(int(i)-1 for i in slot.split('/')) for slot in tokens[1:]])
    return vertices,uv,faces

def linked(a,b):
    need(len(b.links)==1,'Expected one native link')
    link=b.links[0];need(link.from_socket==a and link.to_socket==b and link.is_valid and not link.is_muted,
                         (a.node.name,a.name,b.node.name,b.name))

def file_sha(path):
    with path.open('rb') as f:return file_digest(f,'sha256').hexdigest()

def check_pixels(raw,image,n,channels):
    # Blender's array API may materialize all pixel values for a single
    # slice. Read exactly one float32 image buffer per map, then compare
    # using one decoded PNG row at a time. Never retain both 4K buffers.
    pixels=np.empty(n*n*4,dtype=np.float32)
    image.pixels.foreach_get(pixels)
    pixels=pixels.reshape(n,n,4);largest=0.;seen=0
    for row_i,row in enumerate(rows(BytesIO(raw),n,channels)):
        y=n-1-row_i
        want=row.astype(np.float64)
        actual=pixels[y,:,:3].astype(np.float64)*65535
        error=float(np.max(np.abs(actual-want)))
        need(error<.51,('linear decoded image row differs',image.name,y,error))
        largest=max(largest,error);seen+=n
    need(seen==n*n,'incomplete decoded map')
    del pixels
    return dict(bits=16,channels=channels,largest_decode_error_code=largest,pixels_checked=seen)

def probe(candidate,input_obj,bake_record):
    raw_source=input_obj.read_bytes(); source_sha=sha256(raw_source).hexdigest()
    candidate_sha=file_sha(candidate);rec=json.loads(bake_record.read_bytes())
    need(rec['source']['low']==source_sha and rec['source_candidate_sha256']==candidate_sha and rec['device']=='CPU' and rec['pass_types']==['NORMAL','AO'],'Wrong input/bake contract')
    n=rec['resolution'];scale=n//512
    valid=172032*scale**2;unused=90112*scale**2
    need(rec['schema']=='surface.mesh-pair.rect-islands.bake.v1' and n in (512,4096) and
         rec['coverage']==dict(hit=valid,total=valid,image_total=n*n,unused=unused,unexpected=0),
         'wrong coverage domain or invalid receipt')
    need(bpy.ops.wm.open_mainfile(filepath=str(candidate.resolve()),load_ui=False,use_scripts=False)=={'FINISHED'},'could not open stored low')
    scene=bpy.context.scene
    need(len(scene.objects)==1 and len(bpy.data.objects)==1 and scene.objects[0].type=='MESH','not a single mesh asset')
    low=scene.objects[0]; need(low.name=='low','not the intended low mesh')
    need(all(abs(low.matrix_world[r][c]-(1. if r==c else 0.))<1e-7 for r in range(4) for c in range(4)),'changed low model transform')
    me=low.data; v,uv,f=exact_source(raw_source)
    need(len(me.polygons)==len(f)==rec['low_faces'] and len(me.vertices)==len(v),'changed low topology')
    vals=np.zeros(len(v)*3,dtype=np.float32);me.vertices.foreach_get('co',vals)
    need(np.array_equal(vals.reshape(-1,3),np.asarray(v,dtype=np.float32)),'low vertex positions/order differ')
    need(len(me.uv_layers)==1 and me.uv_layers.active.name=='BakeUV' and me.uv_layers.active.active_render,'wrong UV layout or active render UV')
    orig_uv=np.asarray(uv,dtype=np.float32)
    layer=me.uv_layers.active
    for i,p in enumerate(me.polygons):
        face=f[i]
        need(list(p.vertices)==[q[0] for q in face] and p.use_smooth and p.material_index==0,('changed low polygon',i))
        for idx,(_,ui) in zip(p.loop_indices,face,strict=True):
            need(np.array_equal(np.asarray(layer.uv[idx].vector,dtype=np.float32),orig_uv[ui]),('changed UV',i,idx))
    # Reconstruct the true split UV edge from the input corners, independent
    # of the author's chart layout and Blender's existing seam flags.
    edge_uv={}
    for face in f:
        for a,b in zip(face,face[1:]+face[:1]):
            e=tuple(sorted((a[0],b[0])))
            orient=(a[1],b[1]) if a[0]<b[0] else (b[1],a[1])
            edge_uv.setdefault(e,[]).append(orient)
    seams={e for e,maps in edge_uv.items() if len(maps)==2 and maps[0]!=maps[1]}
    observed_seams={tuple(sorted(e.vertices[:])) for e in me.edges if e.use_seam}
    need(len(seams)==8 and seams==observed_seams and sorted(seams)==[tuple(e) for e in rec['uv_layout']['seam_edges']],
         ('wrong mesh seam flags',seams,observed_seams))
    me.calc_tangents(uvmap='BakeUV')
    need(all(p.bitangent_sign>.99 for p in me.loops),'mirror or degenerate tangent basis');me.free_tangents()
    need(not low.modifiers and len(low.material_slots)==1 and low.material_slots[0].material,'unexpected modifier or material assignments')
    tree=low.material_slots[0].material.node_tree
    shaders=[x for x in tree.nodes if x.bl_idname=='ShaderNodeBsdfPrincipled']
    outs=[x for x in tree.nodes if x.bl_idname=='ShaderNodeOutputMaterial' and x.is_active_output]
    nm=[x for x in tree.nodes if x.bl_idname=='ShaderNodeNormalMap']
    uvnodes=[x for x in tree.nodes if x.bl_idname=='ShaderNodeUVMap']
    need(len(shaders)==len(outs)==len(nm)==len(uvnodes)==1,'wrong receiver graph')
    shader,out,nm,uvn=shaders[0],outs[0],nm[0],uvnodes[0]
    linked(shader.outputs['BSDF'],out.inputs['Surface'])
    need(nm.space=='TANGENT' and nm.convention=='OPENGL' and nm.uv_map==uvn.uv_map=='BakeUV','wrong tangent or +Y convention')
    linked(nm.outputs['Normal'],shader.inputs['Normal'])
    need(abs(nm.inputs['Strength'].default_value-1)<1e-6,'wrong normal strength')
    names={node.name:node for node in tree.nodes if node.bl_idname=='ShaderNodeTexImage'}
    need(set(names)=={'normal','ao'},'wrong map set')
    n=rec['resolution']; result={}
    for k,ch in [('normal',3),('ao',1)]:
        tex=names[k];im=tex.image
        linked(uvn.outputs['UV'],tex.inputs['Vector'])
        need(im and im.source=='FILE' and not im.library and not im.is_dirty
             and len(im.packed_files)==1 and im.colorspace_settings.name=='Non-Color','missing linear packed map '+k)
        need(im.filepath.startswith('//maps/') and not Path(bpy.path.abspath(im.filepath)).exists(),
             'loose image path unexpectedly available')
        raw=bytes(im.packed_file.data);digest=sha256(raw).hexdigest()
        need(digest==rec['maps'][k+'.png'],'mismatched actual packed map '+k)
        result[k]=check_pixels(raw,im,n,ch)
        del raw
        im.buffers_free()
        gc.collect()
    linked(names['normal'].outputs['Color'],nm.inputs['Color'])
    need(not any(s.is_linked for s in names['ao'].outputs),'AO should remain a separate data map, not modify Base Color')
    need(file_sha(candidate)==candidate_sha and file_sha(input_obj)==source_sha,'source or candidate was modified')
    return dict(vertices=len(v),faces=len(f),uv_corners=sum(map(len,f)),actual_uv_seam_edges=sorted(seams),exact_input_geometry_uv=True,
                normal_uv_linked=True,normal_convention='OPENGL +Y',ao_independent=True,
                packed_maps=result,no_loose_dependency=True,source_and_candidate_unchanged=True)

if __name__=='__main__':
    args=sys.argv[sys.argv.index('--')+1:]; need(len(args)==3,'candidate.blend low.obj bake.json')
    need(bpy.app.background and bpy.app.version==(5,3,0) and bpy.app.build_hash==b'02f0899d78e3'
         and not bpy.app.online_access and not bpy.context.preferences.filepaths.use_scripts_auto_execute,
         'not the fixed offline Blender')
    print('NONAUTHOR_LARGE_RECT_ATLAS_REOPEN',json.dumps(probe(*(Path(x) for x in args))))
