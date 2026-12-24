# SPDX-License-Identifier: GPL-3.0-or-later
"""Material-only fixture export, independent reconstruction and real dual-engine rendering."""
from pathlib import Path
import hashlib
import json
import os
import sys
import traceback
import bpy
from mathutils import Vector, Matrix
from bpy_extras.object_utils import world_to_camera_view

MODE, *args = sys.argv[sys.argv.index("--")+1:]
assert bpy.app.version==(5,3,0) and bpy.app.build_hash==b"02f0899d78e3"
CHANNELS={"base_color","metallic","roughness","normal","ao"}
LABELS=("original","half")
def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()

def info(path,data):
    with Path(path).open("x",encoding="utf8") as f:
        json.dump(data,f,indent=2,sort_keys=True,allow_nan=False)

def read(path):
    return json.loads(Path(path).read_text(encoding="utf8"))

def asset_save(path, mat):
    assert not path.exists() and mat.asset_data and not mat.library
    bpy.data.libraries.write(str(path),{mat},path_remap="NONE",fake_user=True,compress=True)

def select_maps(mat, expected):
    # A direct Append can retain its Library bookkeeping datablock until save,
    # even for fully local appended data. Check the actual linked properties.
    assert mat.asset_data is not None, "Asset marking was lost"
    assert mat.library is None and mat.node_tree.library is None, "Material or node tree remains externally linked"
    assert not any(n.type in {"GROUP","SCRIPT"} for n in mat.node_tree.nodes), "Unexpected external graph dependencies"
    for channel,digest in expected.items():
        tex=mat.node_tree.nodes[channel]
        i=tex.image
        assert i.packed_file and not i.library and i.source=="FILE" and digest==hashlib.sha256(i.packed_file.data).hexdigest()
        assert i.colorspace_settings.name==("sRGB" if channel=="base_color" else "Non-Color")
    p=next(n for n in mat.node_tree.nodes if n.type=="BSDF_PRINCIPLED")
    r=p.inputs["Normal"].links[0].from_node
    assert r.type=="NORMAL_MAP" and r.space=="TANGENT" and r.convention=="OPENGL"
    assert not mat.node_tree.nodes["ao"].outputs[0].links
    return r

def fixture():
    # Reuse the same real, independently qualified selected-to-active CPU bake,
    # then use the installed Surface exporter and its native editable controls.
    from bl_ext.user_default.surface_workflow.tiling import controls
    sys.path.insert(0,str(Path(__file__).resolve().parents[2]/"tools"))
    from surface_workflow.tiling.worker import _build
    from shutil import copytree
    original,deliver,evidence=map(Path,args)
    recipe=read(original/"manifest.json")["recipe"]
    assert set(recipe["maps"])==CHANNELS
    recipe["name"]="PeriodicCoatedTile"
    original_hashes={k:v["sha256"] for k,v in recipe["maps"].items()}
    all_maps={}
    for label,gain in zip(LABELS,(1.,.5)):
        folder=deliver/label;folder.mkdir()
        mat=_build(recipe,original)
        controls.equip(mat,recipe)
        node=mat.node_tree.nodes["Finish | roughness"]
        node.inputs[1].default_value=gain
        asset_save(folder/"author.blend",mat)
        obj=bpy.context.active_object
        obj.data.materials.clear();obj.data.materials.append(mat)
        # Exercise public export operator with saved editable controls. The
        # actual GUI path was tested separately; this job is for final renders.
        assert bpy.ops.surface.export_finish(directory=str(folder))=={"FINISHED"}
        exported,=folder.glob("Surface-*")
        exported.rename(folder/"maps")
        m=read(folder/"maps/manifest.json")
        changed=set(m["changed"])
        real={k:v["sha256"] for k,v in m["recipe"]["maps"].items()}
        assert changed==({"roughness"} if gain!=1 else set())
        assert {k for k in CHANNELS if real[k]!=original_hashes[k]}==changed
        assert all(sha(folder/"maps"/(k+".png"))==v for k,v in real.items())
        all_maps[label]={"gain":gain,"author_sha256":sha(folder/"author.blend"),
                         "native_maps":original_hashes,"exported_maps":real}
    info(evidence/"exchange.json",all_maps)

