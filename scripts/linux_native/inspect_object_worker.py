# SPDX-License-Identifier: GPL-3.0-or-later
"""Read only one named mesh and its referenced shader graphs. Never save or fetch images."""
import hashlib,json,math,os,sys
from collections import Counter
from pathlib import Path
sys.dont_write_bytecode=True
import bpy

def need(ok,msg):
    if not ok:raise ValueError(msg)

def scalar(v):
    if type(v) in (bool,str,int):return v
    if type(v) is float:return v if math.isfinite(v) else None
    if hasattr(v,'__len__') and len(v)<=4:
        return [scalar(i) for i in v]
    return None

def packed(im):
    if not im:return None
    rows=[]
    for entry in im.packed_files:
        p=entry.packed_file;need(p.size<=128<<20 and len(rows)<128,'Packed image limit')
        rows.append(dict(path=entry.filepath,bytes=p.size,sha256=hashlib.sha256(p.data).hexdigest()))
    packed_file=(im.source=='FILE' and not im.library and len(rows)==1 and rows[0]['bytes']>0)
    storage=('packed_single_file' if packed_file else 'linked_image_unverified' if im.library else
             'packed_collection_unverified' if rows else 'generated' if im.source=='GENERATED' else
             'external_unverified' if im.source in {'FILE','MOVIE','SEQUENCE','TILED'} else 'runtime')
    return dict(name=im.name,source=im.source,colorspace=im.colorspace_settings.name,alpha_mode=im.alpha_mode,
                path=im.filepath,storage=storage,packed_entries=rows,linked_library=im.library.filepath if im.library else None)

def material(mat,ob,idx,uvs,active):
    graphs={};imgs={};issues=[];walked=set();markers=[]
    def warn(kind,graph,node,**extra):issues.append(dict(kind=kind,graph=graph,node=node,**extra))
    def graph(tree,ident,depth):
        need(depth<16 and len(graphs)<128 and sum(len(g['nodes']) for g in graphs.values())+len(tree.nodes)<=4096,'Graph limit')
        if ident in graphs:return
        g=graphs[ident]={'nodes':[],'links':[]}
        ins={}
        for l in tree.links:
            g['links'].append(dict(source=[l.from_node.name,l.from_socket.identifier],target=[l.to_node.name,l.to_socket.identifier],
                                   valid=l.is_valid,muted=l.is_muted))
            if l.is_valid and not l.is_muted:ins.setdefault(l.to_node.name,set()).add(l.from_node.name)
        g['links'].sort(key=lambda x:(x['source'],x['target']))
        # Structural reachability *within this tree*. Group-output sockets are not all necessarily used by its parent.
        stack=[n.name for n in tree.nodes if n.type in {'OUTPUT_MATERIAL','GROUP_OUTPUT'} and n.is_active_output];reachable=set()
        while stack:
            k=stack.pop()
            if k not in reachable:reachable.add(k);stack.extend(ins.get(k,()))
        for n in sorted(tree.nodes,key=lambda t:t.name):
            row=dict(name=n.name,type=n.bl_idname,muted=n.mute,reaches_local_output=n.name in reachable)
            if n.type in {'OUTPUT_MATERIAL','GROUP_OUTPUT'}:row['active_output']=n.is_active_output
            if n.type in {'UVMAP','NORMAL_MAP'}:
                u=n.uv_map or active;row.update(uv=u,uv_origin='named' if n.uv_map else 'active_render')
                if u not in uvs:warn('missing_uv',ident,n.name,uv=u)
            if n.type=='NORMAL_MAP':row.update(space=n.space,convention=n.convention)
            if n.type in {'TEX_IMAGE','TEX_ENVIRONMENT'}:
                im=n.image;row['image']=None if not im else [im.name,im.library.filepath if im.library else None]
                if im:
                    key=(im.name,im.library.filepath if im.library else '')
                    if key not in imgs:imgs[key]=packed(im)
                    if imgs[key]['storage'] not in {'packed_single_file','generated'}:warn('external_image_not_checked',ident,n.name,image=im.name)
                    if n.name not in reachable:warn('no_path_to_local_output',ident,n.name)
                    if n.type=='TEX_IMAGE' and not n.inputs['Vector'].is_linked:row['implicit_uv']=active
                    # Classify semantically unambiguous direct uses only. No claim about arbitrary shader math.
                    for out in n.outputs:
                        for l in out.links:
                            if l.is_muted or not l.is_valid or out.name!='Color':continue
                            if ((l.to_node.type=='BSDF_PRINCIPLED' and l.to_socket.name in {'Roughness','Metallic'})
                                    or (l.to_node.type=='NORMAL_MAP' and l.to_socket.name=='Color')) and not im.colorspace_settings.is_data:
                                warn('color_space_on_data_input',ident,n.name,destination=[l.to_node.name,l.to_socket.identifier],colorspace=im.colorspace_settings.name)
                else:warn('empty_image_node',ident,n.name)
            if n.type in {'SCRIPT','TEX_IES'}:
                row['resource_mode']=n.mode
                if n.mode=='EXTERNAL':
                    row['path']=n.filepath;warn('external_node_not_checked',ident,n.name)
            if n.type=='BSDF_PRINCIPLED':
                row['inputs']={}
                for key in ('Base Color','Metallic','Roughness','Normal'):
                    s=n.inputs.get(key)
                    if s:row['inputs'][key]=dict(linked=s.is_linked,fallback=scalar(s.default_value))
            if n.type=='GROUP' and n.node_tree:
                t=n.node_tree;row['group']=dict(name=t.name,library=t.library.filepath if t.library else None)
                if t.library:warn('linked_group_not_traversed',ident,n.name)
                elif t.name not in walked:
                    walked.add(t.name);graph(t,'group:'+t.name,depth+1)
            g['nodes'].append(row)
    if mat.node_tree and not mat.library:graph(mat.node_tree,'material',0)
    for key in ('surface_edit','surface_layers_edit','surface_procedural_edit','surface_procedural_sha256','surface_finish_v1'):
        if key in mat:markers.append(key)
    state={'status':'no_surface_record'}
    if mat.library:state={'status':'linked_material_not_traversed'}
    elif markers:
        if any(w['kind'] in {'external_image_not_checked','linked_group_not_traversed','external_node_not_checked'} for w in issues):
            state={'status':'not_checked_external_dependencies'}
        else:
            try:
                if 'surface_finish_v1' in markers:
                    from surface_workflow.tiling.controls import state as read
                    recipe,values=read(mat);s=dict(kind='tile_finish',channels=sorted(recipe['maps']),multipliers=values)
                elif 'surface_layers_edit' in markers:
                    from surface_workflow.studio import inspect
                    obj=inspect(mat,ob,idx);s={k:obj[k] for k in ('instance_id','revision','issues','geometry_checked','recipe_revision') if k in obj};s['kind']='layers'
                elif 'surface_edit' in markers:
                    from surface_workflow.host import inspect_material
                    obj=inspect_material(mat);s={k:obj[k] for k in ('instance_id','revision','issues') if k in obj};s['kind']='surface'
                else:
                    from surface_workflow.procedural.record import observe
                    data,geo,changes=observe(ob,idx,mat,allow_transform=True,allow_strength=True)
                    s=dict(kind='procedural',instance_id=data['instance_id'],refresh_required=geo!=data['binding'],changes=changes)
                state={'status':'issues' if s.get('issues') else 'verified_native_record','detail':s}
            except Exception as ex:state={'status':'invalid_native_record','reason':str(ex)[:512]}
    return dict(name=mat.name,shader_graph_present=bool(mat.node_tree),linked_library=mat.library.filepath if mat.library else None,
                users=mat.users,graphs=graphs,images=[v for _,v in sorted(imgs.items())],issues=issues,
                declared_surface_records=markers,native_surface=state)

