"""Stock Blender B1 acceptance probe. No project extension is imported.

python -B guard.py --candidate <B1 layers candidate.blend> --out <new absolute directory>

Requires the original grip/trial03 B1 fixture and its specification. Render the actual
material before temporarily probing the BSDF roughness wire, face guard and stack weight.
"""
from array import array
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import sys

SCRIPT = Path(__file__).resolve()
ROOT = SCRIPT.parents[4]
FIXTURE = ROOT/"runtime/audit/material-b2-grip-20261217/trial03"
BASE, POLISHED, EPS = 0.34, 0.15, 2e-5


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def write(path, value):
    with path.open("x", encoding="utf8") as f:
        json.dump(value, f, indent=2, ensure_ascii=False, allow_nan=False)
        f.write("\n")


def read(path):
    return json.loads(path.read_bytes())


def inspect(bpy, path, spec):
    result = bpy.ops.wm.open_mainfile(filepath=str(path), load_ui=False, use_scripts=False)
    require("FINISHED" in result and Path(bpy.data.filepath).resolve() == path,
            "Failed to open the requested file")
    require(not bpy.app.online_access and not bpy.context.preferences.filepaths.use_scripts_auto_execute,
            "Not in offline factory session")
    scene = bpy.context.scene
    obj = scene.objects["Case_B"]
    data = obj.data
    require(obj.type == "MESH" and not obj.modifiers and not data.shape_keys
            and not obj.hide_render and obj.visible_camera
            and scene.unit_settings.scale_length == 1 and scene.frame_current == 1,
            "Expected static visible B1 at the original scale and frame")
    fields = {}
    for role in ("guard","contact","add","erase","coverage"):
        attr = data.attributes[spec["bindings"][role]]
        require(attr.domain == "FACE" and attr.data_type == "FLOAT", f"Wrong field: {role}")
        fields[role] = [v.value for v in attr.data]
    geometry = {"coordinates":[list(obj.matrix_world @ v.co) for v in data.vertices],
                "faces":[[list(p.vertices),p.material_index] for p in data.polygons],
                "uv":[list(p.vector) for p in data.uv_layers[spec["uv"]].uv], "fields":fields}
    return obj, hashlib.sha256(json.dumps(geometry, allow_nan=False).encode()).hexdigest()


def render(bpy, scene, out, name, camera, *, diagnostics=False):
    width, height, span, x, z = camera
    scene.camera.data.ortho_scale = span/1000
    scene.camera.location = (x/1000, -0.2, z/1000)
    scene.render.resolution_x, scene.render.resolution_y = width, height
    scene.cycles.samples = 1 if diagnostics else 12
    scene.cycles.max_bounces = 0 if diagnostics else 3
    scene.cycles.use_denoising = not diagnostics
    scene.view_settings.view_transform = "Raw" if diagnostics else "AgX"
    settings = scene.render.image_settings
    settings.file_format = "OPEN_EXR" if diagnostics else "PNG"
    settings.color_mode = "RGB"
    settings.color_depth = "32" if diagnostics else "8"
    path = out/(name+(".exr" if diagnostics else ".png"))
    require(not path.exists(), "Occupied render output")
    scene.render.filepath = str(path)
    require("FINISHED" in bpy.ops.render.render(write_still=True), "Failed render")
    image = bpy.data.images.load(str(path), check_existing=False)
    require(list(image.size) == [width,height] and image.channels >= 3, "Unexpected frame")
    if diagnostics:
        settings.file_format, settings.color_depth = "PNG", "8"
        png = path.with_suffix(".png")
        require(not png.exists(), "Occupied PNG")
        image.save_render(str(png), scene=scene)
    else:
        image.colorspace_settings.name = "Non-Color"  # Read displayed PNG codes verbatim.
    pixels = array("f", [0.0])*(width*height*image.channels)
    image.pixels.foreach_get(pixels)

    def sample(i,j):
        require(0 <= i < width and 0 <= j < height, "Pixel outside frame")
        offset = (j*width+i)*image.channels
        rgb = list(pixels[offset:offset+3])
        require(all(math.isfinite(v) for v in rgb), "Non-finite render sample")
        return rgb
    return sample


