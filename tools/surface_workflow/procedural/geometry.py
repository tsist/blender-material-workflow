"""Static geometry, physical metric, semantic FACE anchors, read-only UV evidence."""
import hashlib

import bpy
import numpy as np

from ..batch.scene import _mesh, _texture_links
from ..exchange.assembly_export.geometry import field, geometry
from ..host.isolation import check_target
from ..jobs import digest, require
from ..rebind.host import _simple_material


def target(ref):
    scene = bpy.context.scene
    obj = scene.objects.get(ref["object"])
    index = ref["slot"]
    bpy.context.view_layer.update()
    check_target(obj, index, plain=True)
    require(not bpy.data.libraries and not bpy.utils.blend_paths(absolute=True, packed=False),
            "only self-contained files supported")
    current = obj
    while current:
        require(not current.animation_data and not current.constraints and not current.rigid_body,
                "static hierarchy required")
        current = current.parent
    require(not obj.modifiers and not obj.data.animation_data and not obj.data.shape_keys
            and not obj.particle_systems,
            "use a static mesh without modifiers or shape keys")
    require(not obj.material_slots or obj.material_slots[index].link == "DATA", "DATA slot required")
    mat = obj.material_slots[index].material if obj.material_slots else None
    require((mat.name if mat else None) == ref["expected_material"], "wrong or occupied slot")
    return obj, mat


def inventory(obj, slot):
    """All meshes, transforms, unselected slots, materials and packed files."""
    objects, slots, mats, images = {}, {}, {}, {}
    for item in bpy.data.objects:
        objects[item.name] = [item.type, item.data.name if item.data else None,
                              item.active_material_index, [list(r) for r in item.matrix_world]]
        if item.type != "MESH":
            continue
        for i, ref in enumerate(item.material_slots):
            if item == obj and i == slot:
                continue
            underlying = item.data.materials[i]
            slots[(item.name, i)] = [ref.link, ref.name, underlying.name if underlying else None]
            for m in (ref.material, underlying):
                if m and m.name not in mats:
                    mats[m.name] = digest([_simple_material(m), _texture_links(m)])
    private = set()
    if obj.material_slots and (mat := obj.material_slots[slot].material):
        private = {v[3] for v in _texture_links(mat) if v[2] == "image"}
    for im in bpy.data.images:
        if im.packed_file and im.name not in private:
            images[im.name] = [im.users, im.colorspace_settings.name,
                               hashlib.sha256(im.packed_file.data).hexdigest()]
    return dict(meshes=digest({m.name: _mesh(m) for m in bpy.data.meshes}),
                objects=digest(objects), slots=digest(sorted(slots.items())),
                other_materials=digest(mats), other_images=digest(images))


def _flags(obj, assigned, name):
    attr = obj.data.attributes.get(name)
    require(attr and attr.domain == "FACE" and attr.data_type in ("FLOAT", "INT", "BOOLEAN")
            and name not in obj.vertex_groups and name not in obj.data.uv_layers,
            "missing or ambiguous binary FACE anchor: " + name)
    values = field(attr.data, "value", dtype={"FLOAT":np.float32,"INT":np.int32,
                                            "BOOLEAN":np.bool_}[attr.data_type])
    require(((values == 0) | (values == 1)).all(), "nonbinary FACE anchor: " + name)
    binary = values.astype(bool)
    require((binary & assigned).any(), "empty FACE anchor on target: " + name)
    return binary, dict(type=attr.data_type, faces=int(binary[assigned].sum()),
                        sha256=hashlib.sha256(binary.tobytes()).hexdigest())


def binding(obj, index, recipe):
    scene = bpy.context.scene
    scale = scene.unit_settings.scale_length
    require(scene.unit_settings.system == "METRIC" and scale > 0, "explicit metric scene required")
    require(scale == 1 or not recipe.get("height"), "height requires one metre per unit")
    mesh = obj.data
    assigned = field(mesh.polygons, "material_index") == index
    uv = recipe["uv"]
    if uv is not None:
        require(uv in mesh.uv_layers, "missing named UV: " + uv)
        mesh.calc_loop_triangles()
        data = field(mesh.uv_layers[uv].uv, "vector", 2, np.float32)
        tri = field(mesh.loop_triangles, "loops", 3)
        points = data[tri[assigned[field(mesh.loop_triangles, "polygon_index")]]]
        a, b = points[:,1]-points[:,0], points[:,2]-points[:,0]
        require(points.size and points.min() >= 0 and points.max() <= 1 and
                (np.abs(a[:,0]*b[:,1]-a[:,1]*b[:,0]) > 1e-14).all(),
                "missing, degenerate or out-of-tile UV")
    world = np.asarray(obj.matrix_world)
    linear = world[:3,:3]
    lengths = np.linalg.norm(linear, axis=0)
    require(np.isfinite(world).all() and lengths.min() > 1e-8 and np.linalg.det(linear) > 0
            and np.allclose((linear/lengths).T @ (linear/lengths), np.eye(3), atol=1e-6, rtol=0),
            "singular, mirrored or sheared transform")
    mm = lengths * scale * 1000
    vertices = field(mesh.vertices, "co", 3, np.float32)
    for noise in recipe["fields"]:
        require(np.max(np.abs(vertices)*mm)/noise["period_mm"] < 32768,
                "insufficient floating point precision for noise period")
    normals = field(mesh.polygons, "normal", 3, np.float32) @ np.linalg.inv(linear)
    magnitude = np.linalg.norm(normals, axis=1)
    require((magnitude[assigned] > 0).all(), "degenerate target faces")
    normals = normals[assigned] / magnitude[assigned, None]
    anchors, estimates, flags = {}, {}, {}

    def flag(name):
        if name not in flags:
            flags[name], anchors[name] = _flags(obj, assigned, name)
        return flags[name][assigned]

    for mask in recipe["masks"]:
        base = np.clip((normals @ mask["up"] - mask["start"]) /
                       (mask["end"] - mask["start"]), 0., 1.)
        base = base*base*(3.-2.*base)
        available = np.ones(len(base), dtype=bool)
        if mask.get("region"):
            available &= flag(mask["region"])
        if mask.get("guard"):
            available &= ~flag(mask["guard"])
        require(available.any(), "guard blocks entire mask")
        for c in mask["corrections"]:
            require((available & flag(c["anchor"])).any(), "correction outside permitted region: "+c["id"])
        # Diagnostic only. Actual weights are evaluated at shading points, not vertices.
        estimates[mask["layer"]] = dict(allowed_faces=int(available.sum()),
            facing_faces=int((base[available] > 0).sum()), mean_slope=float(base[available].mean()))
    return dict(local=dict(object=obj.name, mesh=obj.data.name, slot=index, geometry=geometry(mesh),
                           anchors=anchors, assigned=int(assigned.sum())),
                mm_per_axis=mm.tolist(), metres_per_unit=scale, world=world.tolist(),
                face_estimates=estimates)
