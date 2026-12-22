"""Cycles worker for a single XY tile. Run only in the isolated Surface process."""
from contextlib import ExitStack
import math
from pathlib import Path
import re

import bpy
import numpy as np

from ..jobs import require
from .cycles_png import write_png
from .cycles_signals import PORTS, check_sources, emission, inspect, omitted_inputs


def _name(value):
    return isinstance(value, str) and bool(value.strip()) and "\0" not in value


def _number(value):
    return type(value) in (int, float) and math.isfinite(value)


def _validate(req, out):
    require(req.get("mode") in ("projection", "material"), "TILE_MODE")
    require(_name(req.get("uv")), "TILE_UV")
    for field, lo, hi in (("resolution", 64, 4096), ("samples", 1, 256), ("margin", 0, 64)):
        require(type(req.get(field)) is int and lo <= req[field] <= hi, "TILE_" + field.upper())
    size = req.get("size_m")
    require(isinstance(size, (list, tuple)) and len(size) == 2
            and all(_number(x) and x > 0 for x in size), "TILE_SIZE")
    keys = req.get("channels")
    require(isinstance(keys, list) and keys and all(isinstance(k, str)
            and re.fullmatch("[a-z][a-z0-9_]*", k) and k != "coverage" for k in keys)
            and len(keys) == len(set(keys)), "TILE_CHANNELS")
    signals = req.get("signals", {})
    explicit = set(keys) - set(PORTS) - {"ao", "normal"}
    if req["mode"] == "projection" and "height" not in signals:
        explicit.discard("height")
    require(isinstance(signals, dict) and set(signals) == explicit,
            "EXPLICIT_SIGNALS_REQUIRED_FOR_HEIGHT_AND_CUSTOM_CHANNELS")
    for key, spec in signals.items():
        require(isinstance(spec, dict) and set(spec) == {"node", "socket"}
                and all(_name(v) for v in spec.values()), "TILE_SIGNAL " + key)
    if req["mode"] == "projection":
        high = req.get("high")
        require(isinstance(high, list) and high and all(_name(o) for o in high)
                and len(high) == len(set(high)) and not req.get("material"), "TILE_HIGH")
        require(_number(req.get("ray_distance")) and req["ray_distance"] > 0
                and _number(req.get("cage_extrusion")) and req["cage_extrusion"] >= 0,
                "TILE_PROJECTION_DISTANCE")
    else:
        require(_name(req.get("material")) and not req.get("high"), "TILE_MATERIAL")
    require(out.is_dir() and not any((out / (k + ".png")).exists() for k in keys),
            "TILE_OUTPUT_CONFLICT", "CONFLICT")


def _one(collection, name):
    matches = [o for o in collection if o.name == name]
    require(len(matches) == 1, "UNIQUE_SOURCE_REQUIRED " + name)
    return matches[0]


def _object(stack, scene, mesh, label):
    stack.callback(bpy.data.meshes.remove, mesh)
    obj = bpy.data.objects.new(label, mesh)
    stack.callback(bpy.data.objects.remove, obj, do_unlink=True)
    scene.collection.objects.link(obj)
    return obj


def _plane(stack, scene, req, material):
    x, y = (side / 2 for side in req["size_m"])
    mesh = bpy.data.meshes.new("Tile.XY")
    obj = _object(stack, scene, mesh, "Tile.Receiver")
    mesh.from_pydata([(-x,-y,0), (x,-y,0), (x,y,0), (-x,y,0)], [], [(0,1,2,3)])
    uv = mesh.uv_layers.new(name=req["uv"])
    require(uv.name == req["uv"], "TILE_INVALID_UV_NAME")
    for i, xy in enumerate(((0,0), (1,0), (1,1), (0,1))):
        uv.uv[i].vector = xy
    mesh.uv_layers.active_index = 0
    uv.active_render = True
    mesh.materials.append(material)
    mesh.update()
    if req["mode"] == "projection":
        obj.visible_shadow = False
    return obj


def _high(stack, scene, name, graph, copy_material):
    # Freeze current evaluated geometry in world placement. No parent,
    # modifier, object-data slot override or shared source mesh is edited.
    source = _one(bpy.context.view_layer.objects, name)
    require(source.type == "MESH" and source.visible_get(), "VISIBLE_MESH_REQUIRED " + name)
    evaluated = source.evaluated_get(graph)
    mesh = bpy.data.meshes.new_from_object(evaluated, preserve_all_data_layers=True,
                                           depsgraph=graph)
    obj = _object(stack, scene, mesh, "Tile.Source")
    obj.matrix_world = evaluated.matrix_world.copy()
    obj.color = source.color
    require(len(mesh.polygons), "EMPTY_HIGH_MESH " + name)
    slots = evaluated.material_slots
    if not slots:
        mesh.materials.append(copy_material(None))
    else:
        require(len(slots) == len(mesh.materials), "HIGH_SLOT_MISMATCH " + name)
        indices = np.empty(len(mesh.polygons), dtype=np.int32)
        mesh.polygons.foreach_get("material_index", indices)
        require(indices.min() >= 0 and indices.max() < len(slots), "HIGH_FACE_SLOT " + name)
        for index in np.unique(indices).tolist():
            mat = slots[index].material
            mesh.materials[index] = copy_material(mat.original if mat else None, mesh)
    return obj


