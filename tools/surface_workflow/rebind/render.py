"""No Surface imports. Isolated factory process, Cycles CPU, no .blend output."""
import sys
sys.dont_write_bytecode = True
import json
import hashlib
from pathlib import Path
import bpy
from mathutils import Vector

directory, name, mode, expected, *probe = sys.argv[sys.argv.index("--")+1:]
dest = Path(directory).resolve()
assert dest.is_relative_to(Path(__file__).resolve().parents[3]/"runtime/audit/material-b3-rebind-20261217")
assert bpy.app.background and not bpy.app.online_access and bpy.app.build_hash==b"02f0899d78e3"
with open(bpy.data.filepath,"rb") as stream:
    assert hashlib.file_digest(stream,"sha256").hexdigest()==expected
assert not any(k.startswith("surface_workflow") for k in sys.modules)
scene = bpy.context.scene
obj = scene.objects[name]
slot = obj.material_slots[1]
mat = slot.material
assert not bpy.data.libraries and mat and mat.users==1 and obj.data.users==1
root = mat.node_tree
stack = root.nodes["stack"]
tree = stack.node_tree
image = tree.nodes["tex:gripWeight"].image
assert image.packed_file and not image.library and image.users==1
assert tree.nodes["uv"].uv_map=="GripUV" and tree.nodes["tex:gripWeight"].interpolation=="Closest"
assert all(i.packed_file for i in bpy.data.images if i.source=="FILE")
assert obj.data.uv_layers.active.name=="GuideUV" and obj.data.uv_layers["GuideUV"].active_render
assert not any(t.filepath or t.library or t.use_module for t in bpy.data.texts)
assert slot.link==("OBJECT" if name.endswith("wide") else "DATA")
if slot.link=="OBJECT":
    assert obj.data.materials[1]==obj.material_slots[0].material
assert root.nodes["shader"].inputs["Roughness"].links[0].from_socket==stack.outputs["Roughness"]
assert all(m.users==1 for m in [tree,mat["surface_studio_edit"],obj["surface_corner_events"]])
pixels=bytes(round(v*255) for v in image.pixels[::4])
report = dict(build=bpy.app.build_hash.decode(), pid=__import__("os").getpid(),
              file_sha256=expected, object=name, material=mat.name, mode=mode,
              non_target=obj.material_slots[0].name, effective_link=slot.link, images_packed=True,
              assigned_uv="GripUV", active_uv=obj.data.uv_layers.active.name,
              roughness_target=tree.nodes["src:grip.roughness"].outputs[0].default_value,
              base=tree.nodes["src:base.roughness"].outputs[0].default_value,
              data_space=image.colorspace_settings.name, addon_loaded=False,
              masks=dict(png_sha256=hashlib.sha256(image.packed_file.data).hexdigest(),
                         pixels=hashlib.sha256(pixels).hexdigest()))
scene.render.engine="CYCLES"
scene.cycles.device="CPU"
scene.cycles.use_denoising=True
scene.cycles.denoiser="OPENIMAGEDENOISE"
scene.cycles.denoising_use_gpu=False
scene.cycles.samples=12
scene.cycles.max_bounces=3
scene.render.threads_mode="FIXED"
scene.render.threads=2
scene.render.resolution_percentage=100
scene.render.image_settings.file_format="PNG"
scene.render.image_settings.color_mode="RGB"
scene.render.image_settings.color_depth="8"
scene.render.film_transparent=False
scene.render.use_compositing=scene.render.use_sequencer=False
scene.render.use_overwrite=False
scene.render.dither_intensity=0
scene.render.use_border=False
scene.render.pixel_aspect_x=scene.render.pixel_aspect_y=1
scene.view_settings.view_transform="AgX"
scene.view_settings.exposure=0
scene.view_settings.gamma=1
scene.world=bpy.data.worlds.new("Graphite")
scene.world.color=(.075,.095,.12)
for ob in scene.objects:
    if ob.type=="LIGHT":
        ob.hide_render=True

