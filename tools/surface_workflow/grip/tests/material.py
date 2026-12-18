"""Independent test carrier and consumer, not imported by the grip package."""
import bpy
import hashlib
from pathlib import Path
import json
from math import radians
from mathutils import Vector
import numpy as np

CASES="alpha before after moved rotated unpainted noAdd noErase noRust noBare noLift off gray zero half hard disabled targetZero linked".split()
PROOF="before half zero disabled targetZero after noErase".split()


def read(path):
    return json.loads(path.read_text(encoding="utf8"))


def key(case):
    return "before" if case=="targetZero" else case


def route(mat):
    tree=mat.node_tree
    output=next(n for n in tree.nodes if n.type=="OUTPUT_MATERIAL" and n.is_active_output)
    return output.inputs["Surface"].links[0].from_node


def fingerprint(bsdf):
    def snap(socket):
        val=socket.default_value
        return [socket.identifier,list(val) if hasattr(val,"__iter__") or hasattr(val,"__len__") else val,
                [link.from_node.name for link in socket.links]]
    return [snap(s) for s in bsdf.inputs if s.name!="Roughness" and hasattr(s,"default_value")]


def dig(data):
    return hashlib.sha256(data).hexdigest()


def unpack(image):
    w,h=image.size
    raw=np.empty(w*h*4,dtype=np.float32)
    image.pixels.foreach_get(raw)
    return raw.reshape(h,w,4)


def author(out, dump, save):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    baselines={}
    for case in CASES:
        report=read(out/key(case)/"reply.json")["data"]
        mat=bpy.data.materials.new("Grip."+case)
        mat.use_nodes=True
        mat.use_fake_user=True
        bsdf=route(mat)
        bsdf.inputs["Base Color"].default_value=(.04,.18,.32,1)
        bsdf.inputs["Roughness"].default_value=.34
        bsdf.inputs["Metallic"].default_value=.28
        bsdf.inputs["IOR"].default_value=1.52
        baselines[case]=fingerprint(bsdf)
        text=bpy.data.texts.new("Record."+case)
        record={k:report[k] for k in ("schema","preset","preset_sha256","mode","local","parameters","source","target")}
        record["slot_instance"]=case
        text.write(json.dumps(record,ensure_ascii=False,sort_keys=True))
        mat["author_record"]=text
        for k in ("weight","baseline","guard","contact","add","erase","bare","rust","lift","drain","seam","source"):
            meta=report["maps"].get(k,{})
            if not meta.get("path"):
                continue
            image=bpy.data.images.load(meta["path"],check_existing=False)
            image.name=case+"."+k
            image.colorspace_settings.name="Non-Color"
            image.pack()
            private="//private/"+case+"/"+k+".png"
            image.filepath_raw=private
            for file in image.packed_files:
                file.filepath=private
            mat["r8_"+k]=image
        tree=mat.node_tree
        def new(node_id,name,x):
            n=tree.nodes.new(node_id)
            n.name=name
            n.location=(x,240)
            return n
        uv=new("ShaderNodeUVMap","Named UV",-1580)
        uv.uv_map="FinishUV"
        tex=new("ShaderNodeTexImage","Packed weight",-1380)
        tex.interpolation="Closest"
        tex.extension="CLIP"
        tex.image=mat["r8_weight"]
        split=new("ShaderNodeSeparateColor","Read R",-1040)
        split.mode="RGB"
        scale=new("ShaderNodeMath","Delta",-820)
        scale.operation="MULTIPLY"
        scale.inputs[1].default_value=-.34 if case=="targetZero" else -.19
        add=new("ShaderNodeMath","Lower",-610)
        add.operation="ADD"
        add.inputs[1].default_value=.34
        for a,b in ((uv,tex),(tex,split),(split,scale),(scale,add)):
            tree.links.new(a.outputs[0],b.inputs[0])
        if case!="disabled":
            tree.links.new(add.outputs[0],bsdf.inputs["Roughness"])
        assert fingerprint(bsdf)==baselines[case]
    dump(out/"untouched.json",baselines)
    save(out/"append-source.blend")


def target(out,case,material):
    geom=read(out/key(case)/"request.json")["geometry"]
    mesh=bpy.data.meshes.new("Test."+case)
    mesh.from_pydata([tuple(x/1000 for x in p) for p in geom["vertices"]],[],
                     [t["v"] for t in geom["triangles"]])
    mesh.update()
    layer=mesh.uv_layers.new(name="FinishUV")
    for p,t in zip(mesh.polygons,geom["triangles"]):
        for i,uv in zip(p.loop_indices,t["uv"]):
            layer.uv[i].vector=uv
    obj=bpy.data.objects.new(case,mesh)
    bpy.context.scene.collection.objects.link(obj)
    mesh.materials.append(material)
    return obj


