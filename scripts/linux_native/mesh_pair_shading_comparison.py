# SPDX-License-Identifier: GPL-3.0-or-later
"""Render the exact packed low mesh with its real normal map connected and disconnected.
Only a new private evidence directory is written; the receiver is never saved."""
import hashlib,json,math,sys
from pathlib import Path
import bpy,numpy as np
from mathutils import Vector
a=sys.argv[sys.argv.index('--')+1:];assert len(a)==2
candidate,out=map(lambda s:Path(s).resolve(),a)
assert candidate.is_file() and not out.exists()
def sha(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
before=sha(candidate);out.mkdir(mode=0o700)
assert bpy.app.background and bpy.app.version==(5,3,0) and bpy.app.build_hash==b'02f0899d78e3' and not bpy.app.online_access
assert bpy.ops.wm.open_mainfile(filepath=str(candidate),load_ui=False,use_scripts=False)=={'FINISHED'}
scene=bpy.context.scene;assert len(scene.objects)==1
low=scene.objects[0];assert low.type=='MESH' and len(low.material_slots)==1
tree=low.material_slots[0].material.node_tree
bs=next(n for n in tree.nodes if n.type=='BSDF_PRINCIPLED');socket=bs.inputs['Normal']
link=socket.links[0];nm=link.from_node;assert nm.type=='NORMAL_MAP' and nm.convention=='OPENGL' and nm.space=='TANGENT'
assert nm.inputs['Color'].links[0].from_node.image.packed_file and tree.nodes['ao'].image.packed_file
assert not any(o.is_linked for o in tree.nodes['ao'].outputs)
# Same neutral diagnostic finish in every frame. The only changing material input is Normal.
bs.inputs['Base Color'].default_value=(.24,.26,.28,1);bs.inputs['Roughness'].default_value=.32
bs.inputs['Metallic'].default_value=.15
scene.render.engine='CYCLES';scene.cycles.device='CPU';scene.cycles.seed=19;scene.cycles.samples=24
scene.cycles.use_adaptive_sampling=False;scene.cycles.use_denoising=False
scene.render.resolution_x=480;scene.render.resolution_y=480;scene.render.resolution_percentage=100
scene.render.image_settings.file_format='PNG';scene.render.image_settings.color_mode='RGBA';scene.render.image_settings.color_depth='8'
scene.render.film_transparent=True
world=bpy.data.worlds.new('Neutral soft fill');world.use_nodes=True
world.node_tree.nodes['Background'].inputs['Color'].default_value=(.48,.48,.48,1)
world.node_tree.nodes['Background'].inputs['Strength'].default_value=.45;scene.world=world
aim=Vector((0,0,.064))
def aim_at(obj):obj.rotation_euler=(aim-obj.location).to_track_quat('-Z','Y').to_euler()
def area(name,xyz,energy,size):
    data=bpy.data.lights.new(name,'AREA');data.energy=energy;data.shape='DISK';data.size=size
    o=bpy.data.objects.new(name,data);scene.collection.objects.link(o);o.location=xyz;aim_at(o)
area('Broad grazing light',(-.12,-.18,.18),2.,.14);area('Narrow rim',(.11,.16,.18),1.,.09)
data=bpy.data.cameras.new('Reference camera');data.type='ORTHO';data.ortho_scale=.215;data.clip_start=.001;data.clip_end=2
camera=bpy.data.objects.new('Reference camera',data);scene.collection.objects.link(camera);scene.camera=camera
report={}
def pixels(p):
    img=bpy.data.images.load(str(p),check_existing=False)
    try:
        img.colorspace_settings.name="Non-Color"  # read stored PNG display codes without a scene-linear transform
        f=np.empty(len(img.pixels),np.float32);img.pixels.foreach_get(f);return f.reshape(-1,4)
    finally:bpy.data.images.remove(img)
for view,pos in [('front',(0,-.035,.4)),('oblique',(.185,.105,.33))]:
    camera.location=pos;aim_at(camera)
    tree.links.remove(socket.links[0]);viewdata={}
    for mode in ('without-normal','with-normal'):
        if mode=='with-normal':tree.links.new(nm.outputs['Normal'],socket)
        target=out/(view+'-'+mode+'.png');scene.render.filepath=str(target)
        assert bpy.ops.render.render(write_still=True)=={'FINISHED'} and target.stat().st_size>1024
        viewdata[mode]=pixels(target)
    a,b=viewdata['without-normal'],viewdata['with-normal'];assert np.allclose(a[:,3],b[:,3],atol=.005)
    mask=(a[:,3]>.99)&(b[:,3]>.99);assert mask.sum()>30000
    diff=np.abs(a[mask,:3]-b[mask,:3]).max(axis=1)
    q=float(np.quantile(diff,.9));changed=float(np.mean(diff>.008))
    assert q>.01 and changed>.05,('the actual normal map must visibly change the lit surface',view,q,changed)
    report[view]=dict(opaque_pixels=int(mask.sum()),fraction_changed_over_008=changed,display_png_max_channel_difference_p90=q)
assert sha(candidate)==before
(out/'measurements.json').write_text(json.dumps(dict(receiver=before,no_resave=True,ao_not_multiplied=True,only_changed_input='Principled normal',views=report),indent=2))
print('ACTUAL_LOW_MESH_SHADING_COMPARISON',json.dumps(report))
