"""Read native RNA. Verify typed paths through the actual group and active output."""
from hashlib import sha256
import json
import math
import struct

from ._graph import KEY, IMAGE, STATE, EDIT, MIX, TYPES, PORTS, image_filters, validate_gate

NATIVE = "surface.layers.native.v1"


def dump(obj):
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def digest(obj):
    return sha256(obj if isinstance(obj, bytes) else dump(obj).encode()).hexdigest()


def check_plan(plan):
    def canonical(v):
        if isinstance(v, list):
            return [canonical(x) for x in v]
        if isinstance(v, dict):
            return {k: canonical(x) for k, x in v.items()}
        if type(v) in (int, float):
            return ["#f64", struct.pack(">d", v).hex()]
        return v
    if (plan.get("schema") != "surface.layers.compiled.v1"
            or plan.get("sha256") != digest(canonical({k: v for k, v in plan.items() if k != "sha256"}))):
        raise ValueError("expected unmodified Rust layers.prepare recipe")
    image_filters(plan["spec"])  # Reject conflicting sampler roles before creating any Blender data.


def ratio(x):
    if type(x) not in (int, float) or not 0 <= x <= 1:
        raise ValueError("invalid unit-interval parameter")
    return float(x)


def one(tree, key):
    found = [n for n in tree.nodes if n.get(KEY) == key]
    if len(found) != 1:
        raise ValueError("missing or duplicate node: " + key)
    return found[0]


def _value(v):
    if isinstance(v, float) and not math.isfinite(v):
        raise ValueError("nonfinite socket")
    if v is None or isinstance(v, (str, int, float)):
        return v
    return [_value(i) for i in v]


def _animated(block):
    a = getattr(block, "animation_data", None)
    return bool(a and (a.action or a.drivers or a.nla_tracks))


# 5.3.0 factory settings used by the constructor. Include deviations in the
# fingerprint, keeping the original v1 signature for unaffected materials.
_MAPPING = dict(vector_type="POINT", translation=[0., 0., 0.], rotation=[0., 0., 0.],
                scale=[1., 1., 1.], min=[0., 0., 0.], max=[1., 1., 1.],
                use_min=False, use_max=False, mapping_x="X", mapping_y="Y", mapping_z="Z", mapping="FLAT")
_CULLING = dict(use_backface_culling=False, use_backface_culling_shadow=False,
                use_backface_culling_lightprobe_volume=True)


class Graph:
    def __init__(self, tree, issues, prefix):
        if tree.library or _animated(tree):
            issues.append("linked_or_animated:" + prefix)
        self.nodes, self.edges, self.snapshot = {}, {}, {}
        for n in tree.nodes:
            key = n.get(KEY)
            if not isinstance(key, str) or not key or key in self.nodes:
                issues.append("foreign_or_duplicate:" + prefix + n.name)
                continue
            self.nodes[key] = n
            keys = ("operation", "use_clamp", "clamp_factor", "clamp_result", "data_type",
                    "factor_mode", "blend_type", "mode", "projection", "projection_blend",
                    "interpolation", "extension", "uv_map", "from_instancer", "target",
                    "is_active_output", "distribution", "subsurface_method", "space",
                    "convention", "base", "invert", "use_alpha", "mute", "attribute_name", "attribute_type")
            props = {k: _value(getattr(n, k)) for k in keys if hasattr(n, k)}
            if hasattr(n, "texture_mapping"):
                mapping = {k: _value(getattr(n.texture_mapping, k)) for k in _MAPPING}
                if mapping != _MAPPING:
                    props["texture_mapping"] = mapping
                    issues.append("texture_mapping_changed:" + key)
            if n.type == "TEX_IMAGE" and n.image:
                im = n.image
                props.update(image=im.get(IMAGE), alpha=im.alpha_mode, role=im.colorspace_settings.name,
                             source=im.source)
            if n.type == "GROUP" and key != "stack":
                issues.append("foreign_group:" + key)
            if n.mute:
                issues.append("muted:" + key)
            self.snapshot[key] = [n.bl_idname, props, self.sockets(n, False), self.sockets(n, True)]
        for e in tree.links:
            a, b = e.from_node.get(KEY), e.to_node.get(KEY)
            if (a not in self.nodes or b not in self.nodes or e.is_muted or not e.is_valid
                    or e.from_node.mute or e.to_node.mute):
                issues.append("inactive_link:" + str(a) + "->" + str(b))
                continue
            self.edges[b, list(e.to_node.inputs).index(e.to_socket)] = (
                a, list(e.from_node.outputs).index(e.from_socket))

    @staticmethod
    def sockets(n, outputs):
        desc = []
        for s in (n.outputs if outputs else n.inputs):
            default = None
            if ((outputs and n.type in ("RGB", "VALUE")) or
                    (not outputs and n.type != "GROUP" and s.enabled and not s.is_linked)):
                default = _value(getattr(s, "default_value", None))
            desc.append([s.identifier, s.type, s.enabled, default])
        return desc

    def signature(self):
        return [self.snapshot, sorted(self.edges.items())]

    def edge(self, path, src, i, dst, j):
        a, b = self.nodes[src], self.nodes[dst]
        if isinstance(i, str):
            i = list(a.outputs).index(a.outputs[i])
        if isinstance(j, str):
            j = list(b.inputs).index(b.inputs[j])
        if self.edges.get((dst, j)) != (src, i):
            raise ValueError(f"missing {src}[{i}] -> {dst}[{j}]")
        path.append([src, a.outputs[i].identifier, dst, b.inputs[j].identifier])


