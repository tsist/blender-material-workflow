"""Read-only Blender surface sampling. No bpy import, registration or writes on import."""
from copy import deepcopy
import math


def _geometry(obj, scene, factor):
    if (obj.type != "MESH" or obj.mode != "OBJECT" or obj.library or obj.data.library
            or obj.modifiers or obj.data.shape_keys or obj.is_instancer
            or scene.objects.get(obj.name) != obj or obj.matrix_world.to_3x3().determinant() <= 0):
        raise ValueError(f"{obj.name}: expected a local static mesh in the current scene, positive determinant")
    m = obj.matrix_world.copy()
    me = obj.data
    if not me.loop_triangles or len(me.loop_triangles) > 150000 or len(me.vertices) > 300000:
        raise ValueError("empty mesh or mesh budget exceeded")
    return {"object": obj.name, "vertices": [[float(x)*factor for x in m @ v.co] for v in me.vertices],
            "triangles": [list(t.vertices) for t in me.loop_triangles]}


def extract(obj, index: int, spec: dict) -> dict:
    """Return the request for surface_grip::execute. Explicit slot, named UV and attribute bindings.
    The caller freezes the scene, identity, graph and all input/output paths.
    """
    import bpy
    scene = bpy.context.scene
    if type(index) is not int or not 0 <= index < len(obj.material_slots):
        raise ValueError("missing material slot")
    if not isinstance(spec, dict) or set(spec) - {
        "uv", "size", "bindings", "anchor", "anchors", "parameters", "mode", "instance",
        "site", "preset", "coverage_png", "effects", "neighbours", "reference", "prior",
        "rebind", "probes", "exports", "gravity_world"
    }:
        raise ValueError("unknown grip specification")
    req = deepcopy(spec)
    factor = scene.unit_settings.scale_length * 1000.
    if not math.isfinite(factor) or factor <= 0 or scene.unit_settings.system == "NONE":
        raise ValueError("explicit physical unit scale required")
    geo = _geometry(obj, scene, factor)
    mesh = obj.data
    uv_name = req.pop("uv")
    layer = mesh.uv_layers.get(uv_name)
    if not layer:
        raise ValueError(f"missing UV {uv_name}")
    triangles = [t for t in mesh.loop_triangles if t.material_index == index]
    if not triangles:
        raise ValueError("no faces on the effective slot")
    slot = obj.material_slots[index]
    target = {"object": obj.name, "mesh": mesh.name, "slot": index, "slot_link": slot.link,
              "material": slot.material.name if slot.material else None,
              "scene": scene.name, "frame": scene.frame_current, "uv": uv_name, "mm_per_unit": factor}
    geom = {"vertices": geo["vertices"], "triangles": [
        {"v": list(t.vertices), "face": t.polygon_index,
         "uv": [list(layer.uv[i].vector) for i in t.loops]} for t in triangles]}
    fields = {}
    bindings = req.get("bindings", {})
    for role, name in bindings.items():
        attr = mesh.attributes.get(name)
        if attr is None:
            continue  # Rust reports all missing inputs in a single preflight.
        if (attr.data_type not in ("FLOAT", "INT", "BOOLEAN")
                or attr.domain not in ("FACE", "POINT", "CORNER")
                or role not in ("coverage", "add", "erase") and attr.domain != "FACE"):
            raise ValueError(f"{role}: invalid attribute type/domain: {name}")
        def corners(t):
            ids = {"FACE": [t.polygon_index]*3, "POINT": t.vertices, "CORNER": t.loops}[attr.domain]
            return [float(attr.data[i].value) for i in ids]
        fields[role] = {"name": name, "domain": attr.domain,
                        "values": [corners(t) for t in triangles]}
    def other(name):
        if name == obj.name:
            raise ValueError("self reference is not a neighbour or projection source")
        item = scene.objects.get(name)
        return _geometry(item, scene, factor) if item else None
    neighbours = req.pop("neighbours", [])
    secondary = [other(n) for n in neighbours]
    reference = req.pop("reference", None)
    req.setdefault("gravity_world", list(scene.gravity) if scene.use_gravity else [0, 0, 0])
    req.update(schema="surface.grip.v1", target=target, geometry=geom, fields=fields,
               secondary=[o for o in secondary if o], primary=other(reference) if reference else None)
    return req
