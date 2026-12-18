"""Generate a test-only independent 10-image input and a neutral, three-part bench."""
import argparse
import json
import math
from pathlib import Path
import struct
import sys
import zlib

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from isolated import check_host, discover, launch, new_root, sha, write_json


def chunk(kind, data):
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))


def texel(key, x, y):
    # 64 logical columns and rows. y=0 at the bottom of the texture (UV convention).
    if key == "pH":
        return struct.pack(">H", 31003 + 61*x + 13*y)
    if key == "gM":
        return bytes([0 if x < 21 else 128 if x < 43 else 255])
    if key == "gR":
        return bytes((25, 25, 25, 255))
    if key == "chip":
        chip = 255 if x < 7 and y > 14 else 128 if 7 <= x < 10 and y > 14 else 0
        return bytes((chip, 0, 0, 255))
    if key == "pC":
        return bytes((36+x//4, 87+y//2, 127+x//3, 255))
    if key == "sC":
        return bytes((187+y//4, 177+x//4, 164, 255))
    if key == "pO":
        return bytes((235-y//2, 160+y//2, 0, 255))
    if key == "sO":
        return bytes((206+x//2, 62+y//3, 255, 255))
    if key in ("pN", "sN"):
        ny = (14 if key == "pN" else 21) * (1 if y > 31 else -1)
        nx = 8 if x < 32 else -8
        nz = round(127.5 + math.sqrt(127.5**2 - nx*nx - ny*ny))
        return bytes((128+nx, 128+ny, nz, 255))
    raise ValueError(key)


def png(image, n):
    key = image["id"]
    color_type = 0 if key in ("gM", "pH") else 6
    ihdr = struct.pack(">IIBBBBB", n, n, image["bits"], color_type, 0, 0, 0)
    columns = [((2*i+1)*32)//n for i in range(n)]
    rows = {}
    encoder = zlib.compressobj(level=5)
    data = bytearray()
    for y in reversed(columns):
        if y not in rows:
            line = [texel(key, x, y) for x in range(64)]
            rows[y] = b"\0" + b"".join(line[x] for x in columns)
        data.extend(encoder.compress(rows[y]))
    data.extend(encoder.flush())
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr)
            + chunk(b"IDAT", bytes(data)) + chunk(b"IEND", b""))


def build(out):
    import bpy
    from mathutils import Vector
    context = check_host(bpy)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.name = "Bench"
    scene.unit_settings.system = "METRIC"
    scene.unit_settings.scale_length = 1
    scene.world = bpy.data.worlds.new("Studio")
    scene.world.color = (0.32, 0.32, 0.32)
    scene.render.resolution_x = 1152
    scene.render.resolution_y = 432
    scene.render.resolution_percentage = 100
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 8
    scene.cycles.use_denoising = False
    scene.render.filepath = "//preview"
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"
    scene.view_settings.view_transform = "AgX"

    def add(name, data, location):
        obj = bpy.data.objects.new(name, data)
        scene.collection.objects.link(obj)
        obj.location = location
        return obj

    # Three shallow hard cases. Front, back, bevels and walls have disjoint UV islands.
    for idx, key in enumerate("ABC"):
        name = "Case_" + key
        waist, shoulder = [(0.57, 0.61), (0.37, 0.53), (0.72, 0.39)][idx]
        side = [(0.81, -0.82), (0.94, -0.69), (0.94, shoulder),
                (0.82, shoulder+0.12), (waist+0.045, shoulder+0.12),
                (waist, 0.80), (waist-0.06, 0.86)]
        profile = side + [(-x, z) for x, z in reversed(side)]
        count = len(profile)
        rings = [(0.91, -0.155), (0.934, -0.150), (0.98, -0.126),
                 (1.0, -0.091), (1.0, 0.115), (0.96, 0.15)]
        verts = [(x*scale, depth, z*scale) for scale,depth in rings for x,z in profile]
        faces = [tuple(range(count))]
        uvs = [[(0.5 + x*0.50, 0.57 + z*0.46) for x,z in profile]]
        for k in range(len(rings)-1):
            for i in range(count):
                j = (i+1) % count
                first, nxt = k*count, (k+1)*count
                faces.append((first+i, nxt+i, nxt+j, first+j))
                u, v = 0.015+0.97*i/count, 0.012+0.012*k
                u1, v1 = u+0.97/count, v+0.012
                uvs.append([(u,v1), (u,v), (u1,v), (u1,v1)])
        faces.append(tuple(reversed(range(len(verts)-count, len(verts)))))
        uvs.append([(0.5-x*0.49, 0.113+z*0.033) for x,z in reversed(profile)])
        mesh = bpy.data.meshes.new(name + "_Body")
        mesh.from_pydata(verts, [], faces)
        mesh.update()
        uv = mesh.uv_layers.new(name="FinishUV")
        for poly, points in zip(mesh.polygons, uvs, strict=True):
            for loop, pair in zip(poly.loop_indices, points, strict=True):
                uv.data[loop].uv = pair
        finish = mesh.attributes.new("Finish", "BOOLEAN", "FACE")
        finish.data.foreach_set("value", [True] * len(faces))
        mesh.materials.append(None)
        add(name, mesh, ((idx-1)*2.16, 0, 0))
        if mesh.validate() or mesh.polygons[0].normal.y > -0.999:
            raise ValueError("Invalid profile or front winding")

    camera = add("Front", bpy.data.cameras.new("Front"), (0, -10, 0))
    camera.rotation_euler = (math.pi/2, 0, 0)
    camera.data.type = "ORTHO"
    camera.data.ortho_scale = 6.85
    scene.camera = camera
    for name, pos, size, height, energy in [
            ("Softbox", (-2.7, -4.2, 2.2), 5.4, 3.3, 470),
            ("Strip", (3.5, -3.4, -1.9), 3.3, 1.8, 265),
            ("Top", (0.2, 0.8, 3.6), 7.1, 1.7, 360)]:
        lamp = add(name, bpy.data.lights.new(name, "AREA"), pos)
        lamp.data.shape, lamp.data.size, lamp.data.size_y = "RECTANGLE", size, height
        lamp.data.energy = energy
        lamp.rotation_euler = (-Vector(pos)).to_track_quat("-Z", "Y").to_euler()
    scene.view_layers[0].objects.active = scene.objects["Case_A"]
    scene.objects["Case_A"].select_set(True)
    path = out/"fixture.blend"
    if path.exists() or bpy.utils.blend_paths(absolute=True, packed=False):
        raise RuntimeError("File occupied or dependencies found")
    if "FINISHED" not in bpy.ops.wm.save_as_mainfile(filepath=str(path), compress=True):
        raise RuntimeError("Save failed")
    write_json(out/"fixture-host.json", context)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True)
    parser.add_argument("--size", type=int, default=64)
    args = parser.parse_args()
    if not 16 <= args.size <= 2048:
        parser.error("size must be 16..2048")
    blender = discover()
    src = Path(__file__).with_name("intake-template.json")
    manifest = json.loads(src.read_bytes())
    manifest["sampling"]["size_px"] = [args.size, args.size]
    out = new_root(args.out)
    assets = out/"A"
    assets.mkdir()
    for image in manifest["images"]:
        path = assets/image["file"]
        if path.resolve().parent != assets or path.suffix != ".png":
            raise ValueError("Invalid image path")
        with path.open("xb") as stream:
            stream.write(png(image, args.size))
    write_json(out/"intake.json", manifest)
    launch(blender, out, __file__, "fixture")
    hashes = {p.relative_to(out).as_posix():sha(p) for p in
              [out/"intake.json", out/"fixture.blend", *sorted(assets.iterdir())]}
    write_json(out/"hashes.json", hashes)
    print(out)
    print(hashes["fixture.blend"])


if __name__ == "__main__":
    if "bpy" in sys.modules and "--" in sys.argv:
        build(Path(sys.argv[sys.argv.index("--")+2]))
    else:
        main()
