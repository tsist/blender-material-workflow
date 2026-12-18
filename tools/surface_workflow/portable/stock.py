"""Stock Blender readback. No Surface package imports, no authoring or UV operators."""
import array
import base64
from os.path import normpath
from pathlib import Path
import uuid
import zlib

import bpy

from guard import (AUTHOR, COPY, LAYERS, POLICY, STATE, STUDIO, TRACE, decode, digest, file_hash,
                   keys, need, png, relative, safe, trace_check)


def open_file(path, expected):
    need(file_hash(path) == expected, "FILE_CHANGED")
    status = bpy.ops.wm.open_mainfile(filepath=str(path), load_ui=False, use_scripts=False)
    need("FINISHED" in status and Path(bpy.data.filepath) == Path(path) and not bpy.data.libraries,
         "LINKED_OR_WRONG_FILE")
    bpy.context.view_layer.update()


def uv_state():
    rows = []
    for mesh in sorted(bpy.data.meshes, key=lambda m: m.name):
        layers = []
        for layer in mesh.uv_layers:
            values = array.array("f", [0]) * (2*len(layer.uv))
            layer.uv.foreach_get("vector", values)
            layers.append(dict(name=layer.name, render=layer.active_render,
                               clone=layer.active_clone, sha256=digest(values.tobytes())))
        rows.append(dict(mesh=mesh.name, active=mesh.uv_layers.active_index, layers=layers))
    return dict(meshes=rows, sha256=digest(rows))


def target(p):
    obj = bpy.context.scene.objects.get(p["object"])
    need(obj and obj.type == "MESH" and obj.data.users == 1 and len(obj.material_slots) == 1 and
         obj.material_slots[0].link == "DATA" and p["uv"] in obj.data.uv_layers, "BAD_TARGET_OR_UV")
    return obj


def properties(block, allowed=()):
    names = set(block.keys())
    for name in names:
        safe(name)
        value = block[name]
        if isinstance(value, str):
            safe(decode(value) if value.strip().startswith(("{", "[")) else value)
        elif not isinstance(value, bpy.types.Text):
            if hasattr(value, "to_dict"):
                safe(value.to_dict())
            raise ValueError("UNKNOWN_CUSTOM_PROPERTY")
    need(names == set(allowed), "UNEXPECTED_CUSTOM_PROPERTY")


def author_text(text, studio=False):
    need(text.users == 1 and not text.filepath and not text.use_module and not text.is_modified,
         "UNSAFE_AUTHOR_TEXT")
    raw = text.as_string()
    doc = decode(raw)
    if studio:
        raster = doc["family"]["record"]["raster"]
        parts = raster.pop("zlib_r8")
        count = raster["width"] * raster["height"]
        need(count == 512*512 and isinstance(parts, list) and len(parts) <= 1024 and
             all(isinstance(p, str) and len(p) <= 512 for p in parts), "BAD_RASTER")
        decoder = zlib.decompressobj()
        buf = decoder.decompress(base64.b64decode("".join(parts), validate=True), count+1)
        need(len(buf) == count and decoder.eof and not decoder.unused_data and "base_hex" not in raster,
             "BAD_RASTER_DATA")
        raster["base_hex"] = buf.hex()
    safe(doc)
    return doc