def worker(candidate, out):
    import bpy
    from mathutils import Vector
    addons = sorted(a.module for a in bpy.context.preferences.addons)
    require(bpy.app.background and bpy.app.version == (5,3,0)
            and bpy.app.build_hash == b"02f0899d78e3" and not bpy.app.online_access
            and not any("workflow" in name or name.startswith("bl_ext.user") for name in addons),
            "Expected the project's stock offline Blender 5.3.0")
    spec = read(FIXTURE/"B1.spec.json")
    require(spec["uv"] == "FinishUV" and spec["size"] == [512,512] and
            spec["bindings"]["guard"] == "B1.guard", "Wrong B1 spec")
    _, expected = inspect(bpy, FIXTURE/"B1.blend", spec)
    obj, actual = inspect(bpy, candidate, spec)
    require(expected == actual, "Target geometry, UV, slot ownership or face attributes differ from B1")
    mat = obj.material_slots[0].material
    tree = mat.node_tree
    output = tree.get_output_node("CYCLES").inputs["Surface"]
    shader = output.links[0].from_node
    require(shader.type == "BSDF_PRINCIPLED" and not shader.mute, "Expected the live root BSDF")
    rough = shader.inputs["Roughness"].links[0].from_socket
    stack, = [n for n in tree.nodes if n.get("sl_key") == "stack"]
    require(rough == stack.outputs["Roughness"] and not stack.mute, "Unexpected consumer wire")
    weight = stack.outputs["W:grip"]

    scene = bpy.context.scene
    for other in scene.objects:
        if other != obj:
            other.hide_render = True
    scene.world = bpy.data.worlds.new("Neutral")
    scene.world.node_tree.nodes.get("Background").inputs[0].default_value = (0.12,0.12,0.12,1)
    for i, (pos, w, h, watts) in enumerate((
            ((-.057,-.145,.16), .048, .13, .38), ((.067,-.132,.143), .023, .09, .15))):
        lamp = bpy.data.objects.new("Strip", bpy.data.lights.new("Box", "AREA"))
        scene.collection.objects.link(lamp)
        lamp.location = pos
        lamp.rotation_euler = (Vector((0,-.04,.143))-lamp.location).to_track_quat("-Z","Y").to_euler()
        lamp.data.shape = "RECTANGLE"
        lamp.data.size, lamp.data.size_y, lamp.data.energy = w, h, watts
    cam = bpy.data.objects.new("Probe", bpy.data.cameras.new("Probe"))
    scene.collection.objects.link(cam)
    cam.data.type, cam.data.clip_start = "ORTHO", .001
    cam.rotation_euler = (math.pi/2,0,0)
    scene.camera = cam
    scene.render.engine = "CYCLES"
    scene.render.resolution_percentage = 100
    scene.render.pixel_aspect_x = scene.render.pixel_aspect_y = 1
    scene.render.dither_intensity = 0
    scene.render.use_compositing = scene.render.use_sequencer = scene.render.use_border = False
    scene.cycles.device = "CPU"
    scene.cycles.denoiser = "OPENIMAGEDENOISE"
    scene.cycles.pixel_filter_type = "BOX"
    handle = (960,320,144,0,143.1)
    frame = render(bpy, scene, out, "grip", handle)
    # Wire diagnostics only in memory. The tested material is never saved.
    flag = tree.nodes.new("ShaderNodeAttribute")
    flag.attribute_type, flag.attribute_name = "GEOMETRY", "B1.guard"
    comb = tree.nodes.new("ShaderNodeCombineColor")
    comb.mode = "RGB"
    for i,socket in enumerate((rough,flag.outputs["Fac"],weight)):
        tree.links.new(socket, comb.inputs[i])
    em = tree.nodes.new("ShaderNodeEmission")
    tree.links.new(comb.outputs[0], em.inputs[0])
    tree.links.new(em.outputs[0], output)
    fields = render(bpy, scene, out, "fields", handle, diagnostics=True)
    edge = render(bpy, scene, out, "boundary", (240,48,.6,24.4,133.5), diagnostics=True)

    row = [edge(i,24) for i in range(240)]
    protected = [i for i,(_,g,_) in enumerate(row) if abs(g-1) <= EPS]
    valid = [i for i,(_,g,_) in enumerate(row) if abs(g) <= EPS]
    leaks = [i for i in protected if abs(row[i][0]-BASE) > EPS or abs(row[i][2]) > EPS]
    lost = [i for i in valid if abs(row[i][0]-POLISHED) > EPS or abs(row[i][2]-1) > EPS]
    shape_ok = (119 <= len(protected) <= 121 and protected == list(range(len(protected)))
                and valid == list(range(len(protected),240)))
    samples = {}
    # Analytic expected weights from the B1 test intent, independent of the exported mask.
    for name, x, code in (("outside",-0.45,0), ("zero",-0.35,0), ("added",-0.25,166),
                          ("half",-0.15,128), ("full",.05,255), ("guard",.15,0),
                          ("erased",.25,64)):
        i,j = int(480+122*x/.15),160
        r,g,w = fields(i,j)
        expected_r = BASE+(POLISHED-BASE)*code/255
        samples[name] = {"xy":[i,j],"roughness":r,"guard":g,"weight":w,"weight_code":code,
                         "expected_roughness":expected_r,
                         "beauty_rgb8":[round(v*255) for v in frame(i,j)],
                         "pass":abs(r-expected_r)<=EPS and abs(g-int(name=="guard"))<=EPS
                                and abs(w-code/255)<=EPS}
    observed = {tuple(v["beauty_rgb8"]) for v in samples.values()}
    ok = shape_ok and not leaks and not lost and all(v["pass"] for v in samples.values()) and len(observed)>1
    report = {"ok":ok, "host":{"build":bpy.app.build_hash.decode(),"addons":addons,
              "offline":not bpy.app.online_access,"autoexec":False,"pid":os.getpid()},
              "target":"Case_B", "slot":0, "material":mat.name, "geometry_digest":actual,
              "channels":["BSDF Roughness","B1.guard","W:grip"],"samples":samples,
              "boundary":{"center_world_xz_mm":[24.4,133.5], "pixel_width_mm":.0025, "y_from_bottom":24,
                          "protected_count":len(protected),"valid_count":len(valid),"partition_ok":shape_ok,
                          "leaks":leaks,"lost":lost,"row":row},
              "scope":"B1 local front grip and one boundary scanline. Native Cycles CPU only.",
              "frames":{p.name:digest(p) for p in out.iterdir() if p.suffix in (".exr",".png")}}
    write(out/"observations.json",report)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidate",type=Path,required=True)
    parser.add_argument("--out",type=Path,required=True)
    args = parser.parse_args()
    candidate = args.candidate.resolve(strict=True)
    require(candidate.suffix.lower() == ".blend" and args.out.is_absolute(),
            "Expected a saved candidate and a new absolute output directory")
    originals = read(FIXTURE/"sources.json")["inputs"]
    frozen = {n:digest(FIXTURE/n) for n in ("B1.blend","B1.spec.json")}
    require(all(originals[k] == v for k,v in frozen.items()), "Original B1 fixture changed")
    before = digest(candidate)
    shell = shutil.which("pwsh") or shutil.which("powershell")
    discover = ("[Console]::OutputEncoding=[Text.Encoding]::UTF8; "
                "$d = & .\\blenderctl.ps1 discover | ConvertFrom-Json; "
                "if (!$d.ok){throw 'discover failed'}; $d.data.selected_blender | ConvertTo-Json -Compress")
    cfg = json.loads(subprocess.check_output([shell,"-NonInteractive","-Command",discover],
                                             cwd=ROOT,timeout=90))
    require(cfg["version"]=="5.3.0", "Wrong Blender")
    out = args.out.resolve()
    out.mkdir(parents=True,exist_ok=False)
    work = out/"host"
    work.mkdir()
    env = {k:v for k,v in os.environ.items() if not k.startswith(
           ("BLENDER_USER_","BLENDER_SYSTEM_","PYTHONPATH","PYTHONHOME"))}
    env.update(BLENDER_USER_RESOURCES=str(work),BLENDER_USER_CONFIG=str(work/"config"),
               BLENDER_USER_SCRIPTS=str(work/"scripts"),TEMP=str(work),TMP=str(work),PYTHONDONTWRITEBYTECODE="1")
    cmd = [cfg["file"],"--background","--factory-startup","--disable-autoexec","--offline-mode",
           "--python-exit-code","1","--python",str(SCRIPT),"--",str(candidate),str(out)]
    log = out/"blender.log"
    with log.open("xb") as stream:
        result = subprocess.run(cmd,cwd=work,env=env,stdout=stream,stderr=subprocess.STDOUT,timeout=300)
    require(digest(candidate)==before and all(digest(FIXTURE/k)==v for k,v in frozen.items()),
            "Candidate or source changed")
    if result.returncode:
        raise RuntimeError(log.read_bytes()[-1600:].decode("utf8",errors="replace"))
    report = read(out/"observations.json")
    require(len(report["frames"])==5 and all(digest(out/k)==v for k,v in report["frames"].items()),
            "Missing frames or changed output")
    report.update(originals=frozen,candidate_sha256=before,inputs_unchanged=True)
    write(out/"receipt.json",report)
    print(json.dumps({"ok":report["ok"],"leaks":len(report["boundary"]["leaks"]),
                      "lost":len(report["boundary"]["lost"]),"receipt":str(out/"receipt.json")}))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    if "bpy" in sys.modules and "--" in sys.argv:
        worker(*map(Path,sys.argv[sys.argv.index("--")+1:]))
    else:
        sys.exit(main())
