"""Read-only Blender white inspection. Compare the original mesh AND its evaluated result."""
from base64 import b64encode
from hashlib import sha256
import json
import re

import bpy
import numpy as np
from contract import check


def fields(items, key, width=1, dtype=np.int32):
    a = np.empty(len(items) * width, dtype)
    if a.size:
        items.foreach_get(key, a)
    return a if width == 1 else a.reshape(-1, width)


def hash_arrays(*arrays):
    h = sha256()
    for a in arrays:
        h.update(str(a.shape).encode())
        h.update(a)
    return h.hexdigest()


def shape(mesh, bindings, bevel_witness=None):
    faces = fields(mesh.polygons, "material_index")
    check(all(np.any(faces == t["slot"]) for t in bindings), "UNUSED_SLOT")
    smooth = fields(mesh.polygons, "use_smooth", dtype=np.bool_)
    tris = fields(mesh.loop_triangles, "loops", 3)
    owners = fields(mesh.loop_triangles, "polygon_index")
    points = fields(mesh.vertices, "co", 3, np.float32)
    normals = fields(mesh.corner_normals, "vector", 3, np.float32)
    check(np.isfinite(points).all() and np.isfinite(normals).all(), "INVALID_GEOMETRY")
    uv = {}
    for layer in mesh.uv_layers:
        coords = fields(layer.uv, "vector", 2, np.float32)
        uv[layer.name] = dict(active=layer.active, render=layer.active_render, clone=layer.active_clone,
                              count=len(coords))
        if bevel_witness is None:
            uv[layer.name]["sha256"] = hash_arrays(coords)
        else:
            # Blender's bevel interpolation may differ by one float ULP even on
            # two cold reads of the very same white. Preserve all samples instead.
            check(np.isfinite(coords).all(), "INVALID_BEVEL_UV")
            bevel_witness[layer.name] = b64encode(coords).decode("ascii")
    bases = {}
    for name in {t["uv"] for t in bindings}:
        check(name in uv, "UV_NOT_FOUND " + name)
        slots = [t["slot"] for t in bindings if t["uv"] == name]
        loops = tris[np.isin(faces[owners], slots)]
        coords = fields(mesh.uv_layers[name].uv, "vector", 2, np.float32)[loops].astype(np.float64)
        check(len(loops) and np.logical_and(coords >= 0, coords <= 1).all(), "UV_OUTSIDE_1001")
        ab = coords[:, 1] - coords[:, 0]
        ac = coords[:, 2] - coords[:, 0]
        area = ab[:, 0]*ac[:, 1] - ab[:, 1]*ac[:, 0]
        check((np.abs(area) > 1e-14).all(), "DEGENERATE_UV")
        # Only temporary evaluated tangent caches. Never switch either active UV flag.
        mesh.calc_tangents(uvmap=name)
        try:
            tangent = fields(mesh.loops, "tangent", 3, np.float32)
            signs = fields(mesh.loops, "bitangent_sign", dtype=np.float32)
            check(np.isfinite(tangent[loops]).all() and
                  (np.linalg.norm(tangent[loops], axis=2) > .99).all()
                  and (np.abs(signs[loops]) == 1).all(), "INVALID_TANGENT")
            bases[name] = dict(sha256=hash_arrays(tangent[loops], signs[loops]),
                               mirrored=int(np.count_nonzero(area < 0)), triangles=len(loops))
        finally:
            mesh.free_tangents()
    indices, counts = np.unique(faces, return_counts=True)
    return dict(vertices=len(points), faces=len(faces), triangles=len(tris), smooth=int(smooth.sum()),
                per_slot={str(int(i)): int(n) for i, n in zip(indices, counts)},
                topology=hash_arrays(points, fields(mesh.edges, "vertices", 2),
                    fields(mesh.loops, "vertex_index"), fields(mesh.loops, "edge_index"),
                    fields(mesh.polygons, "loop_start"), tris, owners),
                shading=hash_arrays(smooth, normals, fields(mesh.edges, "use_edge_sharp", dtype=np.bool_)),
                seams=hash_arrays(fields(mesh.edges, "use_seam", dtype=np.bool_)),
                face_slots=hash_arrays(faces), custom_normals=mesh.has_custom_normals,
                uv=uv, tangent=bases)


