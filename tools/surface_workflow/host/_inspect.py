"""Derive evidence from RNA, including actual links, independently of the builder."""
import hashlib
import json
import math
from ._graph import EDIT, IMAGE, KEY, MASK, MIX

ROUTES = {
    "pC": {"RGB": "paint.base_color"},
    "pO": {"R": "paint.ao", "G": "paint.roughness", "B": "paint.metallic"},
    "pN": {"RGB": "paint.normal"}, "pH": {"R": "paint.height"},
    "sC": {"RGB": "steel.base_color"},
    "sO": {"R": "steel.ao", "G": "steel.roughness", "B": "steel.metallic"},
    "sN": {"RGB": "steel.normal"}, "chip": {"R": "chip.exposure"},
    "gR": {"R": "grip.roughness"}, "gM": {"R": "grip.coverage"},
}
STATE = "surface_state"
SCHEMA = "surface.native.v1"


def canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def digest(data):
    return hashlib.sha256(data if isinstance(data, bytes) else canonical(data).encode()).hexdigest()


def ratio(value):
    if type(value) not in (float, int) or not 0 <= value <= 1:
        raise ValueError("expected a number in [0, 1]")
    return float(value)


def _named(tree, key):
    candidates = [node for node in tree.nodes if node.get(KEY) == key]
    if len(candidates) != 1:
        raise ValueError("missing or duplicate node: " + key)
    return candidates[0]


def strength_socket(mat):
    # Identify the public interface by stable role and index, never by node display name.
    group = _named(mat.node_tree, "stack")
    if group.bl_idname != "ShaderNodeGroup" or len(group.inputs) != 1 or group.inputs[0].type != "VALUE":
        raise ValueError("invalid public strength port")
    return group.inputs[0]


def _animation(block):
    data = getattr(block, "animation_data", None)
    return bool(data and (data.action or data.drivers or data.nla_tracks))


def _number(value):
    if isinstance(value, float) and not math.isfinite(value):
        return "invalid"
    if value is None or isinstance(value, (int, float, str)):
        return value
    if isinstance(value, (tuple, list)) or hasattr(value, "__iter__"):
        return [_number(v) for v in value]
    return "unsupported"


def _settings(node):
    # Only shader inputs and evaluation properties matter. Names, layout, UI selection
    # and socket labels are deliberately excluded.
    keys = ("operation", "use_clamp", "clamp_factor", "clamp_result", "data_type",
            "factor_mode", "blend_type", "mode", "projection", "projection_blend",
            "interpolation", "extension", "uv_map", "from_instancer", "target",
            "is_active_output", "distribution", "subsurface_method", "space",
            "convention", "base", "invert")
    return {k: _number(getattr(node, k)) for k in keys if hasattr(node, k)}


def _observe(mat, issues):
    nodes, links, images = {}, [], {}
    if _animation(mat):
        issues.append("animated:material")

    def scan(tree, prefix):
        if tree is None or prefix.count("/") > 3:
            issues.append("invalid_tree:" + prefix)
            return
        if _animation(tree):
            issues.append("animated:" + (prefix or "root"))
        for n in tree.nodes:
            key = n.get(KEY)
            if not isinstance(key, str) or not key or "/" in key:
                issues.append("unmanaged_node:" + prefix + n.bl_idname)
                continue
            path = prefix + key
            if path in nodes:
                issues.append("duplicate_node:" + path)
                continue
            props = _settings(n)
            inputs = []
            for i, socket in enumerate(n.inputs):
                default = None
                if socket.enabled and not socket.is_linked and not (path == "stack" and i == 0):
                    default = _number(getattr(socket, "default_value", None))
                inputs.append([socket.identifier, socket.type, socket.enabled, default])
            nodes[path] = [n.bl_idname, n.mute, inputs, props]
            if n.bl_idname == "ShaderNodeTexImage":
                im = n.image
                if not im:
                    issues.append("missing_image:" + path)
                    continue
                ident = im.get(IMAGE)
                props.update(image=ident, colorspace=im.colorspace_settings.name,
                             alpha_mode=im.alpha_mode, source=im.source)
                if ident != key or key in images:
                    issues.append("wrong_image:" + path)
                    continue
                if im.is_dirty or _animation(im):
                    issues.append("dirty_or_animated:" + key)
                packed = im.packed_file
                if not packed or len(im.packed_files) != 1:
                    issues.append("not_packed:" + key)
                raw = packed.data if packed else b""
                images[key] = dict(packed=bool(packed), sha256=digest(raw), size=list(im.size),
                                   colorspace=im.colorspace_settings.name,
                                   bits=raw[24] if len(raw) > 25 else None)
                if key == "gM" and im != mat.get(MASK):
                    issues.append("wrong_mask_pointer")
            elif n.bl_idname == "ShaderNodeGroup":
                scan(n.node_tree, path + "/")
        for edge in tree.links:
            start = prefix + str(edge.from_node.get(KEY, "?"))
            end = prefix + str(edge.to_node.get(KEY, "?"))
            if edge.is_muted or not edge.is_valid or edge.from_node.mute or edge.to_node.mute:
                issues.append("inactive_link:" + start + "->" + end)
                continue
            links.append((start, list(edge.from_node.outputs).index(edge.from_socket),
                          end, list(edge.to_node.inputs).index(edge.to_socket)))

    scan(mat.node_tree, "")
    structure = digest({"nodes": nodes, "edges": sorted(links)})
    return set(links), images, structure