def _pixels(req, key, receiver, routes):
    n = req["resolution"]
    tree = receiver.node_tree
    projection = req["mode"] == "projection"
    kind = {"normal": "NORMAL", "ao": "AO"}.get(key, "EMIT")
    with ExitStack() as stack:
        if kind == "EMIT":
            for route in routes:
                stack.enter_context(emission(route, key, req.get("height")))
        image = bpy.data.images.new("Tile." + key, width=n, height=n, alpha=True,
                                    float_buffer=True, is_data=True)
        stack.callback(bpy.data.images.remove, image)
        image.colorspace_settings.name = "Non-Color"
        target = tree.nodes.new("ShaderNodeTexImage")
        stack.callback(tree.nodes.remove, target)
        target.image = image
        for node in tree.nodes:
            node.select = node == target
        tree.nodes.active = target
        result = bpy.ops.object.bake(
            type=kind, target="IMAGE_TEXTURES", save_mode="INTERNAL", use_clear=True,
            normal_space="TANGENT", normal_r="POS_X", normal_g="POS_Y", normal_b="POS_Z",
            use_selected_to_active=projection, use_cage=False,
            cage_extrusion=req["cage_extrusion"] if projection else 0,
            max_ray_distance=req["ray_distance"] if projection else 0,
            uv_layer=req["uv"], margin_type="EXTEND", margin=0 if key == "coverage" else req["margin"])
        require("FINISHED" in result and image.is_dirty, "TILE_BAKE_FAILED " + key)
        rgba = np.empty((n, n, 4), dtype=np.float32)
        image.pixels.foreach_get(rgba.reshape(-1))
        require(np.isfinite(rgba).all(), "NON_FINITE_BAKE " + key)
        return rgba, kind


def bake(request: dict, out: Path, *, strict_inputs=False) -> dict:
    """Produce just the requested maps. The enclosing worker owns the staging directory."""
    _validate(request, out)
    original = bpy.context.window.scene
    projection = request["mode"] == "projection"
    with ExitStack() as stack:
        scene = bpy.data.scenes.new("Tile.Bake")
        stack.callback(bpy.data.scenes.remove, scene)
        scene.render.engine = "CYCLES"
        scene.cycles.samples = request["samples"]
        scene.cycles.use_denoising = scene.cycles.use_adaptive_sampling = False
        scene.cycles.seed = 13
        scene.frame_set(original.frame_current, subframe=original.frame_subframe)
        materials, routes, warnings = {}, [], []
        reference = bpy.data.materials.new("Tile.Defaults")
        stack.callback(bpy.data.materials.remove, reference)
        defaults = next(node for node in reference.node_tree.nodes if node.type == "BSDF_PRINCIPLED")

        def copy_material(src, mesh=None):
            if src not in materials:
                require(src is not None or set(request["channels"]) <= {"normal", "ao"},
                        "MISSING_HIGH_MATERIAL")
                mat = src.copy() if src else bpy.data.materials.new("Tile.Geometry")
                stack.callback(bpy.data.materials.remove, mat)
                materials[src] = mat
                route = inspect(mat, request.get("signals", {}))
                routes.append(route)
                if src:
                    warnings.extend(omitted_inputs(src.name, route[2].node, defaults, request))
            if mesh is not None:
                check_sources(materials[src], mesh, request.get("signals", {}))
            return materials[src]

        high = []
        if projection:
            receiver = bpy.data.materials.new("Tile.Target")
            stack.callback(bpy.data.materials.remove, receiver)
            graph = bpy.context.evaluated_depsgraph_get()
            high = [_high(stack, scene, name, graph, copy_material) for name in request["high"]]
        else:
            receiver = copy_material(_one(bpy.data.materials, request["material"]))
        if strict_inputs and warnings:
            detail = ", ".join(f"{w['material']}.{w['socket']} ({w['source']})" for w in warnings)
            require(False, "TILE_OMITTED_INPUTS: " + detail + ". Export matching channels or document approximation without --strict-inputs.")
        low = _plane(stack, scene, request, receiver)
        if not projection:
            check_sources(receiver, low.data, request.get("signals", {}))
        stack.callback(setattr, bpy.context.window, "scene", original)
        bpy.context.window.scene = scene
        bpy.context.view_layer.update()
        for obj in [low, *high]:
            obj.select_set(True)
        bpy.context.view_layer.objects.active = low
        require(set(bpy.context.selected_objects) == {low, *high}, "TILE_SELECTION")
        mask, _ = _pixels(request, "coverage", receiver, routes)
        total = request["resolution"]**2
        covered = int(np.count_nonzero((mask[..., 0] > 0.5) & (mask[..., 3] > 0.5)))
        del mask
        require(covered == total, f"TILE_INCOMPLETE_COVERAGE missing={total-covered} total={total}")
        channels = {}
        for key in request["channels"]:
            rgba, kind = _pixels(request, key, receiver, routes)
            require(rgba[..., 3].min() > 0.5, "INCOMPLETE_CHANNEL " + key)
            info = write_png(out / (key + ".png"), key, rgba)
            del rgba
            channels[key] = dict(info, pass_type=kind)
        return dict(channels=channels, coverage=dict(covered=covered, total=total, missing=0),
                    engine="CYCLES", samples=request["samples"], device=scene.cycles.device,
                    source_material_count=len(routes), normal_space="TANGENT_POS_Y",
                    warnings=warnings)
