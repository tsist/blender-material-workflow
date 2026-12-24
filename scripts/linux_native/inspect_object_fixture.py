# SPDX-License-Identifier: GPL-3.0-or-later
"""Public self-built input: three slots, packed and missing images, wrong data colour and UV."""
import bpy,sys,struct,zlib
from pathlib import Path
out=Path(sys.argv[-1]);m=bpy.data.meshes.new('Test metal strip')
m.from_pydata([(x,y,0) for x in range(4) for y in (0,1)],[],[(2*x,2*x+2,2*x+3,2*x+1) for x in range(3)])
m.update();ob=bpy.data.objects.new('Panel specimen',m);bpy.context.scene.collection.objects.link(ob)
m.uv_layers.new(name='PanelUV')
for l in m.loops:
    c=m.vertices[l.vertex_index].co;m.uv_layers.active.data[l.index].uv=(c.x/3,c.y)
a=bpy.data.materials.new('Coating');a.use_nodes=True;b=bpy.data.materials.new('Diagnostic strip');b.use_nodes=True
m.materials.append(a);m.materials.append(None);m.materials.append(None);ob.material_slots[1].link='OBJECT';ob.material_slots[1].material=b
for p in m.polygons:p.material_index=p.index
def tex(mat,name,pixel,packed=True):
    path=out/(name+'.png')
    def chunk(k,b):return struct.pack('>I',len(b))+k+b+struct.pack('>I',zlib.crc32(k+b))
    w,h=(64,32) if '--clean-export' in sys.argv and name in {'Ochre','Tangent','Satin roughness'} else (4,4)
    gray=(name=='Satin roughness');rows=[]
    for y in range(h):
        row=bytearray([0])
        for x in range(w):
            if gray:row.extend((4000+700*x+127*y).to_bytes(2,'big'))
            elif (w,h)==(64,32):
                row.extend(((x*3+11)%256,(y*7+31)%256,(x+y+73)%256) if name=='Ochre'
                           else (118+x%19,111+y%28,254))
            else:row.extend(pixel)
        rows.append(row)
    path.write_bytes(b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('>2I5B',w,h,16 if gray else 8,0 if gray else 2,0,0,0))+chunk(b'IDAT',zlib.compress(b''.join(rows)))+chunk(b'IEND',b''))
    img=bpy.data.images.load(str(path));img.name=name
    if packed:img.pack()
    img.filepath='//'+path.name
    n=mat.node_tree.nodes.new('ShaderNodeTexImage');n.name=name;n.image=img;return n
t=a.node_tree;bs=t.nodes.get('Principled BSDF');al=tex(a,'Ochre',[159,85,48]);nm=tex(a,'Tangent',[128,128,255]);nm.image.colorspace_settings.name='Non-Color'
uv=t.nodes.new('ShaderNodeUVMap');uv.name='Use panel UV';uv.uv_map='PanelUV'
for n in (al,nm):t.links.new(uv.outputs['UV'],n.inputs['Vector'])
nc=t.nodes.new('ShaderNodeNormalMap');nc.uv_map='PanelUV';nc.space='TANGENT';nc.convention='OPENGL';t.links.new(nm.outputs['Color'],nc.inputs['Color']);t.links.new(nc.outputs['Normal'],bs.inputs['Normal']);t.links.new(al.outputs['Color'],bs.inputs['Base Color'])
if '--clean-export' in sys.argv:
    rough=tex(a,'Satin roughness',[0]);rough.image.colorspace_settings.name='Non-Color'
    t.links.new(uv.outputs['UV'],rough.inputs['Vector']);t.links.new(rough.outputs['Color'],bs.inputs['Roughness'])
else:
    tex(a,'Lost sample',[45,60,80],False)
    t.links.new(al.outputs['Alpha'],bs.inputs['Metallic'])
    ud=bpy.data.images.new('Referenced atlas',width=4,height=4,tiled=True);ud.filepath='//not-present.<UDIM>.png'
    tile=t.nodes.new('ShaderNodeTexImage');tile.image=ud;tile.name='Referenced atlas'
q=b.node_tree;bs=q.nodes.get('Principled BSDF');r=tex(b,'Deliberately wrong',[85]*3);q.links.new(r.outputs['Color'],bs.inputs['Roughness'])
g=bpy.data.node_groups.new('Named coordinate group','ShaderNodeTree');g.interface.new_socket(name='Coordinates',in_out='OUTPUT',socket_type='NodeSocketVector')
u=g.nodes.new('ShaderNodeUVMap');u.uv_map='Absent UV';o=g.nodes.new('NodeGroupOutput');g.links.new(u.outputs['UV'],o.inputs['Coordinates']);n=q.nodes.new('ShaderNodeGroup');n.node_tree=g;q.links.new(n.outputs[0],r.inputs['Vector'])
b['surface_finish_v1']='{}'  # An invalid recorded finish must not masquerade as editable.
bpy.context.preferences.filepaths.save_version=0
assert bpy.ops.wm.save_as_mainfile(filepath=str(out/'source.blend'),relative_remap=False)=={'FINISHED'}
for p in out.glob('*.png'):p.unlink()
