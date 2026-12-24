# SPDX-License-Identifier: GPL-3.0-or-later
"""Single new test plate; real upstream UV helpers, Blender shaders and both render engines."""
import hashlib
import json
import os
from pathlib import Path
import sys
import traceback
import numpy as np
import bpy
sys.path.insert(0,str(Path(__file__).resolve().parent))
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/"tools"))
from surface_workflow.tiling import direction_proof as upstream
from surface_workflow.tiling import controls
from surface_workflow.tiling.studio import _settings,_object
from tile_direction_fixture import WIDTH,HEIGHT,channels
from math import pi

phase,*options=sys.argv[sys.argv.index("--")+1:]
assert bpy.app.version==(5,3,0) and bpy.app.build_hash==b"02f0899d78e3"
def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def write(path,data):
    with Path(path).open("x",encoding="utf8") as f:json.dump(data,f,indent=2,allow_nan=False)
def extract():
    sample,out=map(Path,options)
    assert bpy.data.filepath==str(sample)
    ob,=bpy.context.scene.objects;mat,=ob.data.materials
    assert mat.asset_data and not mat.library
    assert len(mat.node_tree.nodes)>6
    for im in [n.image for n in mat.node_tree.nodes if n.type=="TEX_IMAGE"]:
        assert im.packed_file and not im.library
    assert not out.exists()
    bpy.data.libraries.write(str(out),{mat},path_remap="NONE",fake_user=True,compress=True)
def verify():
    folder=Path(options[0]);source=folder/"material.blend"
    assert set(p.name for p in folder.iterdir())=={"material.blend"}
    mat,recipe,gains,rot=upstream._load(source)
    assert recipe["size_m"]==[WIDTH,HEIGHT] and set(recipe["maps"])=={"base_color","roughness","metallic","normal","anisotropy"}
    for k,v in recipe["maps"].items():
        image=mat.node_tree.nodes[k].image
        assert image.packed_file and sha_bytes(image.packed_file.data)==v["sha256"]
    print("PACKED_DIRECTION_LIBRARY",sha(source),flush=True)