def append(out,save):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    with bpy.data.libraries.load(str(out/"append-source.blend"),link=False) as (src,dst):
        dst.materials=["Grip."+case for case in CASES]
    print("append",len(bpy.data.objects),[(lib.name,lib.users) for lib in bpy.data.libraries])
    assert len(bpy.data.objects)==0 and all(not block.library for block in bpy.data.user_map())
    for case in CASES:
        mat=bpy.data.materials["Grip."+case]
        mat.use_fake_user=False
        obj=target(out,case,mat)
        if case in ("alpha","before","after"):
            obj.location.x={"alpha":-.58,"before":0,"after":.51}[case]
        else:
            obj.hide_render=True
            obj.hide_viewport=True
    save(out/"received.blend")


def configure(size,scale,point):
    sc=bpy.context.scene
    sc.render.engine="CYCLES"
    sc.cycles.samples=1
    sc.cycles.use_denoising=False
    sc.cycles.max_bounces=0
    sc.render.resolution_x,sc.render.resolution_y=size
    sc.render.resolution_percentage=100
    sc.render.image_settings.file_format="OPEN_EXR"
    sc.render.image_settings.color_depth="32"
    cam=bpy.data.objects.new("Meter",bpy.data.cameras.new("Meter"))
    cam.data.type="ORTHO"
    cam.data.ortho_scale=scale
    cam.location=point
    sc.collection.objects.link(cam)
    sc.camera=cam
    return sc


def cold(out,dump):
    baselines=read(out/"untouched.json")
    snapshots={}
    seen=set()
    for case in CASES:
        mat=bpy.data.objects[case].active_material
        assert mat.name=="Grip."+case and mat.users==1
        text=mat["author_record"]
        assert text.name not in seen and not text.use_module
        seen.add(text.name)
        rec=json.loads(text.as_string())
        report=read(out/key(case)/"reply.json")["data"]
        assert rec["local"]==report["local"] and rec["preset"]==report["preset"] and rec["slot_instance"]==case
        bsdf=route(mat)
        assert fingerprint(bsdf)==baselines[case]
        tree=mat.node_tree
        assert len(tree.nodes)==7
        n=tree.nodes
        assert n["Named UV"].uv_map=="FinishUV" and n["Packed weight"].interpolation=="Closest"
        assert n["Packed weight"].image==mat["r8_weight"] and n["Read R"].mode=="RGB"
        assert n["Delta"].operation=="MULTIPLY" and n["Lower"].operation=="ADD"
        assert abs(n["Delta"].inputs[1].default_value-(-.34 if case=="targetZero" else -.19))<1e-6
        assert abs(n["Lower"].inputs[1].default_value-.34)<1e-6
        for a,b in zip(["Named UV","Packed weight","Read R","Delta"],["Packed weight","Read R","Delta","Lower"]):
            assert n[b].inputs[0].links[0].from_socket==n[a].outputs[0]
        socket=bsdf.inputs["Roughness"]
        if case=="disabled":
            assert not socket.links and abs(socket.default_value-.34)<1e-6
        else:
            assert socket.links[0].from_node==n["Lower"]
        checked={}
        for item in mat.keys():
            if not item.startswith("r8_"):
                continue
            k=item[3:]
            image=mat[item]
            assert image.name not in seen and image.packed_file and image.colorspace_settings.name=="Non-Color"
            resolved=Path(bpy.path.abspath(image.filepath)).resolve()
            assert not resolved.exists() and resolved==(out/"private"/case/(k+".png")), (resolved,image.filepath)
            seen.add(image.name)
            raw=unpack(image)
            codes=np.rint(raw[:,:,0]*255).astype(np.uint8)
            assert np.max(np.abs(raw[:,:,0]-codes/255))<1e-6
            checked[k]=dig(codes.tobytes())
            assert checked[k]==report["maps"][k]["raw_sha256"],(case,k,checked[k])
        snapshots[case]=dict(images=checked,record=dig(text.as_string().encode()),nodes=len(n),
                             links=len(tree.links),other_inputs=len(baselines[case]))
    assert all(not block.library for block in bpy.data.user_map())
    paths={Path(p).resolve() for p in bpy.utils.blend_paths(absolute=True,packed=False)}
    weak={Path(bpy.path.abspath(b.library_weak_reference.filepath)).resolve()
          for b in bpy.data.user_map() if b.library_weak_reference}
    assert not paths-weak and all(not p.exists() for p in weak),(paths,weak)
    dump(out/"links.json",dict(libraries=[(lib.name,lib.users) for lib in bpy.data.libraries],
        weak_reference_count=sum(bool(b.library_weak_reference) for b in bpy.data.user_map())))
    dump(out/"cold.json",snapshots)
    # Native BSDF on the three actual test meshes. Disabled hidden branches stay invisible.
    scene=configure((1100,300),1.86,(-.07,-2,.16))
    scene.camera.rotation_euler=(radians(90),0,0)
    scene.cycles.samples=48
    scene.cycles.use_denoising=True
    scene.cycles.max_bounces=2
    world=bpy.data.worlds.new("Neutral")
    scene.world=world
    world.color=(.1,.1,.1)
    for i,x in enumerate((-.7,.65)):
        lamp=bpy.data.lights.new("Strip"+str(i),"AREA")
        lamp.shape="RECTANGLE"
        lamp.size=.18
        lamp.size_y=.8
        lamp.energy=14
        obj=bpy.data.objects.new(lamp.name,lamp)
        scene.collection.objects.link(obj)
        obj.location=(x,-.52,.36)
        obj.rotation_euler=(Vector((0,0,.15))-obj.location).to_track_quat("-Z","Y").to_euler()
    scene.render.image_settings.file_format="PNG"
    scene.render.image_settings.color_depth="8"
    scene.render.filepath=str(out/"native.png")
    bpy.ops.render.render(write_still=True)


