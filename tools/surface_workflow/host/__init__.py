"""In-memory Windows Blender 5.3 adapter for the first native Surface recipe."""
import json
import struct
import uuid
from pathlib import Path

import bpy

from ._graph import EDIT, IMAGE, KEY, MASK, make_tree
from ._inspect import ROUTES, SCHEMA, STATE, canonical, digest, evidence, inspect_material, ratio, strength_socket

__all__ = ["build_material", "inspect_material", "set_strength", "clone_independent",
           "strength_socket", "patch_mask"]


def _identity(name, instance):
    if not all(isinstance(item, str) and item.strip() and "\x00" not in item for item in (name, instance)):
        raise ValueError("expected a nonempty material name and instance id")


def _preflight(intake, paths):
    sampling = intake["sampling"]
    uv = sampling["uv"]
    size = sampling["size_px"]
    if (not isinstance(uv, str) or not uv or len(uv.encode()) > 63 or len(size) != 2
            or not all(type(x) is int and 0 < x <= 8192 for x in size)):
        raise ValueError("invalid UV or resolution")
    if (sampling.get("tile") != 1001 or sampling.get("filter") != "linear"
            or sampling.get("extension") != "extend"):
        raise ValueError("only single-tile linear/extend sampling supported")
    normal, height = intake["normal"], intake["height"]
    if normal["basis_uv"] != uv or normal["green"] != "+Y" or normal["space"] != "tangent":
        raise ValueError("expected tangent +Y and matching UV")
    if (height["zero"], height["metres_per_unit"], height["mode"]) != (0.5, 0.0004, "bump_once"):
        raise ValueError("unsupported height mapping")
    records = {row["id"]: row for row in intake["images"]}
    if set(paths) != set(ROUTES) or set(records) != set(ROUTES) or len(intake["images"]) != len(ROUTES):
        raise ValueError("expected exactly ten distinct input image IDs")
    for key, row in records.items():
        role = "sRGB" if key in ("pC", "sC") else "Non-Color"
        bits = 16 if key == "pH" else 8
        path = Path(paths[key])
        if row["role"] != role or row["routes"] != ROUTES[key] or row["bits"] != bits:
            raise ValueError("unexpected route, role or depth: " + key)
        if not path.is_absolute() or not path.is_file():
            raise ValueError("expected an absolute file path for " + key)
        with path.open("rb") as f:
            header = f.read(29)
        colors = (2, 6) if key in ("pC", "sC", "pN", "sN", "pO", "sO") else (0, 2, 4, 6)
        if (len(header) != 29 or header[:16] != b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR"
                or struct.unpack(">II", header[16:24]) != tuple(size)
                or header[24] != bits or header[25] not in colors or header[26:] != bytes(3)):
            raise ValueError("unexpected PNG header: " + key)
    return uv, list(size), records


def _portable(image):
    # Relative, unique unpack targets. Changing filepath instead of filepath_raw
    # would discard the loaded buffer. The packed entry carries its own path.
    if not image.packed_file or len(image.packed_files) != 1:
        raise ValueError("one packed image required")
    path = "//surface/" + uuid.uuid4().hex + "/" + image[IMAGE] + ".png"
    image.filepath_raw = path
    image.packed_files[0].filepath = path


def _load(key, row, path, size):
    image = bpy.data.images.load(str(path), check_existing=False)
    image[IMAGE] = key
    image.name = "Surface · " + key
    image.alpha_mode = "CHANNEL_PACKED"
    image.colorspace_settings.name = row["role"]
    if list(image.size) != size or not image.has_data:
        raise ValueError("Blender did not decode " + key)
    image.pack()
    _portable(image)
    return image


def _store(mat, recipe):
    raw = canonical(recipe)
    editor = mat[EDIT]
    editor.clear()
    editor.write(raw)
    if editor.as_string() != raw:
        raise ValueError("editor payload was truncated")
    mat[STATE] = canonical({"schema": SCHEMA, "edit_sha256": digest(raw.encode())})


def _checked(mat, *, writing=False, accept_value=False):
    report = inspect_material(mat)
    if report["issues"]:
        raise ValueError("native edits require review: " + ", ".join(report["issues"]))
    if report["strength_changed"] and not accept_value:
        raise ValueError("accept the changed public strength before other edits")
    if writing:
        if mat.library or not mat.is_editable or mat[EDIT].library or mat[EDIT].users != 1:
            raise ValueError("linked or shared native material data")
    return report, json.loads(mat[EDIT].as_string())


