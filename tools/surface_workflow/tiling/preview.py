"""Temporary witnesses. Never write a preview scene into the material package."""
import bpy
import numpy as np
from mathutils import Vector
from ..jobs import require, sha
from .cycles_png import write_png


def channel_sheet(rgb, key, folder, size):
    """Diagnostic contact sheet only. Preserve the raw maps as the source of truth."""
    h, w = rgb.shape[:2]
    n = min(size, 768)
    xres = max(1, round(n*w/max(w,h)))
    yres = max(1, round(n*h/max(w,h)))
    sheet = np.empty((2*yres, 2*xres, 3), dtype=np.float32)
    # Bottom-up coordinates. The top row is repeat and half-U, bottom half-V and both.
    for x, y in ((0,1),(1,1),(0,0),(1,0)):
        ix = np.floor(((np.arange(xres)+.5)*3/xres + x*.5)*w).astype(int) % w
        iy = np.floor(((np.arange(yres)+.5)*3/yres + (1-y)*.5)*h).astype(int) % h
        sheet[y*yres:(y+1)*yres, x*xres:(x+1)*xres] = rgb[iy[:,None], ix]
    path = folder / ("channel_"+key+".png")
    write_png(path, key, sheet)
    return dict(path=str(path), sha256=sha(path), sampling="nearest", layout="repeat,U / V,UV")


def edge_crops(rgb, key, proof, review):
    """Unfiltered 64 px wrap patch, oriented as in the original map."""
    h, w = rgb.shape[:2]
    offset = np.arange(-32, 32)
    crops = {}
    for axis in ("u", "v"):
        if "local_jump" not in review[axis]["reasons"]:
            continue
        index = review[axis]["local"]["worst_index"]
        x, y = (0, index) if axis == "u" else (index, 0)
        patch = rgb[np.ix_((y+offset)%h, (x+offset)%w)]
        path = proof / f"edge_{axis}_{index}_{key}.png"
        write_png(path, key, patch)
        crops[axis] = dict(index=index, path=str(path), sha256=sha(path))
    return crops