def bundle(mat, *, source=False):
    """Single v2 base + precomputed grip weight. Anything else needs its own identity policy."""
    tree = mat.node_tree
    group, = [n.node_tree for n in tree.nodes if n.type == "GROUP"]
    im, = [n.image for n in group.nodes if n.type == "TEX_IMAGE"]
    layer, studio = mat[LAYERS], mat[STUDIO]
    blocks = (mat, tree, group, im, layer, studio)
    for b in blocks:
        need(b and not b.library and not b.override_library and not b.asset_data and
             not getattr(b, "animation_data", None) and b.is_editable and
             (b.is_embedded_data and b == tree or b.users == 1), "UNSAFE_ID")
        safe(b.name)
        if b != mat:
            properties(b, ("sl_image",) if b == im else ())
    properties(mat, (LAYERS, STUDIO, STATE, AUTHOR, TRACE if source else COPY))
    for t in (tree, group):
        for n in t.nodes:
            properties(n, ("sl_key",))
            safe([n.name, n.label, getattr(n, "attribute_name", ""), getattr(n, "uv_map", "")])
            for sock in (*n.inputs, *n.outputs):
                # Built-in Blender sockets do not expose IDProperties in 5.3.
                safe(sock.name)
        for socket in t.interface.items_tree:
            safe([socket.name, getattr(socket, "description", "")])
    need(im.source == "FILE" and len(im.packed_files) == 1 and im.packed_file and not im.is_dirty and
         im.get("sl_image") == "gripWeight" and list(im.size) == [512, 512] and
         im.colorspace_settings.name == "Non-Color" and im.alpha_mode == "CHANNEL_PACKED",
         "BAD_WEIGHT")
    path = relative(im.filepath)
    need(path == relative(im.filepath_raw) == relative(im.packed_files[0].filepath), "IMAGE_PATH_DRIFT")
    payload = im.packed_file.data
    chunks = png(payload)
    rec = author_text(studio, True)
    layer_doc = author_text(layer)
    state = decode(mat[STATE])
    need(digest(rec) == mat[AUTHOR] and rec["layer_sha256"] == state["edit_sha256"] ==
         digest(layer.as_string().encode()) and state["instance_id"] == layer_doc["instance_id"] and
         rec["weight"] == digest(payload), "AUTHOR_HASH_MISMATCH")
    pixels = array.array("f", [0]) * len(im.pixels)
    im.pixels.foreach_get(pixels)
    family = rec["family"]
    record = family["record"]
    need(record["instance_id"] == record["payload"]["grip"]["instance"] and
         all(record[k]["mode"] == "independent" for k in ("material", "mask")), "BAD_FAMILY")
    summary = dict(instance=state["instance_id"], family=record["instance_id"], packed=rec["weight"],
                   packing=chunks, path=path, author=mat[AUTHOR], layer=rec["layer_sha256"],
                   pixels=digest(pixels.tobytes()), family_sha256=family["record_sha256"],
                   target=family["roughness"], recipe=layer_doc["recipe"]["sha256"],
                   graph=layer_doc["structure_sha256"], uv=rec["geometry"]["uv"],
                   geometry=rec["geometry"]["topology_uv_sha256"], name=mat.name)
    return summary, rec, layer_doc, blocks


def cold(p):
    need(not bpy.data.objects and not bpy.data.meshes and not bpy.data.libraries and
         len(bpy.data.materials) == len(bpy.data.node_groups) == 1 and len(bpy.data.texts) == 2 and
         len([i for i in bpy.data.images if i.source == "FILE"]) == 1, "NOT_MATERIAL_ONLY")
    ids = bpy.data.user_map()
    need(not any(b.library_weak_reference or b.library or b.asset_data for b in ids), "WEAK_OR_LINKED_ID")
    mat, = bpy.data.materials
    need(mat.use_fake_user, "MISSING_FAKE_USER")
    data, rec, _, blocks = bundle(mat)
    for b in ids:
        if b not in blocks:
            properties(b)
            safe(b.name)
    paths = bpy.utils.blend_paths(absolute=False, packed=True)
    need(paths and all(relative(path) == data["path"] for path in paths), "EXTERNAL_FILE")
    provenance = decode(mat[COPY])
    keys(provenance, "schema policy source_sha256 trace instance family upstream_family_sha256")
    trace_check(provenance["trace"], p)
    need(provenance["schema"] == "surface.portable.local.v1" and provenance["policy"] == POLICY
         and provenance["source_sha256"] == p["source_sha256"]
         and provenance["instance"] == data["instance"] != provenance["trace"]["instance"]
         and provenance["family"] == data["family"]
         and data["uv"] == p["uv"] and rec["geometry"]["object"] == p["object"], "COPY_IDENTITY")
    return dict(summary=data, provenance=provenance, paths=sorted(set(map(relative, paths))),
                weak=0, texts=len(bpy.data.texts), linked=0, meshes=0)