def receive():
    # Independently reconstruct without importing Surface, without author
    # .blend or original geometry, and pack actual delivered PNG bytes.
    delivery,output=map(Path,args)
    assert bpy.app.background
    for label in LABELS:
        source=delivery/label
        assert {p.name for p in source.iterdir()}=={"maps"}
        folder=source/"maps"
        recipe=read(folder/"manifest.json")["recipe"]
        mat=bpy.data.materials.new("Reconstructed "+label)
        mat.use_nodes=True; mat.asset_mark()
        tree=mat.node_tree
        tree.nodes.clear()
        uv=tree.nodes.new("ShaderNodeTexCoord")
        mapping=tree.nodes.new("ShaderNodeMapping")
        tree.links.new(uv.outputs["UV"],mapping.inputs["Vector"])
        shader=tree.nodes.new("ShaderNodeBsdfPrincipled")
        outputnode=tree.nodes.new("ShaderNodeOutputMaterial")
        tree.links.new(shader.outputs["BSDF"],outputnode.inputs["Surface"])
        for key in sorted(CHANNELS):
            path=folder/(key+".png")
            raw=path.read_bytes()
            assert sha(path)==recipe["maps"][key]["sha256"]
            im=bpy.data.images.load(str(path),check_existing=False)
            im.colorspace_settings.name="sRGB" if key=="base_color" else "Non-Color"
            im.pack(data=raw,data_len=len(raw));im.filepath_raw="//"+path.name
            tex=tree.nodes.new("ShaderNodeTexImage")
            tex.name=key;tex.image=im;tex.extension="REPEAT";tex.interpolation="Linear"
            tree.links.new(mapping.outputs["Vector"],tex.inputs["Vector"])
            if key=="normal":
                n=tree.nodes.new("ShaderNodeNormalMap")
                n.space="TANGENT";n.convention="OPENGL"
                tree.links.new(tex.outputs["Color"],n.inputs["Color"])
                tree.links.new(n.outputs["Normal"],shader.inputs["Normal"])
            elif key!="ao":
                pin={"base_color":"Base Color","metallic":"Metallic","roughness":"Roughness"}[key]
                tree.links.new(tex.outputs["Color"],shader.inputs[pin])
        select_maps(mat,{k:v["sha256"] for k,v in recipe["maps"].items()})
        dest=output/label;dest.mkdir()
        asset_save(dest/"material.blend",mat)

def aim(obj, target):
    obj.rotation_euler=(Vector(target)-obj.location).to_track_quat("-Z","Y").to_euler()

