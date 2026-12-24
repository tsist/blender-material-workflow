# SPDX-License-Identifier: GPL-3.0-or-later
"""Two public meshes, three used material slots, real PNGs and a nested static hierarchy."""
import sys,hashlib,json
from pathlib import Path
import numpy as np
import bpy
from mathutils import Vector
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/"tools"))
from surface_workflow.tiling.cycles_png import write_png
mode,*args=sys.argv[sys.argv.index("--")+1:]
assert bpy.app.version==(5,3,0) and bpy.app.build_hash==b"02f0899d78e3"
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def fixture():
    root=Path(args[0]);bpy.ops.wm.read_factory_settings(use_empty=True);sc=bpy.context.scene
    sc.unit_settings.system="METRIC";sc.unit_settings.scale_length=1
    def collec(name,parent):
        c=bpy.data.collections.new(name);parent.children.link(c);return c
    main=collec("Portable fixture",sc.collection);panels=collec("Panels",main)
    details=collec("Details",main)
    pivot=bpy.data.objects.new("Fixture root",None);main.objects.link(pivot);pivot.location=(.11,.08,0)
    def object_(name,vertices,faces,collection,position,angle):
        mesh=bpy.data.meshes.new(name+" mesh");mesh.from_pydata(vertices,[],faces);mesh.update()
        obj=bpy.data.objects.new(name,mesh);collection.objects.link(obj);obj.parent=pivot
        obj.location=position; obj.rotation_euler.x=angle
        uv=mesh.uv_layers.new(name="SurfaceUV")
        # Different rectangles for each slot, positive orientation and margins.
        for j,face in enumerate(mesh.polygons):
            s=.08+.46*j;w=.38
            for idx,co in zip(face.loop_indices,((s,.12),(s+w,.12),(s+w,.88),(s,.88))):
                uv.uv[idx].vector=co
            face.material_index=j
        return obj
    a=object_("Two-panel body",[(-.7,-.4,0),(0,-.4,0),(0,.4,0),(-.7,.4,0),(.7,-.4,0),(.7,.4,0)],
               [(0,1,2,3),(1,4,5,2)],panels,(-.38,0,.1),.05)
    b=object_("Independent trim",[(-.34,-.4,0),(.34,-.4,0),(.34,.4,0),(-.34,.4,0)],[(0,1,2,3)],details,(.86,.04,.14),.18)
    # Explicit slot indices. Assign matching placeholder slots first so the
    # second face's index is not clamped by Blender's material slot array.
    for ob,count in ((a,2),(b,1)):
        for i in range(count):ob.data.materials.append(bpy.data.materials.new("White "+ob.name+str(i)))
        for j,poly in enumerate(ob.data.polygons):poly.material_index=j
    sc.render.filepath="//render/"
    bpy.context.view_layer.update()
    bpy.context.preferences.filepaths.save_version=0
    assert bpy.ops.wm.save_as_mainfile(filepath=str(root/"white.blend"),compress=True)=={"FINISHED"}
    original={}
    n=128;u,v=np.meshgrid((np.arange(n)+.5)/n,(np.arange(n)+.5)/n)
    for j,(obj,index,label,base,rough,metal) in enumerate(((a,0,"Copper oxide",(.37,.13,.06),.52,.12),
        (a,1,"Coated teal",(.06,.23,.22),.34,0),(b,0,"Brushed gray",(.26,.29,.34),.44,.78))):
        mat=bpy.data.materials.new(label);mat.use_nodes=True
        tree=mat.node_tree;tree.nodes.clear()
        shader=tree.nodes.new("ShaderNodeBsdfPrincipled")
        output=tree.nodes.new("ShaderNodeOutputMaterial");tree.links.new(shader.outputs[0],output.inputs["Surface"])
        uv=tree.nodes.new("ShaderNodeUVMap");uv.uv_map="SurfaceUV"
        wave=np.sin(2*np.pi*(2*u+v))
        z=np.ones_like(u);nx=.09*np.sin(2*np.pi*(3*v+u));ny=.08*np.cos(2*np.pi*(2*u+v))
        normal=np.stack((nx,ny,z),axis=-1);normal/=np.linalg.norm(normal,axis=-1,keepdims=True)
        signals={"base_color":np.array(base)*(1+.18*wave[...,None]),"roughness":rough+.08*wave,
                 "metallic":np.full_like(u,metal),"normal":normal*.5+.5}
        hashes={}
        for key,values in signals.items():
            rgba=np.ones((n,n,4),np.float32);rgba[...,:3]=values[...,None] if values.ndim==2 else values
            path=root/f"{j}-{key}.png";write_png(path,key,rgba)
            im=bpy.data.images.load(str(path),check_existing=False);im.name=f"{label}/{key}"
            im.colorspace_settings.name="sRGB" if key=="base_color" else "Non-Color"
            im.pack();im.filepath="//"+path.name
            tex=tree.nodes.new("ShaderNodeTexImage");tex.image=im;tex.name=key;tex.extension="EXTEND"
            tree.links.new(uv.outputs["UV"],tex.inputs["Vector"])
            if key=="normal":
                norm=tree.nodes.new("ShaderNodeNormalMap");norm.space="TANGENT";norm.convention="OPENGL";norm.uv_map="SurfaceUV"
                tree.links.new(tex.outputs["Color"],norm.inputs["Color"])
                tree.links.new(norm.outputs["Normal"],shader.inputs["Normal"])
            else:
                tree.links.new(tex.outputs["Color"],shader.inputs[{"base_color":"Base Color","metallic":"Metallic","roughness":"Roughness"}[key]])
            hashes[im.name]=sha(path)
        obj.material_slots[index].material=mat
        original[str(j)]=dict(object=obj.name,slot=index,uv="SurfaceUV",name=label,images=hashes)
    # Remove only self-created unassigned white placeholder materials.
    for m in list(bpy.data.materials):
        if not m.users:bpy.data.materials.remove(m)
    assert bpy.ops.wm.save_as_mainfile(filepath=str(root/"author.blend"),compress=True)=={"FINISHED"}
    (root/"original-images.json").write_text(json.dumps(original))