def _trace(root, g, plan, l, p, images, face_gate):
    # Explicitly check A vs B, the split component, the mask Factor and every
    # downstream consumer. Do not infer connectivity from a matching node label.
    spec = plan["spec"]
    port, ch, s, lid = p["port"], p["channel"], p["source"], l["id"]
    pin, path = "port:" + port, []
    def edge(*args):
        g.edge(path, *args)
    if s["kind"] == "image":
        k, component = s["image"], s["component"]
        if k not in images:
            raise ValueError("image unavailable")
        origin, socket = "tex:" + k, 0
        edge("uv", 0, origin, 0)
        if component != "RGB":
            edge(origin, 0, "split:" + k, 0)
            origin, socket = "split:" + k, "RGB".index(component)
    else:
        origin, socket = "src:" + port, 0
        if s["kind"] == "checker":
            edge("uv", 0, origin, "Vector")
            edge(origin, "Fac", "range:" + port, 0)
            origin, socket = "range:" + port, MIX[TYPES.get(ch, "FLOAT")][2]
    if ch == "ior":
        edge(origin, socket, "ior_scale:" + port, 0)
        origin, socket = "ior_scale:" + port, 0
    edge(origin, socket, pin, int(ch in TYPES))
    tail = pin
    if ch in ("exposure", "coverage"):
        if ch == "exposure":
            edge(pin, 0, "invert:" + lid, 1)
            tail = "invert:" + lid
        if l["kind"] != "final_weight":
            edge(tail, 0, "gain:" + lid, 0)
            edge("controls", lid, "gain:" + lid, 1)
            tail = "gain:" + lid
        edge(tail, 0, "weight:" + lid, 0)
        tail = "weight:" + lid
        if face_gate and face_gate["layer"] == lid:
            for role in ("contact", "guard"):
                edge("face:" + role, 2, "binary:" + role, 0)
            edge("binary:guard", 0, "face:allow", 1)
            edge(tail, 0, "face:contact_weight", 0)
            edge("binary:contact", 0, "face:contact_weight", 1)
            edge("face:contact_weight", 0, "face:weight", 0)
            edge("face:allow", 0, "face:weight", 1)
            tail = "face:weight"
        edge(tail, 0, "out", "W:" + lid)
    elif ch == "height":
        edge(pin, 0, "center:" + lid, 0)
        edge("center:" + lid, 0, "bump:" + lid, "Height")
        tail = "bump:" + lid
    elif ch == "normal":
        edge(pin, 0, "normal:" + lid, "Color")
        tail = "normal:" + lid
        if any(q["channel"] == "height" for q in l["inputs"]):
            edge(tail, 0, "bump:" + lid, "Normal")
            tail = "bump:" + lid

    for target in plan["consumers"][port]:
        src, idx, found = tail, 0, False
        a, b, result = MIX[TYPES.get(target, "FLOAT")]
        for layer in spec["layers"]:
            current = layer["id"]
            if current == lid:
                found = True
            if not found or layer["kind"] == "base" or not any(q["channel"] == target for q in layer["inputs"]):
                continue
            mix = "mix:" + current + ":" + target
            which = a if current != lid else (0 if ch in ("exposure", "coverage") else b)
            edge(src, idx, mix, which)
            src, idx = mix, result
            if target == "normal":
                edge(src, idx, "unit:" + current, 0)
                src, idx = "unit:" + current, 0
        edge(src, idx, "out", PORTS[target])
        if target != "ao":
            expected = TYPES.get(target, "VALUE")
            if (g.nodes["out"].inputs[PORTS[target]].type != expected
                    or root.nodes["stack"].outputs[PORTS[target]].type != expected
                    or root.nodes["shader"].inputs[PORTS[target]].type != expected):
                raise ValueError("wrong output socket type: " + target)
            root.edge(path, "stack", PORTS[target], "shader", PORTS[target])
            root.edge(path, "shader", 0, "output", "Surface")
        elif root.nodes["stack"].outputs["AO"].is_linked:
            raise ValueError("AO is no longer separate")
    return dict(layer=lid, enabled=l["enabled"], channel=ch, source=s,
                consumers=plan["consumers"][port], edges=path)