def render(obj, path):
    """Reproduce B3's neutral light rig in memory. Disable every stamp, including File."""
    from mathutils import Vector
    scene = bpy.context.scene
    for ob in scene.objects:
        ob.hide_render = ob != obj
    points = [obj.matrix_world @ Vector(p) for p in obj.bound_box]
    center = sum(points, Vector()) / 8
    span = 2*max((p-center).length for p in points)

    def place(data, where):
        ob = bpy.data.objects.new(data.name, data)
        scene.collection.objects.link(ob)
        offset = Vector(where)*span
        ob.location = center+offset
        ob.rotation_euler = (-offset).to_track_quat("-Z", "Y").to_euler()
        return ob

    scene.camera = cam = place(bpy.data.cameras.new("Readback"), (-1.2,-2,.65))
    cam.data.type = "ORTHO"
    view = cam.rotation_euler.to_matrix().inverted()
    cam.data.ortho_scale = 2.24*max(abs((view@(p-center))[i]) for p in points for i in (0,1))
    scene.world = bpy.data.worlds.new("Backdrop")
    bg, = [n for n in scene.world.node_tree.nodes if n.type == "BACKGROUND"]
    bg.inputs["Color"].default_value = (.06,.06,.06,1)
    for name, coord, size, power in (("Soft",(-.67,-1.05,.62),1.13,41),
                                     ("Vertical",(.62,-.90,.06),.21,14),
                                     ("Shoulder",(.50,.22,.86),.80,43)):
        lamp = place(bpy.data.lights.new(name,"AREA"), coord).data
        lamp.shape = "RECTANGLE"
        lamp.size, lamp.size_y = size*span, .85*span
        lamp.energy = power*span*span
    r = scene.render
    r.engine = "CYCLES"
    c = scene.cycles
    c.device, c.samples, c.max_bounces = "CPU", 16, 3
    c.use_denoising, c.denoiser, c.denoising_use_gpu = True, "OPENIMAGEDENOISE", False
    r.threads_mode, r.threads = "FIXED", 2
    r.resolution_x = r.resolution_y = 320
    r.resolution_percentage = 100
    r.image_settings.file_format, r.image_settings.color_mode = "PNG", "RGB"
    for prop in r.bl_rna.properties:
        if prop.identifier.startswith("use_stamp") and prop.type == "BOOLEAN":
            setattr(r, prop.identifier, False)
    need(not path.exists(), "PREVIEW_EXISTS")
    r.filepath = str(path)
    need("FINISHED" in bpy.ops.render.render(write_still=True), "RENDER_FAILED")
    image = bpy.data.images.load(str(path), check_existing=False)
    pix = array.array("f", [0])*len(image.pixels)
    image.pixels.foreach_get(pix)
    need(max(pix[2::4])-min(pix[2::4]) > .1, "BLANK_PREVIEW")
    return dict(sha256=file_hash(path), pixels=digest(pix.tobytes()), png=png(path.read_bytes(), old=True))


def append_material(path, expected, name, obj):
    need(file_hash(path) == expected and name not in bpy.data.materials, "RECEIVER_COLLISION_OR_CHANGE")
    existing = {im.as_pointer() for im in bpy.data.images}
    with bpy.data.libraries.load(str(path), link=False, reuse_local_id=False) as (_, dst):
        dst.materials = [name]
    mat, = dst.materials
    need(mat and not mat.library and mat.name == name and not mat.asset_data and
         mat.users == int(mat.use_fake_user) and COPY in mat, "BAD_APPEND")
    # Append remaps Image.filepath to the source library but leaves the packed
    # filename alone. Only re-home the fresh receiver image, never an existing ID.
    group, = [n.node_tree for n in mat.node_tree.nodes if n.type == "GROUP"]
    im, = [n.image for n in group.nodes if n.type == "TEX_IMAGE"]
    need(im and im.as_pointer() not in existing and im.users == group.users == 1 and
         not im.library and not im.override_library and im.is_editable and not im.use_fake_user and
         not im.asset_data and im.get("sl_image") == "gripWeight" and im.source == "FILE" and
         len(im.packed_files) == 1 and im.packed_file and not im.is_dirty, "UNSAFE_APPEND_IMAGE")
    packed = im.packed_files[0]
    original = relative(packed.filepath)
    need(Path(normpath(bpy.path.abspath(im.filepath_raw))) == Path(path).parent / original[2:],
         "APPEND_SOURCE_PATH_DRIFT")
    private = "//layers/" + uuid.uuid4().hex + "/source.png"
    need(private != original, "APPEND_PATH_COLLISION")
    im.filepath_raw = packed.filepath = private
    mat.use_fake_user = False
    obj.material_slots[0].material = mat
    bpy.context.view_layer.update()
    need(mat.users == 1, "SHARED_RECEIVER")
    need(bundle(mat)[0]["path"] == private, "APPEND_PATH_DRIFT")
    return mat