def sample(out,dump):
    # Temporary unpersisted route from the actual BSDF input to linear emission.
    for obj in bpy.data.objects:
        obj.hide_render=True
    scene=configure((512,512),2.,(0,0,3))
    scene.cycles.pixel_filter_type="BOX"
    me=bpy.data.meshes.new("Texel plane")
    me.from_pydata([(-1,-1,0),(1,-1,0),(1,1,0),(-1,1,0)],[],[(0,1,2,3)])
    me.update()
    uv=me.uv_layers.new(name="FinishUV")
    for idx,st in enumerate(((0,0),(1,0),(1,1),(0,1))):
        uv.uv[idx].vector=st
    plane=bpy.data.objects.new("Meter plane",me)
    scene.collection.objects.link(plane)
    me.materials.append(None)
    samples={}
    for case in PROOF:
        material=bpy.data.materials["Grip."+case]
        me.materials[0]=material
        tree=material.node_tree
        socket=route(material).inputs["Roughness"]
        emission=tree.nodes.new("ShaderNodeEmission")
        if socket.links:
            tree.links.new(socket.links[0].from_socket,emission.inputs[0])
        else:
            emission.inputs[0].default_value=(*([socket.default_value]*3),1)
        output=next(n for n in tree.nodes if n.type=="OUTPUT_MATERIAL" and n.is_active_output)
        tree.links.new(emission.outputs[0],output.inputs[0])
        exr=out/(case+".roughness.exr")
        scene.render.filepath=str(exr)
        bpy.ops.render.render(write_still=True)
        image=bpy.data.images.load(str(exr),check_existing=False)
        values=unpack(image)[:,:,0]
        # Expected values are calculated from independent case labels, not the Rust output.
        xy=read(out/"B0.labels.json")["points"]
        expected={"full":1,"half":.5,"guard":0,"back":0,"outside":0,"zero":0,
                  "added":.65 if case=="after" else 1,
                  "erased":1 if case=="noErase" else .25 if case=="after" else 0}
        strength={"zero":0,"disabled":0,"half":.5}.get(case,1)
        rows={}
        for k,v in expected.items():
            x,y=xy[k]
            code=int(np.floor(v*strength*255+.5))
            goal=.34+(-.34 if case=="targetZero" else -.19)*code/255
            actual=float(values[y,x])
            rows[k]=dict(xy=[x,y],weight_code=code,expected=goal,actual=actual,error=abs(goal-actual))
            assert abs(goal-actual)<2e-6,(case,k,goal,actual)
        samples[case]=rows
    dump(out/"sample.json",samples)


def decode(out,dump):
    # Re-open exported PNGs in Blender; check raw channels and masks over the entire atlas.
    receipts={}
    for case, row in read(out/"matrix.json").items():
        if not row.get("writes"):
            continue
        report=read(out/case/"reply.json")["data"]
        data={}
        for key,meta in report["maps"].items():
            if "path" not in meta:
                continue
            image=bpy.data.images.load(meta["path"],check_existing=False)
            image.colorspace_settings.name="Non-Color"
            pixels=unpack(image)
            assert list(image.size)==report["size"]
            red=np.rint(pixels[:,:,0]*255).astype(np.uint8)
            assert dig(red.tobytes())==meta["raw_sha256"],(case,key)
            data[key]=red
            image.buffers_free()
        if "weight" in data:
            blocked=(data["guard"]>0)|(data["contact"]==0)
            assert not np.any(data["weight"][blocked])
            assert np.array_equal(data["allowed"]>0,~blocked)
            for key in ("seam","drain","bare","lift","rust"):
                if key in data: assert not np.any(data[key][data["guard"]>0]),(case,key)
            if case=="jitter":
                # The flow strip may bend, but may not split on a triangle diagonal.
                for scan in data["drain"]:
                    nz=np.flatnonzero(scan)
                    if len(nz): assert nz[-1]-nz[0]+1==len(nz)
        receipts[case]=dict(decoded=len(data),texels=int(np.prod(report["size"])),
                            protected_texels=int(blocked.sum()) if "weight" in data else None)
    dump(out/"decode.json",receipts)


def run(task,out,dump,save):
    if task=="decode":
        decode(out,dump)
    elif task=="author":
        author(out,dump,save)
    elif task=="append":
        append(out,save)
    else:
        assert not (out/"append-source.blend").exists() and (out/"offline.blend").is_file()
        assert not (out/"private").exists()
        bpy.ops.wm.open_mainfile(filepath=str(out/"received.blend"),load_ui=False,use_scripts=False)
        if task=="cold":
            cold(out,dump)
        elif task=="sample":
            sample(out,dump)
        else:
            raise ValueError(task)
