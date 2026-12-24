# SPDX-License-Identifier: GPL-3.0-or-later
"""Only local static, directly inspectable native Principled/image shaders. Never resave artist file."""
import hashlib,json,math,os,sys
sys.dont_write_bytecode=True
from pathlib import Path
import bpy
def need(o,s):
    if not o:raise ValueError(s)
def sha(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def encode(o):return json.dumps(o,allow_nan=False,ensure_ascii=False,sort_keys=True).encode()
def values(v):
    if isinstance(v,(str,bool,int,float)):return v
    if hasattr(v,'__len__') and len(v)<=4:return list(v)
    raise ValueError('Unsupported socket value')
TYPES={'TEX_IMAGE','UVMAP','NORMAL_MAP','BSDF_PRINCIPLED','OUTPUT_MATERIAL'}
def capture(m,dir=None):
    need(m and not m.library and m.node_tree and not m.animation_data and not m.node_tree.animation_data,'Local static shader required')
    tr=m.node_tree;need(not list(m.keys()) and not list(tr.keys()),'User metadata or editor records are outside basic native exchange')
    need(2<=len(tr.nodes)<=64 and all(n.type in TYPES and not n.mute and not list(n.keys()) for n in tr.nodes),'Only direct static native PBR nodes')
    need(sum(n.type=='BSDF_PRINCIPLED' for n in tr.nodes)==1 and sum(n.type=='OUTPUT_MATERIAL' for n in tr.nodes)==1,'Expected one Principled surface')
    out=next(n for n in tr.nodes if n.type=='OUTPUT_MATERIAL');pr=next(n for n in tr.nodes if n.type=='BSDF_PRINCIPLED')
    need(out.is_active_output and len(out.inputs['Surface'].links)==1 and out.inputs['Surface'].links[0].from_node==pr,'Principled must drive active output')
    links=[]
    for l in tr.links:
        need(l.is_valid and not l.is_muted,'Unsupported inactive shader link')
        links.append([l.from_node.name,l.from_socket.identifier,l.to_node.name,l.to_socket.identifier])
    visited=set();todo=[out]
    while todo:
        n=todo.pop()
        if n.name in visited:continue
        visited.add(n.name)
        for s in n.inputs:todo.extend(l.from_node for l in s.links)
    need(len(visited)==len(tr.nodes),'All exported nodes must participate in the shader')
    items=[];images={};uv=set()
    for n in sorted(tr.nodes,key=lambda n:n.name):
        r={'name':n.name,'type':n.type,'inputs':{}}
        if n.type=='UVMAP':
            need(n.uv_map and not n.from_instancer,'Explicit non-instanced UV required');uv.add(n.uv_map);r['uv']=n.uv_map
        for s in n.inputs:
            if not s.is_linked and hasattr(s,'default_value'): r['inputs'][s.identifier]=values(s.default_value)
        if n.type=='NORMAL_MAP':
            need(n.space=='TANGENT' and n.convention=='OPENGL' and n.uv_map,'Only named OpenGL tangent UV supported')
            r.update(space=n.space,convention=n.convention,uv=n.uv_map);uv.add(n.uv_map)
        if n.type=='TEX_IMAGE':
            im=n.image;need(im and im.source=='FILE' and not im.library and not im.animation_data and not list(im.keys())
                    and not im.is_dirty and len(im.packed_files)==1,'All texture files must be local, clean and packed singly')
            need(n.projection=='FLAT' and len(n.inputs['Vector'].links)==1 and n.inputs['Vector'].links[0].from_node.type=='UVMAP','Texture must use explicit UV')
            p=im.packed_files[0].packed_file;need(0<p.size<=64<<20,'PNG exceeds 64 MiB')
            raw=p.data;need(raw[:16]==b'\x89PNG\r\n\x1a\n\0\0\0\rIHDR' and raw[24] in (8,16) and raw[-8:-4]==b'IEND','Only actual packed PNG is supported')
            d=hashlib.sha256(raw).hexdigest();r.update(image=im.name,sha256=d,colorspace=im.colorspace_settings.name,alpha_mode=im.alpha_mode,
                    interpolation=n.interpolation,extension=n.extension,projection=n.projection)
            if im.name not in images:
                need(len(images)<16,'Maximum 16 image IDs');key='images/%02d.png'%len(images)
                if dir:
                    (dir/key).write_bytes(raw);im.filepath='//'+key
                images[im.name]={'file':key,'name':im.name,'sha256':d,'bytes':len(raw),'colorspace':im.colorspace_settings.name}
        if n.type in {'BSDF_PRINCIPLED','OUTPUT_MATERIAL'}:
            for k in ('distribution','subsurface_method','target'):
                if hasattr(n,k):r[k]=getattr(n,k)
        items.append(r)
    need(images and uv,'Expected packed textured named-UV surface')
    return {'name':m.name,'nodes':items,'links':sorted(links),'uv':sorted(uv)},list(images.values())
def main():
    mode,root=sys.argv[sys.argv.index('--')+1:];root=Path(root);(root/(mode+'.pid')).write_text(str(os.getpid()))
    need(bpy.app.version==(5,3,0) and bpy.app.build_hash==b'02f0899d78e3' and bpy.app.background and
         not bpy.app.online_access and not bpy.context.preferences.filepaths.use_scripts_auto_execute,'Expected offline official 5.3')
    if mode=='extract':
        spec=json.loads((root/'selection.json').read_bytes())
        need(bpy.ops.wm.open_mainfile(filepath=str(root/'input.blend'),load_ui=False,use_scripts=False)=={'FINISHED'},'Source open failed')
        o=bpy.context.scene.objects.get(spec['object']);i=spec['slot'];need(o and o.type=='MESH' and not o.library and not o.data.library and i<len(o.material_slots),'Named local mesh and slot required')
        m=o.material_slots[i].material;need(m and any(p.material_index==i for p in o.data.polygons),'Select an assigned nonempty material slot')
        (root/'images').mkdir();g,images=capture(m,root);need(set(g['uv'])<={u.name for u in o.data.uv_layers},'Referenced UV layer absent')
        bpy.data.libraries.write(str(root/'material.blend'),{m},path_remap='NONE',fake_user=True,compress=False)
        man={'schema':'surface.packed-slot-export.v1','object':o.name,'slot':i,'graph':g,'images':images,'material_library_sha256':sha(root/'material.blend')}
        (root/'manifest.json').write_bytes(encode(man));return
    man=json.loads((root/'manifest.json').read_bytes());g=man['graph']
    if mode=='receive':
        bpy.ops.wm.read_factory_settings(use_empty=True)
        with bpy.data.libraries.load(str(root/'material.blend'),link=False) as (f,t):
            need(list(f.materials)==[g['name']] and not f.objects and not f.meshes and not f.texts and not f.actions and not f.libraries,
                 'Library must contain only the selected material and dependencies');t.materials=[g['name']]
        m=t.materials[0];mesh=bpy.data.meshes.new('UV receiver');mesh.from_pydata([(0,0,0),(1,0,0),(1,1,0),(0,1,0)],[],[(0,1,2,3)]);mesh.update()
        o=bpy.data.objects.new('Isolated receiver',mesh);bpy.context.scene.collection.objects.link(o)
        for name in g['uv']:
            u=mesh.uv_layers.new(name=name)
            for i,co in enumerate(((0,0),(1,0),(1,1),(0,1))):u.data[i].uv=co
        mesh.materials.append(m);need(capture(m)==(g,man['images']),'Library lost shader or packed bytes')
        bpy.context.preferences.filepaths.save_version=0;need(bpy.ops.wm.save_as_mainfile(filepath=str(root/'receiver.blend'),relative_remap=False)=={'FINISHED'},'Receiver save failed');return
    need(mode=='reopen' and not (root/'material.blend').exists() and not list((root/'images').iterdir()) and not (root/'input.blend').exists(),'Source independence required')
    need(bpy.ops.wm.open_mainfile(filepath=str(root/'receiver.blend'),load_ui=False,use_scripts=False)=={'FINISHED'},'Receiver open failed')
    o=bpy.data.objects['Isolated receiver'];m=o.data.materials[0];res,ims=capture(m)
    need(res==g and ims==man['images'] and [x.name for x in o.data.uv_layers]==g['uv'],'Actual independently reopened shader differs')
    need(len(bpy.data.objects)==1 and len(bpy.data.materials)==1 and not bpy.data.libraries,'Unexpected scene dependencies')
    for im in bpy.data.images:
        if im.name not in {v['name'] for v in ims}:continue
        need(all(a>0 for a in im.size) and len(im.pixels)>0,'Blender failed to decode packed pixels')
        p=im.pixels[0];need(math.isfinite(p),'Nonfinite decoded image')
    (root/'reopen.json').write_bytes(encode({'graph':res,'images':ims,'receiver_sha256':sha(root/'receiver.blend'),'source_files_absent':True}))
if __name__=='__main__':main()