def _observed(g, issues, plan):
    """Record actual interpretation, including changed settings on damaged graphs."""
    spec = plan["spec"]
    uv = g.nodes["uv"].uv_map
    data = dict(uv=uv, textures={}, normal={}, height={}, weights={}, checkers={})
    filters = image_filters(spec)
    if uv != spec["uv"]:
        issues.append("uv_changed")
    for row in spec["images"]:
        k = row["id"]
        tex = g.nodes["tex:" + k]
        data["textures"][k] = dict(extension=tex.extension, filter=tex.interpolation,
                                   expected_filter=filters[k], projection=tex.projection)
        if (tex.extension, tex.interpolation, tex.projection) != ("EXTEND", filters[k], "FLAT"):
            issues.append("sampling_changed:" + k)
    for layer in spec["layers"]:
        lid = layer["id"]
        if layer["kind"] != "base":
            value = g.nodes["weight:" + lid].inputs[1].default_value
            data["weights"][lid] = dict(gate=value, final=layer["kind"] == "final_weight")
            if value != float(layer["enabled"]):
                issues.append("gate_changed:" + lid)
        for port in layer["inputs"]:
            if port["channel"] == "normal":
                n = g.nodes["normal:" + lid]
                data["normal"][lid] = dict(uv=n.uv_map, space=n.space, convention=n.convention)
                if (n.uv_map, n.space, n.convention) != (uv, "TANGENT", "OPENGL"):
                    issues.append("normal_changed:" + lid)
            if port["channel"] == "height":
                zero = g.nodes["center:" + lid].inputs[1].default_value
                scale = g.nodes["bump:" + lid].inputs["Distance"].default_value
                data["height"][lid] = dict(zero=zero, metres_per_unit=scale)
                if (not math.isclose(scale, spec["height"]["metres_per_unit"], rel_tol=1e-6)
                        or not math.isclose(zero, spec["height"]["zero"], rel_tol=1e-6)):
                    issues.append("height_changed:" + lid)
            s = port["source"]
            if port["channel"] == "ior":
                key = port["port"]
                mul, add = g.nodes["ior_scale:" + key], g.nodes["port:" + key]
                actual = data.setdefault("ior", {})[key] = dict(
                    operations=[mul.operation, add.operation],
                    scale=mul.inputs[1].default_value, offset=add.inputs[1].default_value,
                    clamped=mul.use_clamp or add.use_clamp)
                if (s.get("encoding") != "ior_x3_plus_1" or mul.inputs[1].is_linked or add.inputs[1].is_linked
                        or actual != dict(operations=["MULTIPLY", "ADD"], scale=3., offset=1., clamped=False)):
                    issues.append("ior_changed:" + key)
            if s["kind"] == "checker":
                key = port["port"]
                scale = g.nodes["src:" + key].inputs["Scale"].default_value
                data["checkers"][key] = scale
                if not math.isclose(scale, s["scale"], rel_tol=1e-6):
                    issues.append("checker_changed:" + key)
    return data