def place(data,center,offset):
    ob=bpy.data.objects.new(data.name,data)
    scene.collection.objects.link(ob)
    ob.location=Vector(center)+Vector(offset)
    ob.rotation_euler=(-Vector(offset)).to_track_quat("-Z","Y").to_euler()
    return ob

center=(0,-.0925,.083)
scene.camera=cam=place(bpy.data.cameras.new("Side"),center,(.38,0,0))
cam.data.type="ORTHO"
cam.data.clip_start=.001
cam.data.clip_end=5
cam.data.ortho_scale=.082
scene.render.resolution_x,scene.render.resolution_y=420,600
key=place(bpy.data.lights.new("Strip","AREA"),center,(.155,-.225,.128))
key.data.shape="RECTANGLE"
key.data.size=.067
key.data.size_y=.28
key.data.energy=2.5
fill=place(bpy.data.lights.new("Rim","AREA"),center,(-.1,.19,.185))
fill.data.shape="RECTANGLE"
fill.data.size=.1
fill.data.size_y=.2
fill.data.energy=4.5
front=place(bpy.data.lights.new("Fill","AREA"),center,(.28,.2,.2))
front.data.shape="DISK"
front.data.size=.29
front.data.energy=2.8

def shoot(label):
    path=dest/(label+".png")
    assert not path.exists()
    scene.render.filepath=str(path)
    assert "FINISHED" in bpy.ops.render.render(write_still=True)
    assert path.is_file()

if mode not in ("half","spot"):
    shoot("finish")
if mode=="release":
    key.location.y+=.38
    key.rotation_euler=(Vector(center)-key.location).to_track_quat("-Z","Y").to_euler()
    shoot("other-light")
    cam.location=(.79,-.29,.34)
    cam.rotation_euler=(Vector((0,-.045,.12))-cam.location).to_track_quat("-Z","Y").to_euler()
    scene.render.resolution_x,scene.render.resolution_y=760,480
    cam.data.ortho_scale=.5
    front.data.energy=3
    scene.view_settings.exposure=-.7
    shoot("drill")
    scene.view_settings.exposure=0
    cam.location=(.38,-.0925,.083)
    cam.rotation_euler=Vector((-.38,0,0)).to_track_quat("-Z","Y").to_euler()
    cam.data.ortho_scale=.082
    scene.render.resolution_x,scene.render.resolution_y=420,600

# In-memory only. Red is the actual roughness output, green the gated weight,
# blue the real FACE exclusion. Read untransformed PNG bytes at interior probes.
scene.view_settings.view_transform="Raw"
scene.cycles.samples=2
scene.cycles.max_bounces=0
scene.cycles.use_denoising=False
guard=root.nodes.new("ShaderNodeAttribute")
guard.attribute_name="grip.guard"
rgb=root.nodes.new("ShaderNodeCombineXYZ")
for i,s in enumerate((stack.outputs["Roughness"],stack.outputs["W:grip"],guard.outputs["Fac"])):
    root.links.new(s,rgb.inputs[i])
emission=root.nodes.new("ShaderNodeEmission")
root.links.new(rgb.outputs[0],emission.inputs["Color"])
root.links.new(emission.outputs[0],root.nodes["output"].inputs["Surface"])
if mode!="spot":
    shoot("fields")
# A point read on the gradient cannot be inferred from a full-frame pixel.
# Centre the orthographic camera on the actual projected texel in world space.
xyz=Vector(tuple(float(x)/1000 for x in probe))
assert len(xyz)==3 and xyz.x>0
cam.location=xyz+Vector((.38,0,0))
cam.data.ortho_scale=.00047
scene.render.resolution_x=scene.render.resolution_y=47
scene.cycles.samples=8
shoot("spot")
report["spot_mm"]=list(map(float,probe))
with (dest/"native.json").open("x",encoding="utf8") as f:
    json.dump(report,f,indent=2)