def _trace(links, images):
    # Explicit endpoint checks. A route is reported only if every edge leading from
    # its UV and channel to the intended consumer is present. AO stays independent.
    routes = []
    def edge(src, i, dest, j):
        return (src, i, dest, j) in links

    live = edge("shader", 0, "output", 0)
    for layer, prefix, mix_side in (("paint", "p", 0), ("steel", "s", 1)):
        root = "stack/" + layer
        def source(key, component, to, index):
            node = root + "/" + key
            ok = key in images and edge(root+"/uv", 0, node, 0)
            if component != "RGB":
                ok = ok and edge(node, 0, node+".rgb", 0)
                node += ".rgb"
            return ok and edge(node, 0 if component == "RGB" else "RGB".index(component), to, index)

        for i, (port, kind, shader_input, suffix, component) in enumerate((
                ("Base Color", "RGBA", 0, "C", "RGB"), ("Roughness", "FLOAT", 2, "O", "G"),
                ("Metallic", "FLOAT", 1, "O", "B"), ("Normal", "VECTOR", 6, "N", "RGB"),
                ("AO", "FLOAT", None, "O", "R"))):
            a, b, result = MIX[kind]
            mix = "stack/mix." + port
            ok = edge(root, i, mix, (a, b)[mix_side])
            tail = mix
            if port in ("Normal", "Roughness"):
                tail, slot = ("stack/unit", 0) if port == "Normal" else ("stack/polish", 2)
                ok = ok and edge(mix, result, tail, slot)
                result = 0
            ok = ok and edge(tail, result, "stack/out", i)
            if shader_input is not None:
                ok = ok and live and edge("stack", i, "shader", shader_input)
            if not ok:
                continue
            key = prefix + suffix
            if port == "Normal":
                normal, bump = root+"/normal", root+"/bump"
                if layer == "paint":
                    if not edge(bump, 0, root+"/out", i):
                        continue
                    if source("pH", "R", root+"/height.zero", 0) and edge(root+"/height.zero", 0, bump, 3):
                        routes.append("paint.height")
                    ok = edge(normal, 0, bump, 4)
                else:
                    ok = edge(normal, 0, root+"/out", i)
                ok = ok and source(key, component, normal, 1)
            else:
                ok = source(key, component, root+"/out", i)
            if ok:
                routes.append(ROUTES[key][component])

    if ("chip" in images and live and edge("stack/uv", 0, "stack/chip", 0)
            and edge("stack/chip", 0, "stack/chip.rgb", 0)
            and all(edge("stack/chip.rgb", 0, "stack/mix."+port, 0)
                    for port in ("Base Color", "Roughness", "Metallic", "Normal", "AO"))):
        routes.append("chip.exposure")
    if live and edge("stack/polish", 0, "stack/out", 1) and edge("stack", 1, "shader", 2):
        g = "stack/grip/"
        for key in ("gR", "gM"):
            node = g + key
            if key not in images or not edge(g+"uv", 0, node, 0) or not edge(node, 0, node+".rgb", 0):
                continue
            if key == "gR":
                ok = edge(node+".rgb", 0, g+"out", 1) and edge("stack/grip", 1, "stack/polish", 3)
            else:
                ok = (edge(node+".rgb", 0, g+"weight", 0) and edge("stack/in", 0, "stack/grip", 0)
                      and edge(g+"in", 0, g+"weight", 1) and edge(g+"weight", 0, g+"out", 0)
                      and edge("stack/grip", 0, "stack/polish", 0))
            if ok:
                routes.append(ROUTES[key]["R"])
    return sorted(routes)


def evidence(mat):
    issues = []
    links, images, structure = _observe(mat, issues)
    routes = _trace(links, images)
    for spec in ROUTES.values():
        for route in spec.values():
            if route not in routes:
                issues.append("missing_route:" + route)
    strength = None
    try:
        socket = strength_socket(mat)
        if socket.is_linked:
            issues.append("strength_linked")
        strength = ratio(socket.default_value)
    except (KeyError, ValueError, AttributeError):
        issues.append("invalid_strength")
    pixels = digest({k: im["sha256"] for k, im in images.items()})
    return dict(strength=strength, routes=routes, images=images, structure_sha256=structure,
                pixels_sha256=pixels, issues=issues)


def inspect_material(mat):
    report = evidence(mat)
    report.update(instance_id=None, recorded_strength=None, strength_changed=False)
    issues = report["issues"]
    try:
        state = json.loads(mat[STATE])
        editor = mat[EDIT]
        raw = editor.as_string()
        if editor.use_module or editor.filepath or digest(raw.encode()) != state["edit_sha256"]:
            raise ValueError("invalid edit payload")
        recipe = json.loads(raw)
        if recipe["schema"] != SCHEMA or state["schema"] != SCHEMA:
            raise ValueError("unknown schema")
        report.update(instance_id=recipe["instance_id"], recorded_strength=ratio(recipe["strength"]),
                      strength_changed=recipe["strength"] != report["strength"],
                      revision=recipe["revision"], edit_sha256=state["edit_sha256"])
        if recipe["structure_sha256"] != report["structure_sha256"]:
            issues.append("structure_changed")
        if recipe["pixels_sha256"] != report["pixels_sha256"]:
            issues.append("pixels_changed")
        for key, row in recipe["images"].items():
            actual = report["images"].get(key, {})
            if actual.get("sha256") != row["sha256"] or actual.get("size") != recipe["size"]:
                issues.append("image_changed:" + key)
    except (KeyError, TypeError, ValueError, AttributeError, ReferenceError):
        issues.append("invalid_edit_data")
    return report