def evidence(mat, plan, face_gate=None):
    issues = []
    validate_gate(plan["spec"], face_gate)
    if mat.library or _animated(mat):
        issues.append("linked_or_animated:material")
    root = Graph(mat.node_tree, issues, "material")
    stack = root.nodes["stack"]
    tree = stack.node_tree
    g = Graph(tree, issues, "stack")
    iface = [[s.identifier, s.name, s.in_out, s.socket_type,
              *[_value(getattr(s, a, None)) for a in ("min_value", "max_value", "default_value")]]
             for s in tree.interface.items_tree if s.item_type == 'SOCKET']
    if tree.users != 1:
        issues.append("shared_group")
    if not root.nodes["output"].is_active_output or not g.nodes["out"].is_active_output:
        issues.append("inactive_output")
    images, routes, controls = {}, {}, {}
    for row in plan["spec"]["images"]:
        k = row["id"]
        im = g.nodes["tex:" + k].image
        if not im or im.get(IMAGE) != k:
            issues.append("missing_image:" + k)
            continue
        if im.library or im.users != 1 or _animated(im) or im.is_dirty:
            issues.append("dirty_shared_or_linked:" + k)
        if not im.packed_file or len(im.packed_files) != 1:
            issues.append("not_packed:" + k)
            continue
        raw = im.packed_file.data
        row_actual = images[k] = dict(packed=True, sha256=digest(raw), bits=raw[24],
                                      colorspace=im.colorspace_settings.name, size=list(im.size))
        if (row_actual["sha256"] != row["sha256"] or row_actual["bits"] != row["bits"]
                or row_actual["size"] != row["size_px"] or row_actual["colorspace"] != row["role"]
                or im.alpha_mode != "CHANNEL_PACKED" or not im.has_data):
            issues.append("image_changed:" + k)
    for l in plan["spec"]["layers"]:
        if l["kind"] not in ("base", "final_weight"):
            control = stack.inputs[l["id"]]
            if control.type != 'VALUE' or control.is_linked:
                issues.append("public_input_replaced:" + l["id"])
            controls[l["id"]] = ratio(control.default_value)
        for p in l["inputs"]:
            try:
                routes[p["port"]] = _trace(root, g, plan, l, p, images, face_gate)
            except (ValueError, KeyError, IndexError) as exc:
                issues.append("broken_route:" + p["port"] + ":" + str(exc))
    observed = _observed(g, issues, plan)
    if face_gate:
        attrs = observed["face_gate"] = {}
        for role in ("contact", "guard"):
            n, threshold = g.nodes["face:" + role], g.nodes["binary:" + role]
            attrs[role] = dict(name=n.attribute_name, source=n.attribute_type,
                               operation=threshold.operation, cutoff=threshold.inputs[1].default_value)
            if attrs[role] != dict(name=face_gate[role], source="GEOMETRY", operation="GREATER_THAN", cutoff=.5):
                issues.append("face_gate_changed:" + role)
    signature = [root.signature(), g.signature(), iface]
    observed["culling"] = {k: getattr(mat, k) for k in _CULLING}
    if observed["culling"] != _CULLING:
        issues.append("backface_culling_changed")
        signature.append(observed["culling"])
    return dict(issues=issues, face_gate=face_gate, images=images, controls=controls,
                routes=sorted(routes), traces=routes, observed=observed,
                pixels_sha256=digest({k: v["sha256"] for k, v in images.items()}),
                structure_sha256=digest(signature))


def inspect_material(mat) -> dict:
    result = dict(issues=[], instance_id=None, routes=[], images={}, controls={}, changes={})
    try:
        state = json.loads(mat[STATE])
        editor = mat[EDIT]
        raw = editor.as_string()
        if (state["schema"] != NATIVE or state["edit_sha256"] != digest(raw.encode())
                or editor.use_module or editor.library or editor.filepath or editor.users != 1):
            raise ValueError("invalid or shared edit payload")
        data = json.loads(raw)
        plan = data["recipe"]
        check_plan(plan)
        if data["schema"] != NATIVE or data["instance_id"] != state["instance_id"]:
            raise ValueError("schema or instance mismatch")
        result.update(instance_id=data["instance_id"], revision=data["revision"],
                      recipe_sha256=plan["sha256"], edit_sha256=state["edit_sha256"],
                      unbound=plan["spec"]["unbound"], sampling=plan["sampling"],
                      order=[l["id"] for l in plan["spec"]["layers"]], recorded_controls=data["controls"])
        result.update(evidence(mat, plan, data.get("face_gate")))
        for field in ("structure_sha256", "pixels_sha256"):
            if result[field] != data[field]:
                result["issues"].append(field.split("_")[0] + "_changed")
        result["changes"] = {k: v for k, v in result["controls"].items() if data["controls"][k] != v}
    except (AttributeError, KeyError, TypeError, ValueError, IndexError, ReferenceError, RuntimeError, OverflowError) as exc:
        result["issues"].append("invalid_native:" + str(exc))
    return result
