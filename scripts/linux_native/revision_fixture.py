# SPDX-License-Identifier: GPL-3.0-or-later
"""Build three self-authored real scenes: identical white meshes, two material versions and one drift case."""
import bpy,hashlib,json,sys
from pathlib import Path
d=Path(sys.argv[sys.argv.index('--')+1]);uvname='AtlasUV'
def build(tag,changed=False):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    for i,name in enumerate(('Facade Panel','Sill Panel')):
        mesh=bpy.data.meshes.new(name+' Mesh');mesh.from_pydata([(-.5,-.2,0),(.5,-.2,0),(.5,.2,0),(-.5,.2,0)],[],[(0,1,2,3)])
        mesh.update();ob=bpy.data.objects.new(name,mesh);bpy.context.scene.collection.objects.link(ob);ob.location=(i*1.25,0,0)
        uv=mesh.uv_layers.new(name=uvname)
        for j,v in enumerate(((0,0),(1,0),(1,1),(0,1))):uv.uv[j].vector=v
        mat=bpy.data.materials.new(name+' Coating');mesh.materials.append(mat);mat.use_nodes=True
        if tag!='white':
            tree=mat.node_tree;bs=next(n for n in tree.nodes if n.type=='BSDF_PRINCIPLED');u=tree.nodes.new('ShaderNodeUVMap');u.uv_map=uvname
            for role,slot in [('base_color','Base Color'),('roughness','Roughness'),('metallic','Metallic')]:
                image_path=d/('after' if changed or tag=='drift' else 'before')/('t%03d_%s.png'%(i,role))
                im=bpy.data.images.load(str(image_path),check_existing=False);im.name='%s %s'%(name,role)
                im.colorspace_settings.name='sRGB' if role=='base_color' else 'Non-Color';im.pack()
                tex=tree.nodes.new('ShaderNodeTexImage');tex.name=role;tex.image=im
                tree.links.new(u.outputs['UV'],tex.inputs['Vector']);tree.links.new(tex.outputs['Color'],bs.inputs[slot])
                assert hashlib.sha256(im.packed_file.data).digest()==hashlib.sha256(image_path.read_bytes()).digest()
        if tag=='drift' and i==0:mesh.vertices[1].co.y+=.0125
    bpy.context.preferences.filepaths.save_version=0
    assert bpy.ops.wm.save_as_mainfile(filepath=str(d/(tag+'.blend')),compress=True)=={'FINISHED'}
for k in ('white','before','after','drift'):build(k,k in ('after','drift'))