def picture():
    source,out=map(Path,args)
    assert bpy.data.filepath==str(source)
    sc=bpy.context.scene;assert len([o for o in sc.objects if o.type=="MESH"])==2
    for o in sc.objects:
        if o.type=="MESH":
            for s in o.material_slots:
                assert s.material and s.material.node_tree
    # Same actual geometry, camera, illumination and color management; no
    # author graph or source image file is accessed by the receiver.
    cam=bpy.data.cameras.new("Fixture proof camera");obj=bpy.data.objects.new("Camera",cam)
    sc.collection.objects.link(obj);sc.camera=obj
    obj.location=(.35,-.45,2.8);obj.rotation_euler=(Vector((.12,.08,.14))-obj.location).to_track_quat("-Z","Y").to_euler()
    cam.type="ORTHO";cam.ortho_scale=2.8
    world=bpy.data.worlds.new("Proof studio");world.use_nodes=True
    world.node_tree.nodes["Background"].inputs["Color"].default_value=(.15,.15,.15,1)
    world.node_tree.nodes["Background"].inputs["Strength"].default_value=.4;sc.world=world
    for name,loc,w,size in (("Key",(-1,-1,2),180,1.5),("Fill",(1,.8,1.6),90,1.0)):
        l=bpy.data.lights.new(name,"AREA");l.energy=w;l.size=size;o=bpy.data.objects.new(name,l);sc.collection.objects.link(o);o.location=loc
        o.rotation_euler=(Vector((0,0,.1))-o.location).to_track_quat("-Z","Y").to_euler()
    sc.render.engine="CYCLES";sc.cycles.device="CPU";sc.cycles.samples=24;sc.cycles.use_denoising=True
    sc.render.resolution_x=700;sc.render.resolution_y=420;sc.render.resolution_percentage=100
    sc.view_settings.view_transform="AgX";sc.view_settings.look="None"
    sc.render.filepath=str(out);sc.render.image_settings.file_format="PNG";sc.render.image_settings.color_mode="RGB"
    assert bpy.ops.render.render(write_still=True)=={"FINISHED"}
{"fixture":fixture,"picture":picture}[mode]()