def sha_bytes(data):return hashlib.sha256(data).hexdigest()
def render():
    source,out,engine=options;source=Path(source);out=Path(out)
    original=sha(source)
    mat,recipe,gains,rot=upstream._load(source)
    assert all(v==1. for v in gains.values()) and abs(rot)<1e-6
    for o in list(bpy.data.objects):bpy.data.objects.remove(o,do_unlink=True)
    units=100.;res=512;span=.1152
    bpy.ops.mesh.primitive_plane_add(size=1.)
    plate=bpy.context.object;mesh=plate.data
    for vertex in mesh.vertices:
        vertex.co.x*=WIDTH*units;vertex.co.y*=HEIGHT*units
    mesh.uv_layers.active.name="Brushing test UV"
    mesh.materials.append(mat)
    scene=bpy.context.scene
    scene.unit_settings.system="METRIC";scene.unit_settings.scale_length=1/units
    _settings(scene,dict(device="CPU",world=[.025]*3),res)
    scene.render.threads_mode="FIXED";scene.render.threads=2
    scene.cycles.samples=24;scene.cycles.max_bounces=2
    scene.cycles.use_denoising=False;scene.cycles.use_adaptive_sampling=False
    scene.eevee.taa_render_samples=32;scene.eevee.shadow_pool_size="128"
    scene.render.filter_size=1.2
    cam=bpy.data.cameras.new("Locked orthographic plate")
    scene.camera=_object(scene,"Camera",cam);scene.camera.location=(0,0,.4*units)
    cam.type="ORTHO";cam.ortho_scale=span*units
    cam.clip_start=.001*units;cam.clip_end=1*units
    lamp=bpy.data.lights.new("Round light","AREA");lamp.shape="DISK";lamp.size=.006*units
    lamp.energy=.025*units**2
    key=_object(scene,"Disk",lamp)
    scene.render.engine=engine
    if engine=="BLENDER_EEVEE":
        import gpu
        renderer=gpu.platform.renderer_get();assert "llvmpipe" in renderer.lower()
        assert not bpy.app.background
        scene.eevee.use_raytracing=True
    else:
        renderer="CPU";scene.cycles.device="CPU"
    def orient(deg):
        if deg in (0,90):
            # Actual upstream witness transforms, including aspect correction.
            basis=upstream._orient(mesh,WIDTH*units,HEIGHT*units,deg==90)
        else:
            assert deg==180
            uv=mesh.uv_layers.active
            for l in mesh.loops:
                x,y,z=mesh.vertices[l.vertex_index].co
                uv.uv[l.index].vector=(.5-x/(WIDTH*units),.5-y/(HEIGHT*units))
            mesh.update();mesh.calc_tangents(uvmap=uv.name)
            basis=list(mesh.loops[0].tangent);mesh.free_tangents()
        expected={0:(1,0,0),90:(0,-1,0),180:(-1,0,0)}[deg]
        assert np.max(np.abs(np.asarray(basis)-expected))<1e-5
        return basis
    mapping=mat.copy()
    n=next(n for n in mapping.node_tree.nodes if n.type=="MAPPING")
    n.inputs["Scale"].default_value=(2.,.5,1.)
    n.inputs["Rotation"].default_value=(0,0,pi/2)
    n.inputs["Location"].default_value=(.75,-.5,0)
    optical=mat.copy()
    bsdf=next(n for n in optical.node_tree.nodes if n.type=="BSDF_PRINCIPLED")
    # Optical-only negative control: same material on the same object, apart
    # from neutral uniform color/roughness and disabled normal. No brushed texture
    # can then explain why the specular ellipse rotates with the Blender tangent.
    t=optical.node_tree
    for pin,value in (("Base Color",(.43,.47,.51,1)),("Roughness",.3)):
        socket=bsdf.inputs[pin]
        for link in list(socket.links):t.links.remove(link)
        socket.default_value=value
    next(n for n in t.nodes if n.type=="NORMAL_MAP").inputs["Strength"].default_value=0
    optical_isotropic=optical.copy()
    optical_isotropic.node_tree.nodes["Finish | anisotropy"].inputs[1].default_value=0
    rows={}
    stem="cycles" if engine=="CYCLES" else "eevee"
    def shot(name,material,deg,light):
        tangent=orient(deg);mesh.materials[0]=material
        key.location=[i*units for i in light]
        path=out/(stem+"-"+name+".png")
        scene.render.filepath=str(path)
        assert not path.exists()
        assert bpy.ops.render.render(write_still=True)=={"FINISHED"}
        assert path.stat().st_size>1000
        rows[name]=dict(file=path.name,sha256=sha(path),uv_angle=deg,tangent=tangent,light=light)
    def measured(name,material,deg,channel,expected_angle,negative=False):
        diagnostic=material.copy();t=diagnostic.node_tree
        output=next(n for n in t.nodes if n.type=="OUTPUT_MATERIAL")
        for link in list(output.inputs["Surface"].links):t.links.remove(link)
        emission=t.nodes.new("ShaderNodeEmission")
        if channel=="normal":
            norm=next(n for n in t.nodes if n.type=="NORMAL_MAP")
            scale=t.nodes.new("ShaderNodeVectorMath");scale.operation="SCALE"
            t.links.new(norm.outputs["Normal"],scale.inputs[0]);scale.inputs["Scale"].default_value=.5
            add=t.nodes.new("ShaderNodeVectorMath");add.operation="ADD"
            t.links.new(scale.outputs["Vector"],add.inputs[0]);add.inputs[1].default_value=(.5,.5,.5)
            t.links.new(add.outputs["Vector"],emission.inputs["Color"])
        else:
            t.links.new(t.nodes["Finish | roughness"].outputs[0],emission.inputs["Color"])
        t.links.new(emission.outputs[0],output.inputs["Surface"])
        tangent=orient(deg);mesh.materials[0]=diagnostic
        scene.render.image_settings.file_format="OPEN_EXR";scene.render.image_settings.color_depth="32"
        scene.render.image_settings.color_mode="RGB"
        path=out/(stem+"-"+name+".exr")
        scene.render.filepath=str(path);assert not path.exists()
        assert bpy.ops.render.render(write_still=True)=={"FINISHED"}
        im=bpy.data.images.load(str(path),check_existing=False)
        im.colorspace_settings.name="Non-Color"
        p=np.empty((res,res,4),np.float32);im.pixels.foreach_get(p.ravel())
        bpy.data.images.remove(im)
        xy=((np.arange(res)+.5)/res-.5)*span
        x,y=np.meshgrid(xy,xy)
        u,v={0:(x,y),90:(-y,x),180:(-x,-y)}[expected_angle]
        normal,roughness,_=channels(.5+u/WIDTH,.5+v/HEIGHT)
        d=normal*2-1
        if expected_angle==90:d=d[...,[1,0,2]]*[1,-1,1]
        elif expected_angle==180:d=d*[-1,-1,1]
        crop=(slice(6,-6),slice(6,-6))
        if channel=="normal":
            act=p[...,:3]*2-1
            act/=np.maximum(1e-12,np.linalg.norm(act,axis=-1,keepdims=True))
            err=np.degrees(np.arccos(np.clip((act*d).sum(axis=-1),-1,1)))[crop]
            value=float(np.quantile(err,.95));assert value>5 if negative else value<2.5,(name,value)
            units_="degrees_p95"
        else:
            err=np.abs(p[...,0]-roughness)[crop]
            value=float(np.quantile(err,.95));assert value<.012,(name,value)
            units_="linear_scalar_p95"
        rows[name]=dict(file=path.name,sha256=sha(path),uv_angle=deg,expected_angle=expected_angle,
                 tangent=tangent,measured=value,units=units_,negative_control=negative)
        scene.render.image_settings.file_format="PNG";scene.render.image_settings.color_depth="8"
        scene.render.image_settings.color_mode="RGB"
    def main():
        lights={"left":(-.018,.012,.072),"right":(.018,-.012,.072)}
        for angle in (0,90,180):
            for label,position in lights.items():
                shot(f"uv{angle}-{label}",mat,angle,position)
        for label,position in lights.items():
            shot("mapping90-"+label,mapping,0,position)
        for angle in (0,90,180):
            shot("optical"+str(angle),optical,angle,(0,0,.072))
        shot("isotropic",optical_isotropic,0,(0,0,.072))
        if engine=="CYCLES":
            # Render the actual nodes as numerical data from the same physical
            # plane; no inferred normals from the beauty colors.
            for angle in (0,90,180):
                measured("normal"+str(angle),mat,angle,"normal",angle)
                measured("roughness"+str(angle),mat,angle,"roughness",angle)
            measured("wrong-normal90",mapping,0,"normal",90,True)
            # The bad mapping rotates the scalar texture correctly but not its tangent basis.
            measured("mapping-roughness90",mapping,0,"roughness",90)
        assert controls.state(mat)==(recipe,gains) and sha(source)==original
        write(out/(stem+"-report.json"),dict(engine=engine,renderer=renderer,
            raytracing=bool(scene.eevee.use_raytracing) if engine=="BLENDER_EEVEE" else None,
            size_m=recipe["size_m"],span_m=span,source_sha256=original,source_unchanged=True,
            actual_render=True,normal_from_analytic_height_not_baked=True,
            rows=rows))
        if not bpy.app.background:bpy.ops.wm.quit_blender()
    if bpy.app.background:main()
    else:
        def safe():
            try:main()
            except BaseException:
                traceback.print_exc();sys.stdout.flush();sys.stderr.flush();os._exit(21)
        bpy.app.timers.register(safe,first_interval=1.0)
{"extract":extract,"verify":verify,"render":render}[phase]()
