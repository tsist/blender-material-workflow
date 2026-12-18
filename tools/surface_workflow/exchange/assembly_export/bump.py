"""Trace a verified, unmixed Layers bump. Keep both derivative inputs on their own grids."""
import time
import numpy as np

from ..common import check, sha


def _source(pin, kind):
    check(len(pin.links) == 1 and pin.links[0].from_node.type == kind, "DIRECT_BUMP_EXPECTED_" + kind)
    return pin.links[0].from_node


def _data(pin, uv):
    tex = _source(pin, "TEX_IMAGE")
    image = tex.image
    check(pin.links[0].from_socket == tex.outputs["Color"]
          and _source(tex.inputs["Vector"], "UVMAP") == uv and not uv.from_instancer
          and tex.interpolation == "Linear" and tex.extension == "EXTEND" and tex.projection == "FLAT"
          and image.is_float and image.channels == 4 and image.colorspace_settings.name == "Non-Color"
          and 64 <= image.size[0] == image.size[1] <= 2048, "BUMP_SOURCE_GRID_OR_SAMPLING")
    return image


def trace(tree, uv):
    # Only called for an inspected Layers / Studio group. Never infer a
    # height field from an arbitrary final normal or mixed layer normals.
    stack = next(n for n in tree.nodes if n.get("sl_key") == "stack")
    nodes = {n.get("sl_key"):n for n in stack.node_tree.nodes}
    coord = nodes["uv"]
    bump = _source(nodes["out"].inputs["Normal"], "BUMP")
    check(not bump.invert and coord.uv_map == uv
          and all(not bump.inputs[k].is_linked for k in ("Strength","Distance","Filter Width"))
          and bump.inputs["Strength"].default_value == 1
          and bump.inputs["Filter Width"].default_value == float(np.float32(.1)),
          "NONSTANDARD_BUMP")
    normal = _source(bump.inputs["Normal"], "NORMAL_MAP")
    check(normal.uv_map == uv and normal.space == "TANGENT" and normal.convention == "OPENGL"
          and not normal.inputs["Strength"].is_linked and normal.inputs["Strength"].default_value == 1,
          "NONSTANDARD_BASE_NORMAL")
    color = _source(normal.inputs["Color"], "MIX_RGB")
    check(color.blend_type == "MIX" and not color.inputs[0].is_linked
          and color.inputs[0].default_value == 0, "MIXED_BASE_NORMAL")
    center = _source(bump.inputs["Height"], "MATH")
    port = _source(center.inputs[0], "MATH")
    check(center.operation == "SUBTRACT" and not center.use_clamp and not center.inputs[1].is_linked
          and port.operation == "MULTIPLY" and not port.use_clamp
          and not port.inputs[1].is_linked and port.inputs[1].default_value == 1, "BUMP_HEIGHT_MATH")
    split = _source(port.inputs[0], "SEPARATE_COLOR")
    component = port.inputs[0].links[0].from_socket
    check(split.mode == "RGB" and component in split.outputs[:3], "BUMP_HEIGHT_COMPONENT")
    images = dict(normal=_data(color.inputs[1], coord), height=_data(split.inputs[0], coord))
    attrs = {k:dict(resolution=v.size[0]) for k,v in images.items()}
    attrs["normal"]["stage"] = "pre_bump"
    attrs["height"].update(zero=center.inputs[1].default_value,
                           metres_per_unit=bump.inputs["Distance"].default_value)
    return attrs, images, list(split.outputs).index(component)


def extract(tree, uv, attrs, root):
    actual, images, component = trace(tree, uv)
    check(actual == attrs, "BUMP_SOURCE_CHANGED")
    records = {}
    for role, image in images.items():
        start = time.monotonic()
        pixels = np.empty(len(image.pixels), dtype="<f4")
        image.pixels.foreach_get(pixels)
        px = pixels.reshape(-1, 4)
        check(np.isfinite(px).all() and (px[:,3] == 1).all(), "BUMP_SOURCE_ALPHA_OR_NAN")
        if role == "height":
            px[:,:3] = px[:,component:component+1].copy()
        else:
            check((px[:,2] >= .5).all(), "NEGATIVE_TANGENT_Z")
        check(px.min() >= 0 and px.max() <= 1, "BUMP_SOURCE_RANGE")
        path = root / (role + ".f32")
        with path.open("xb") as stream:
            pixels.tofile(stream)
        # The standard Rust normal encoder still checks the full grid at 0.005.
        records[role] = dict(pass_type="DIRECT_BUMP_INPUT", socket=role.title(), basis_uv=uv,
                             sha256=sha(path), valid_pixels=len(px), wall_s=round(time.monotonic()-start,4))
    return records