def render():
    import math
    lib, proof, out, engine, kind = args
    lib=Path(lib);proof=Path(proof);out=Path(out)
    assert {p.name for p in lib.iterdir()}==set(LABELS)
    exchange=read(proof)
    for o in list(bpy.data.objects):
        bpy.data.objects.remove(o,do_unlink=True)
    for m in list(bpy.data.materials):
        bpy.data.materials.remove(m)
    scene=bpy.context.scene
    materials=[]
    for label in LABELS:
        d=lib/label
        assert {p.name for p in d.iterdir()}=={"material.blend"}
        with bpy.data.libraries.load(str(d/"material.blend"),link=False) as (src,dst):
            assert len(src.materials)==1
            dst.materials=list(src.materials)
        m=dst.materials[0]
        # No co-located PNG, source project, addon or author graph for receiver.
        select_maps(m,exchange[label]["native_maps" if kind=="native" else "exported_maps"])
        if kind=="native":
            assert abs(m.node_tree.nodes["Finish | roughness"].inputs[1].default_value-exchange[label]["gain"])<1e-6
        else:
            assert not any(n.name.startswith("Finish | ") for n in m.node_tree.nodes)
        materials.append(m)
    # A third column deliberately removes normal relief so that the visible
    # effect of the same packed tangent-normal map can be separated from color.
    flat=materials[-1].copy()
    next(n for n in flat.node_tree.nodes if n.type=="NORMAL_MAP").inputs["Strength"].default_value=0
    materials.append(flat)
    for i,x in enumerate((-.255,0,.255)):
        bpy.ops.mesh.primitive_uv_sphere_add(segments=96,ring_count=64,radius=.105,location=(x,0,.16))
        ob=bpy.context.object;ob.name="Sphere "+str(i)
        for p in ob.data.polygons:p.use_smooth=True
        ob.data.materials.append(materials[i])
        ob.data.uv_layers.active.name="ComparisonUV"
        bpy.ops.mesh.primitive_plane_add(size=.2,location=(x,0,-.10),rotation=(math.pi/2,0,0))
        ob=bpy.context.object;ob.name="Plane "+str(i)
        ob.data.materials.append(materials[i]);ob.data.uv_layers.active.name="CouponUV"
    def area(name,position,power,dimx,dimy,target):
        ld=bpy.data.lights.new(name,"AREA");ld.energy=power;ld.shape="RECTANGLE"
        ld.size=dimx;ld.size_y=dimy
        ob=bpy.data.objects.new(name,ld);scene.collection.objects.link(ob);ob.location=position
        aim(ob,target)
    area("Key",(-.33,-.46,.65),18,.32,.46,(0,0,.04))
    area("Rim",(.52,-.19,.25),14,.10,.55,(0,0,.04))
    area("Fill",(0,-.65,-.18),4,.45,.35,(0,0,.0))
    world=bpy.data.worlds.new("Neutral gray");world.use_nodes=True
    bg=world.node_tree.nodes["Background"]
    bg.inputs["Color"].default_value=(.28,.28,.28,1);bg.inputs["Strength"].default_value=.25
    scene.world=world
    camera=bpy.data.objects.new("Locked orthographic",bpy.data.cameras.new("Locked orthographic"))
    scene.collection.objects.link(camera);scene.camera=camera
    camera.data.type="ORTHO";camera.data.ortho_scale=.94
    scene.view_settings.view_transform="AgX";scene.view_settings.look="None"
    scene.view_settings.exposure=0;scene.view_settings.gamma=1
    scene.render.film_transparent=True
    scene.render.resolution_x=800;scene.render.resolution_y=540;scene.render.resolution_percentage=100
    scene.render.image_settings.file_format="PNG";scene.render.image_settings.color_mode="RGBA";scene.render.image_settings.color_depth="8"
    scene.render.engine=engine
    if engine=="BLENDER_EEVEE":
        import gpu
        renderer=gpu.platform.renderer_get()
        assert "llvmpipe" in renderer.lower() or "softpipe" in renderer.lower()
        assert not bpy.app.background
        scene.eevee.use_raytracing=True
        scene.eevee.taa_render_samples=32
    else:
        renderer="CPU"
        scene.cycles.device="CPU";scene.cycles.samples=32;scene.cycles.seed=173
        scene.cycles.use_adaptive_sampling=False;scene.cycles.use_denoising=True
    def make():
        rows=[]
        for name, position in (("front",(0,-1.35,.22)),("threequarter",(.40,-1.28,.26))):
            camera.location=position;aim(camera,(0,0,.035))
            bpy.context.view_layer.update()
            boxes={}
            for ob in scene.objects:
                if ob.type=="MESH":
                    pts=[world_to_camera_view(scene,camera,ob.matrix_world@v.co) for v in ob.data.vertices]
                    w,h=scene.render.resolution_x,scene.render.resolution_y
                    boxes[ob.name]=[min(v.x for v in pts)*w,(1-max(v.y for v in pts))*h,
                                   max(v.x for v in pts)*w,(1-min(v.y for v in pts))*h]
            scene.render.filepath=str(out/(kind+"-"+engine+"-"+name+".png"))
            assert bpy.ops.render.render(write_still=True)=={"FINISHED"}
            p=Path(scene.render.filepath)
            assert p.is_file() and p.stat().st_size>10000
            rows.append(dict(view=name,image=p.name,bytes=p.stat().st_size,sha256=sha(p),
                             camera_matrix=[list(v) for v in camera.matrix_world],bounds=boxes))
        info(out/(kind+"-"+engine+".json"),dict(mode=kind,engine=scene.render.engine,renderer=renderer,
             background=bpy.app.background,raytracing=bool(scene.eevee.use_raytracing) if engine=="BLENDER_EEVEE" else None,
             samples=32,color_transform=scene.view_settings.view_transform,exposure=scene.view_settings.exposure,
             film_transparent=True,opaque_material=True,ao_auxiliary=True,frames=rows))
        if not bpy.app.background:
            bpy.ops.wm.quit_blender()
    if bpy.app.background:
        make()
    else:
        def timer():
            try:
                make()
            except BaseException:
                traceback.print_exc()
                sys.stdout.flush();sys.stderr.flush()
                os._exit(19)
        bpy.app.timers.register(timer,first_interval=1.0)
{"fixture":fixture,"receive":receive,"render":render}[MODE]()