def check_scene(after):
    scene = bpy.context.scene
    cs = bpy.data.colorspace
    check(cs.ocio_config_source == "BLENDER" and not cs.is_failed_opencolorio_config
          and not cs.is_missing_opencolorio_config and cs.working_space == "Linear Rec.709"
          and cs.working_space_interop_id == "lin_rec709_scene", "WORKING_COLORSPACE")
    check(len(bpy.data.scenes) == 1 and not scene.render.use_simplify
          and not any(v.material_override for v in scene.view_layers), "SCENE_OR_OVERRIDE")
    check(not bpy.data.libraries and not bpy.data.texts and not bpy.data.node_groups
          and not bpy.data.actions and not bpy.data.movieclips and not bpy.data.sounds
          and not (scene.sequence_editor and scene.sequence_editor.strips_all)
          and not scene.compositor_effects,
          "FOREIGN_DATA")
    check(not bpy.utils.blend_paths() and (after or not bpy.utils.blend_paths(packed=True)),
          "EXTERNAL_PATH")
    path = scene.render.filepath.replace("\\", "/")
    check(path in {"", "/tmp/", "/tmp"} or path.startswith("//") and
          ":" not in path and ".." not in path.split("/"), "PRIVATE_RENDER_DESTINATION")
    check(after or not any(i.source != "VIEWER" for i in bpy.data.images), "WHITE_IMAGE")
    for block in bpy.data.user_map():
        check(not block.library and not block.override_library
              and not getattr(block, "animation_data", None), "DYNAMIC_OR_LINKED")
        for key in block.keys():
            value = block.get(key)
            check(not re.search(r"(?i)([a-z]:[/\\]|[/\\]{2}|(?:^|[\s'\"])/[a-z]|://|\.\.[\\/])",
                                str((key, value.to_dict() if hasattr(value, "to_dict") else value))),
                  "PRIVATE_PROPERTY")
    for obj in bpy.data.objects:
        check(obj.type in {"MESH", "EMPTY", "LIGHT", "CAMERA"} and obj.instance_type == "NONE"
              and not obj.instance_collection and not obj.constraints and not obj.particle_systems,
              "UNSUPPORTED_CONSUMER " + obj.name)
        if obj.type != "MESH":
            continue
        check(not obj.data.shape_keys and obj.mode == "OBJECT", "STATIC_GEOMETRY")
        check(all(m.show_render == m.show_viewport and (
              m.type == "BEVEL" and m.material == -1 or
              m.type == "SUBSURF" and m.levels == m.render_levels) for m in obj.modifiers),
              "UNSUPPORTED_MODIFIER " + obj.name)
    return scene


def target(t):
    o = bpy.context.scene.objects.get(t["object"])
    check(o is not None and o.type == "MESH" and bpy.context.view_layer.objects.get(o.name) == o,
          "MISSING_MESH " + t["object"])
    check(o.data.users == 1 and not o.hide_render and o.visible_get()
          and o.matrix_world.to_3x3().determinant() > 0, "SHARED_HIDDEN_OR_MIRRORED " + o.name)
    i = t["slot"]
    check(len(o.material_slots) == len(o.data.materials) and i < max(1, len(o.material_slots)),
          "SLOT_RANGE " + o.name)
    return o