def render(mat, folder, size, engines, span, thumbnail=False, *, recipe=None, studio=None):
    # A custom Mapping must remain on the preview sphere only. The studio
    # uses a separate planar copy so repeats and offsets are in tile units.
    if studio is not None or (recipe and ({"relief","end_projection","tangent","mapping"} & recipe.keys())):
        from .studio import photograph
        return photograph(mat, folder, size, engines, recipe, studio or {}, thumbnail)
    scene = bpy.context.scene
    bpy.ops.mesh.primitive_uv_sphere_add()
    sphere = bpy.context.object
    sphere.data.materials.append(mat)
    for face in sphere.data.polygons:
        face.use_smooth = True
    bpy.ops.mesh.primitive_plane_add()
    plane = bpy.context.object
    plane.data.materials.append(mat)
    original_name = plane.data.uv_layers.active.name
    plane.data.uv_layers.active.name = "Unrelated active UV"
    consumers = dict(sphere=sphere.data.uv_layers.active.name, plane_before=original_name,
                     plane_after=plane.data.uv_layers.active.name)
    plane.scale = (span[0]/max(span), span[1]/max(span), 1)
    require(sphere.data.uv_layers.active.active_render and plane.data.uv_layers.active.active_render and
            not sphere.modifiers and not plane.modifiers and sphere.data.uv_layers.active.name
            != plane.data.uv_layers.active.name, "expected independent default UV consumers")
    if not size:
        return [], consumers
    scene.render.resolution_x = scene.render.resolution_y = size
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"
    scene.render.use_file_extension = True
    scene.cycles.samples = 8
    scene.cycles.use_denoising = True
    scene.cycles.seed = 0
    scene.world = bpy.data.worlds.new("Neutral")
    scene.world.color = (.16,.16,.16)
    cam = bpy.data.cameras.new("Diagnostic")
    scene.camera = bpy.data.objects.new("Camera", cam)
    scene.collection.objects.link(scene.camera)
    cam.type = "ORTHO"

    def position(obj, xyz):
        obj.location = xyz
        obj.rotation_euler = (-Vector(xyz)).to_track_quat("-Z", "Y").to_euler()

    def area(power, width, height):
        data = bpy.data.lights.new("Studio", "AREA")
        data.energy = power
        data.shape, data.size, data.size_y = "RECTANGLE", width, height
        light = bpy.data.objects.new("Area", data)
        scene.collection.objects.link(light)
        return light

    key = area(370, 1.2, 3.8)
    fill = area(170, 2.5, 2.5)
    position(fill, (1.5,-1.8,4))
    result = []
    for engine in engines:
        scene.render.engine = engine
        for label, is_ball, offset, side in (("repeat",False,(0,0),-1),
                                            ("offset_u",False,(.5,0),-1),
                                            ("offset_v",False,(0,.5),-1),
                                            ("offset",False,(.5,.5),-1),
                                            ("sphere",True,None,-1),("relight",True,None,1),
                                            ("sphere_near",True,None,-1),("sphere_far",True,None,-1)):
            if thumbnail and label != "sphere":
                continue
            if label in ("sphere_near", "sphere_far"):
                sphere.data.uv_layers.active.name = "Renamed sphere UV"
                consumers["sphere_after"] = sphere.data.uv_layers.active.name
            else:
                sphere.data.uv_layers.active.name = consumers["sphere"]
            sphere.hide_render, plane.hide_render = not is_ball, is_ball
            position(scene.camera, (0,-4,0) if is_ball else (0,0,4))
            cam.ortho_scale = {"sphere_near": .86, "sphere_far": 4.5}.get(label, 2.27 if is_ball else 2.)
            position(key, (side*2.8, -2, 1.3) if is_ball else (side*3, 0, 1.6))
            if not is_ball:
                uv = plane.data.uv_layers.active.uv
                for i, loop in enumerate(plane.data.loops):
                    point = plane.data.vertices[loop.vertex_index].co
                    uv[i].vector = [(v+1)*1.5 + d for v,d in zip(point[:2],offset)]
                plane.data.update()
            path = folder / (engine.lower()+"_"+label+".png")
            scene.render.filepath = str(path)
            require("FINISHED" in bpy.ops.render.render(write_still=True), "preview failed")
            result.append(dict(path=str(path), sha256=sha(path), engine=engine, view=label))
    return result, consumers

def compare_views(before, after):
    """Read display codes only after both independent renders have finished."""
    from pathlib import Path

    def rgb(row):
        path = Path(row["path"])
        require(sha(path) == row["sha256"], "preview changed before comparison")
        im = bpy.data.images.load(str(path), check_existing=False)
        try:
            im.colorspace_settings.name = "Non-Color"
            pixels = np.empty((im.size[1], im.size[0], 4), dtype=np.float32)
            im.pixels.foreach_get(pixels.reshape(-1))
            return np.rint(pixels[..., :3]*255).astype(np.int16)
        finally:
            bpy.data.images.remove(im)

    pairs = []
    for a, b in zip(before, after, strict=True):
        require((a["engine"], a["view"]) == (b["engine"], b["view"]), "unpaired views")
        original, rebuilt = rgb(a), rgb(b)
        require(original.shape == rebuilt.shape and original.size, "preview size mismatch")
        diff = np.abs(original - rebuilt)
        # Blender pixel rows are bottom up. Report the first peak in ordinary
        # image order so readers can locate it in a PNG without conversion.
        plane=diff.max(axis=2)[::-1]
        y,x=np.unravel_index(plane.argmax(),plane.shape)
        row=plane.shape[0]-1-y
        channels=[c for c,d in zip("RGB",diff[row,x]) if d==plane[y,x] and d>0]
        pairs.append(dict(engine=a["engine"], view=a["view"], source=a["path"], rebuilt=b["path"],
                          mae_rgb8=float(diff.mean()), max_rgb8=int(plane[y,x]),
                          peak_xy_top_left=[int(x),int(y)], peak_channels=channels,
                          source_rgb8=original[row,x].tolist(), rebuilt_rgb8=rebuilt[row,x].tolist(),
                          pixels_gt8=int(np.count_nonzero(plane>8))))
    return pairs