def build_material(name, intake, paths, instance_id, strength):
    """Construct one material. Does not assign objects, write a file or mutate inputs."""
    _identity(name, instance_id)
    strength = ratio(strength)
    uv, size, records = _preflight(intake, paths)
    images = {k: _load(k, row, paths[k], size) for k, row in records.items()}
    mat = bpy.data.materials.new(name)
    make_tree(mat, images, uv, strength)
    mat[MASK] = images["gM"]
    mat[EDIT] = bpy.data.texts.new(name + " · 编辑记录")
    mat[EDIT].use_fake_user = False
    report = evidence(mat)
    if report["issues"]:
        raise ValueError("invalid constructed material: " + ", ".join(report["issues"]))
    recipe = dict(schema=SCHEMA, instance_id=instance_id, revision=1, uv=uv, size=size,
                  strength=report["strength"], structure_sha256=report["structure_sha256"],
                  pixels_sha256=report["pixels_sha256"], preset="mask.grip.coverage.v1",
                  images={k: dict(routes=ROUTES[k], sha256=x["sha256"], role=x["colorspace"],
                                  bits=x["bits"]) for k, x in report["images"].items()},
                  edits=[])
    _store(mat, recipe)
    return mat


def set_strength(mat, strength):
    """Apply a local value or explicitly adopt the current unlinked native value."""
    value = ratio(strength)
    _, recipe = _checked(mat, writing=True, accept_value=True)
    socket = strength_socket(mat)
    socket.default_value = value
    if recipe["strength"] != socket.default_value:
        recipe["strength"] = socket.default_value
        recipe["revision"] += 1
        _store(mat, recipe)


def clone_independent(mat, name, instance_id):
    """Deep-copy a verified v1 material and rebind all editable references."""
    _identity(name, instance_id)
    before, recipe = _checked(mat)
    if instance_id == recipe["instance_id"]:
        raise ValueError("new instance id required")
    result = mat.copy()
    result.name = name
    if result.asset_data:
        result.asset_clear()
    result.use_fake_user = False
    # Do not propagate a placement origin, library registration or private path.
    for key in list(result.keys()):
        del result[key]
    groups, images = {}, {}

    def isolate(tree):
        for node in tree.nodes:
            if node.bl_idname == "ShaderNodeGroup":
                old = node.node_tree
                if old not in groups:
                    groups[old] = old.copy()
                    isolate(groups[old])
                node.node_tree = groups[old]
            elif node.bl_idname == "ShaderNodeTexImage":
                old = node.image
                if old not in images:
                    copy = old.copy()
                    _portable(copy)
                    images[old] = copy
                node.image = images[old]

    isolate(result.node_tree)
    result[MASK] = images[mat[MASK]]
    result[EDIT] = bpy.data.texts.new(name + " · 编辑记录")
    result[EDIT].use_fake_user = False
    recipe.update(instance_id=instance_id, parent_instance_id=before["instance_id"], revision=1)
    _store(result, recipe)
    after, _ = _checked(result, writing=True)
    if any(before[k] != after[k] for k in ("structure_sha256", "pixels_sha256", "strength")):
        raise ValueError("copy changed native content")
    return result


def patch_mask(mat, points):
    """Edit 8-bit gM in bottom-left texel coordinates, retaining alpha and change history."""
    import numpy as np
    report, recipe = _checked(mat, writing=True)
    image = mat[MASK]
    if (not isinstance(points, list) or not 1 <= len(points) <= 4096
            or image.library or image.users != 2 or report["images"]["gM"]["bits"] != 8):
        raise ValueError("expected 1..4096 points and a private 8-bit gM")
    group = next(n.node_tree for n in mat.node_tree.nodes if n.get(KEY) == "stack")
    grip = next(n.node_tree for n in group.nodes if n.get(KEY) == "grip")
    if group.users != 1 or grip.users != 1:
        raise ValueError("shared mask group")
    w, h = image.size
    changes = {}
    for point in points:
        if not isinstance(point, dict) or set(point) != {"x", "y", "value"}:
            raise ValueError("expected x, y, value")
        x, y = point["x"], point["y"]
        if type(x) is not int or type(y) is not int or not 0 <= x < w or not 0 <= y < h:
            raise ValueError("pixel out of bounds")
        if (x, y) in changes:
            raise ValueError("duplicate texel")
        changes[x, y] = int(ratio(point["value"]) * 255 + 0.5)
    pixels = np.empty((h, w, 4), dtype=np.float32)
    image.pixels.foreach_get(pixels.ravel())
    delta = []
    for (x, y), code in changes.items():
        before = [int(v*255 + 0.5) for v in pixels[y, x, :3]]
        if before != [code]*3:
            delta.append([x, y, before, code])
            pixels[y, x, :3] = code/255.0
    if not delta:
        return
    image.pixels.foreach_set(pixels.ravel())
    image.update()
    image.pack()
    _portable(image)
    new = evidence(mat)
    if new["issues"] or image.is_dirty or new["images"]["gM"]["bits"] != 8:
        raise ValueError("failed to pack updated coverage")
    old_hash = report["images"]["gM"]["sha256"]
    new_hash = new["images"]["gM"]["sha256"]
    if old_hash == new_hash:
        raise ValueError("coverage pixels changed but packed bytes did not")
    recipe["images"]["gM"]["sha256"] = new_hash
    recipe["pixels_sha256"] = new["pixels_sha256"]
    recipe["revision"] += 1
    recipe["edits"].append(dict(image="gM", before=old_hash, after=new_hash, texels=delta))
    _store(mat, recipe)
