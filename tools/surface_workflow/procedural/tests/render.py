"""Stock readback. Only a relocated packed file is supplied to this process."""
from pathlib import Path
import hashlib
import json
import os
import sys

import bpy
from mathutils import Vector

file, label = sys.argv[-2:]
assert not any("surface_workflow" in k for k in sys.modules)
assert bpy.app.background and bpy.app.build_hash == b"02f0899d78e3" and not bpy.app.online_access
assert not bpy.context.preferences.filepaths.use_scripts_auto_execute
folder = Path.cwd()


def hash_of(path):
    with open(path,"rb") as f:
        return hashlib.file_digest(f,"sha256").hexdigest()


source = hash_of(file)
bpy.ops.wm.open_mainfile(filepath=file,load_ui=False,use_scripts=False)
scene = bpy.context.scene
a = "Coupling" in scene.objects
obj = scene.objects["Coupling" if a else "Seal"]
mat = obj.material_slots[0].material
group = next((n for n in mat.node_tree.nodes if n.type=="GROUP"),None)
assert bool(group) == (label != "receiver")
tree = group.node_tree if group else mat.node_tree
images = {}
for n in tree.nodes:
    if n.type=="TEX_IMAGE":
        im = n.image
        assert im.packed_file and min(im.size)>0 and im.has_data and not Path(bpy.path.abspath(im.filepath)).exists()
        images[im.name] = hashlib.sha256(im.packed_file.data).hexdigest()
assert len(obj.data.uv_layers)==int(not a)
assert not a or not any(n.type=="UVMAP" for n in tree.nodes)
measure = dict(pid=os.getpid(),file=Path(file).name,source_sha256=source,packed_images=images,
               build=bpy.app.build_hash.decode(), object=obj.name,frames={},scale=list(obj.scale),
               matrix=[list(x) for x in obj.matrix_world],uv=list(obj.data.uv_layers.keys()))
cam = bpy.data.cameras.new("Readback")
camera = bpy.data.objects.new("Readback",cam)
scene.collection.objects.link(camera)
scene.camera = camera
cam.type = "ORTHO"
cam.ortho_scale, cam.clip_start, cam.clip_end = .158,.001,3.
center = obj.matrix_world.translation
camera.location = center+Vector((.14,-.26,.235))
camera.rotation_euler = (center-camera.location).to_track_quat("-Z","Y").to_euler()
world = bpy.data.worlds.new("Neutral")
scene.world = world
world.color = (.13,.14,.16)
for i,(direction,power,color) in enumerate([((-.14,-.1,.17),.75,(1,.93,.8)),
                ((.14,.09,.115),.86,(.68,.85,1)), ((.13,-.18,.03),.18,(.72,.86,1))]):
    lamp = bpy.data.lights.new("Panel","AREA")
    lamp.energy, lamp.color, lamp.shape, lamp.size = power,color,"DISK",.17
    light = bpy.data.objects.new("Panel",lamp)
    scene.collection.objects.link(light)
    light.location = center+Vector(direction)
    light.rotation_euler = (-Vector(direction)).to_track_quat("-Z","Y").to_euler()
scene.render.threads_mode, scene.render.threads = "FIXED", 2
scene.render.resolution_percentage = 100
scene.render.engine="CYCLES"
scene.cycles.device="CPU"
scene.cycles.seed=14
scene.cycles.use_denoising=scene.cycles.use_adaptive_sampling=False
scene.render.image_settings.file_format = "PNG"
scene.render.image_settings.color_mode = "RGB"
scene.render.image_settings.color_depth = "8"
scene.render.film_transparent = True


def render(key, n, samples):
    path = folder/(key+".png")
    assert not path.exists()
    scene.render.resolution_x = scene.render.resolution_y = n
    scene.render.filepath = str(path)
    scene.cycles.samples = samples
    assert "FINISHED" in bpy.ops.render.render(write_still=True)
    measure["frames"][key] = dict(sha256=hash_of(path),samples=samples,width=n,engine=scene.render.engine,
                             camera=[list(x) for x in camera.matrix_world],ortho=cam.ortho_scale,
                             transform=scene.view_settings.view_transform)


scene.view_settings.view_transform = "AgX"
scene.cycles.use_denoising=True
scene.cycles.denoising_use_gpu=False
scene.cycles.denoiser="OPENIMAGEDENOISE"
render("beauty",512,28)
scene.cycles.use_denoising=False
if label in ("patch","mixed","image","receiver"):
    scene.render.engine="BLENDER_EEVEE"
    scene.eevee.taa_render_samples=12
    render("eevee",512,12)
    scene.render.engine="CYCLES"

if label == "receiver":
    assert source==hash_of(file) and len(images)==3
    assert not any("surface_workflow" in k for k in sys.modules)
    measure["extension_loaded"] = False
    with (folder/"stock.json").open("x",encoding="utf8") as f:
        json.dump(measure,f,indent=2)
    sys.exit(0)

# All probes below use disposable in-memory connections. Never save a probe.
scene.view_settings.view_transform = "Raw"
scene.render.dither_intensity = 0.
scene.render.filter_size = .1
scene.cycles.max_bounces=0
root = mat.node_tree
output = next(n for n in root.nodes if n.type=="OUTPUT_MATERIAL")
emitter = root.nodes.new("ShaderNodeEmission")
root.links.new(emitter.outputs[0],output.inputs["Surface"])
def probe(output,key,n):
    root.links.new(group.outputs[output],emitter.inputs["Color"])
    render(key,n,3)

# Align measurement view to object axes. World gravity stays fixed.
rot = obj.matrix_world.to_quaternion()
camera.rotation_euler = rot.to_euler()
camera.location = center + rot @ Vector((0,0,.38))
cam.ortho_scale = .15
for ob in scene.objects:
    if ob.type=="MESH" and ob != obj:
        ob.hide_render=True
for s in list(obj.material_slots)[1:]:
    s.material.node_tree.nodes.clear()
probe("W:dust","weight",448)
if "ink" in group.inputs.keys():
    probe("W:ink","ink",448)
    probe("Base Color","base",448)
if label in ("pure","patch","refresh","mixed","seed"):
    # Physical 30 mm coupon with the same object transform, coordinate origin
    # and graph. Rotate the camera with it. Grain should match down to sampling.
    obj.hide_render=True
    plane = bpy.data.meshes.new("Gauge")
    x,y = [.015/s for s in obj.scale[:2]]
    plane.from_pydata([(-x,-y,0),(x,-y,0),(x,y,0),(-x,y,0)],[],[(0,1,2,3)])
    gauge = bpy.data.objects.new("Gauge",plane)
    scene.collection.objects.link(gauge)
    gauge.matrix_world = obj.matrix_world.copy()
    plane.materials.append(mat)
    cam.ortho_scale=.024
    tree.interface.new_socket(name="Grain",in_out="OUTPUT",socket_type="NodeSocketFloat")
    tree.links.new(tree.nodes["field:grain"].outputs[0],tree.nodes["out"].inputs["Grain"])
    probe("Grain","gauge",192)
    axis = tree.nodes["object_mm"].inputs[1].default_value
    rate = tree.nodes["rate:grain"].inputs[1].default_value
    measure["period_mm"]=[1000*s/axis[i]/rate[i] for i,s in enumerate(obj.scale)]
assert source==hash_of(file)
assert not any("surface_workflow" in k for k in sys.modules)
measure["extension_loaded"] = False
with (folder/"stock.json").open("x",encoding="utf8") as f:
    json.dump(measure,f,indent=2)