def main():
    sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'tools'))
    d,name=sys.argv[sys.argv.index('--')+1:];d=Path(d)
    need(bpy.app.version==(5,3,0) and bpy.app.build_hash==b'02f0899d78e3','Expected fixed Blender 5.3.0 build')
    need(bpy.app.background and not bpy.app.online_access and not bpy.context.preferences.filepaths.use_scripts_auto_execute,'Expected offline background process with autoexec disabled')
    need(bpy.ops.wm.open_mainfile(filepath=str(d/'input.blend'),load_ui=False,use_scripts=False)=={'FINISHED'},'Could not open snapshot')
    ob=bpy.context.scene.objects.get(name);need(ob and ob.type=='MESH' and not ob.library and not ob.data.library,'Expected a local named scene mesh')
    m=ob.data;need(len(ob.material_slots)<=256 and len(m.polygons)<=4000000,'Mesh inspection limit')
    uvs=[dict(name=u.name,active=u.active,active_render=u.active_render) for u in m.uv_layers];active=next((u['name'] for u in uvs if u['active_render']),None)
    indices=Counter(p.material_index for p in m.polygons);slots=[]
    for i,s in enumerate(ob.material_slots):
        slots.append(dict(index=i,link=s.link,assigned_faces=indices[i],material=material(s.material,ob,i,{v['name'] for v in uvs},active) if s.material else None))
    result=dict(pid=os.getpid(),blender='5.3.0',scene=bpy.context.scene.name,object=name,mesh=m.name,
                geometry={'vertices':len(m.vertices),'faces':len(m.polygons),'mesh_users':m.users},
                uv_layers=uvs,slots=slots,unassigned_faces=sum(v for k,v in indices.items() if k>=len(slots)))
    text=json.dumps(result,sort_keys=True,ensure_ascii=False,allow_nan=False);need(len(text.encode())<=16<<20,'Inspection too large')
    (d/'read.json').write_text(text,'utf8')
if __name__=='__main__':main()