def simple(mat):
    def default(s):
        v = getattr(s, "default_value", None)
        return v if v is None or type(v) in (str, int, float, bool) else list(v)
    tree = mat.node_tree
    # Input is a blank or plain placeholder. Never absorb a pre-existing shader network.
    if tree:
        check(not tree.animation_data and all(n.type in {"BSDF_PRINCIPLED", "OUTPUT_MATERIAL"}
              and not n.mute for n in tree.nodes), "NONWHITE_MATERIAL " + mat.name)
    value = dict(color=list(mat.diffuse_color), roughness=mat.roughness, metallic=mat.metallic,
                 culling=mat.use_backface_culling, render_method=mat.surface_render_method,
                 nodes=sorted((n.name, n.type, getattr(n, "distribution", None),
                               getattr(n, "subsurface_method", None), getattr(n, "target", None),
                               getattr(n, "is_active_output", None), [default(s) for s in n.inputs])
                              for n in tree.nodes) if tree else [],
                 links=sorted((l.from_node.name, l.from_socket.identifier, l.to_node.name,
                               l.to_socket.identifier, l.is_muted, l.is_valid) for l in tree.links) if tree else [])
    return sha256(json.dumps(value, allow_nan=False).encode()).hexdigest()


def snapshot(targets, after):
    bpy.context.view_layer.update()
    scene = check_scene(after)
    groups = {}
    chosen = {(t["object"], t["slot"]) for t in targets}
    for t in targets:
        obj = target(t)
        groups.setdefault(obj.name, []).append(t)
        if not after and obj.material_slots:
            old = obj.material_slots[t["slot"]].material
            if old:
                simple(old)
    deps = bpy.context.evaluated_depsgraph_get()
    objects, other_mats, coverage, bevel = {}, {}, [], {}
    for o in bpy.data.objects:
        row = objects[o.name] = dict(type=o.type, data=o.data.name if o.data else None,
            world=[list(r) for r in o.matrix_world], basis=[list(r) for r in o.matrix_basis],
            parent=o.parent.name if o.parent else None, collections=sorted(c.name for c in o.users_collection),
            render=not o.hide_render, active_slot=o.active_material_index,
            modifiers=[[m.name, m.type, m.show_render, m.show_viewport, getattr(m, "levels", None),
                        getattr(m, "render_levels", None)] for m in o.modifiers])
        if o.type != "MESH":
            continue
        bindings = groups.get(o.name, [])
        row["raw"] = shape(o.data, bindings)
        witness = None
        if not bindings and any(m.type == "BEVEL" for m in o.modifiers):
            witness = bevel[o.name] = {}
        row["evaluated"] = shape(o.evaluated_get(deps).data, bindings, witness)
        for state in (row["raw"], row["evaluated"]):
            check(all(0 <= int(i) < max(1, len(o.material_slots)) for i in state["per_slot"]),
                  "INVALID_FACE_SLOT")
        # Slotless white meshes use implicit face index 0. Normalize exactly this
        # case, only for a selected mesh. Keep every hidden DATA backing slot.
        slots = row["slots"] = []
        for i in range(max(len(o.material_slots), int(bool(bindings)))):
            slot = o.material_slots[i] if o.material_slots else None
            link = slot.link if slot else "DATA"
            item = dict(link=link)
            if link == "OBJECT":
                behind = o.data.materials[i]
                item["backing"] = behind.name if behind else None
                if behind:
                    other_mats[behind.name] = simple(behind)
            if (o.name, i) not in chosen:
                m = slot.material
                item["non_target"] = m.name if m else None
                if m:
                    other_mats[m.name] = simple(m)
            slots.append(item)
        for index, count in row["raw"]["per_slot"].items():
            coverage.append(dict(object=o.name, slot=int(index), faces=count,
                                 selected=(o.name, int(index)) in chosen))
    summary = dict(domain="all_mesh_faces" if all(x["selected"] for x in coverage) else "partial",
                   selected_faces=sum(x["faces"] for x in coverage if x["selected"]),
                   total_faces=sum(x["faces"] for x in coverage), slots=coverage)
    return dict(scene=scene.name, space=bpy.data.colorspace.working_space, objects=objects,
                preserved_materials=other_mats), summary, bevel
