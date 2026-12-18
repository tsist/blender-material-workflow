"""Shared measurement stage for offline Blender processes."""
from pathlib import Path
import bpy
from mathutils import Vector
from common import check, encode, HOST


def host():
    check(bpy.app.background and not bpy.app.online_access, "BACKGROUND_OFFLINE_REQUIRED")
    check(".".join(map(str, bpy.app.version)) + " " + bpy.app.build_hash.decode() == HOST, "HOST")
    bpy.context.preferences.filepaths.save_version = 0


def geometry(obj, uv):
    mesh = obj.data
    check(obj.type == "MESH" and not obj.modifiers and not mesh.shape_keys and
          not mesh.has_custom_normals and not any(p.use_smooth for p in mesh.polygons),
          "STATIC_FLAT_MESH_ONLY")
    check(uv in mesh.uv_layers and 0 < len(mesh.polygons) <= 8192 and len(mesh.loops) <= 24576,
          "UV_OR_MESH_LIMIT")
    matrix = obj.matrix_world
    check(matrix.to_3x3().determinant() > 0, "MIRRORED_TRANSFORM")
    check(all(matrix[i][j] == int(i == j) for i in range(3) for j in range(3)),
          "APPLY_ROTATION_SCALE_FIRST")
    mesh.calc_loop_triangles()
    return dict(object=obj.name, location=list(matrix.translation), uv_name=uv,
                vertices=[list(v.co) for v in mesh.vertices],
                faces=[list(f.vertices) for f in mesh.polygons],
                uv=[list(x.uv) for x in mesh.uv_layers[uv].data],
                triangles=[list(f.loops) for f in mesh.loop_triangles],
                corner_normals=[list(x.vector) for x in mesh.corner_normals])


def check_geometry(obj, geo):
    actual = geometry(obj, geo["uv_name"])
    for key in actual:
        check(encode(actual[key]) == encode(geo[key]), "GEOMETRY_DIFFERENCE " + key)


def select(obj, uv):
    obj.data.uv_layers.active = obj.data.uv_layers[uv]
    obj.data.uv_layers[uv].active_render = True
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    bpy.context.view_layer.update()


def point(obj, p):
    obj.rotation_euler = (p - obj.location).to_track_quat("-Z", "Y").to_euler()


def stage(scene, obj):
    bpy.context.view_layer.update()
    scene.unit_settings.system = "METRIC"
    scene.unit_settings.scale_length = 1
    world = scene.world = bpy.data.worlds.new("Neutral")
    world.color = (0.28, 0.28, 0.28)
    r = scene.render
    r.engine = "CYCLES"
    r.threads_mode = "FIXED"
    r.threads = 2
    r.resolution_percentage = 100
    r.resolution_x = r.resolution_y = 352
    r.image_settings.file_format = "PNG"
    r.image_settings.color_mode = "RGBA"
    r.image_settings.color_depth = "8"
    r.film_transparent = True
    r.dither_intensity = 0
    r.filepath = "//preview"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 16
    scene.cycles.max_bounces = 3
    scene.cycles.seed = 13
    scene.cycles.use_adaptive_sampling = False
    scene.cycles.use_denoising = False
    scene.eevee.taa_render_samples = 16
    scene.view_settings.view_transform = "AgX"
    scene.view_settings.look = "None"
    size = max(obj.dimensions)
    center = obj.matrix_world @ (sum((Vector(c) for c in obj.bound_box), Vector()) / 8)
    def add(data, xyz):
        node = bpy.data.objects.new(data.name, data)
        scene.collection.objects.link(node)
        node.location = center + Vector(xyz) * size
        point(node, center)
        return node
    cam = bpy.data.cameras.new("Compare")
    scene.camera = add(cam, (1.05, -3.1, 0.69))
    cam.type = "ORTHO"
    cam.ortho_scale = size * 1.19
    for name, pos, power, width in [("Key", (-0.65, -1.2, 1.26), 68, 0.94),
                                    ("Rim", (1.35, -0.1, 0.55), 34, 0.65)]:
        data = bpy.data.lights.new(name, "AREA")
        data.energy = power * size**2
        data.shape = "DISK"
        data.size = width * size
        add(data, pos)
    bpy.context.view_layer.update()


def setup_record(scene):
    def record(o):
        return dict(position=list(o.location), angles=list(o.rotation_euler))
    r = scene.render
    return dict(camera=dict(record(scene.camera), scale=scene.camera.data.ortho_scale),
                lights=[dict(record(o), watts=o.data.energy, size=o.data.size)
                        for o in scene.objects if o.type == "LIGHT"],
                world=list(scene.world.color), view=scene.view_settings.view_transform,
                look=scene.view_settings.look, exposure=scene.view_settings.exposure,
                gamma=scene.view_settings.gamma, size=[r.resolution_x, r.resolution_y],
                samples=[scene.cycles.samples, scene.eevee.taa_render_samples],
                seed=scene.cycles.seed, bounces=scene.cycles.max_bounces)


def render(scene, dest, *, engines=("CYCLES", "BLENDER_EEVEE"), repeat=False):
    dest = Path(dest)
    dest.mkdir()
    key = next(o for o in scene.objects if o.type == "LIGHT" and o.name.startswith("Key"))
    obj = next(o for o in scene.objects if o.type == "MESH")
    old = key.location.copy(), key.rotation_euler.copy()
    center = obj.matrix_world @ (sum((Vector(c) for c in obj.bound_box), Vector()) / 8)
    records = {}
    try:
        for light in ("upper", "lower"):
            if light == "lower":
                key.location.z = 2*center.z - old[0].z
                point(key, center)
            bpy.context.view_layer.update()
            records[light] = setup_record(scene)
            for engine in engines:
                scene.render.engine = engine
                tag = "cycles" if engine == "CYCLES" else "eevee"
                for suffix in (("", "-repeat") if repeat and light == "upper" else ("",)):
                    result = bpy.ops.render.render()
                    check("FINISHED" in result, "RENDER_FAILED")
                    target = dest / (tag + "-" + light + suffix + ".png")
                    bpy.data.images["Render Result"].save_render(str(target), scene=scene)
                    check(target.is_file(), "NO_RENDER")
    finally:
        key.location, key.rotation_euler = old
        scene.render.engine = "CYCLES"
        bpy.context.view_layer.update()
    return records
