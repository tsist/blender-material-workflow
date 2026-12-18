"""Translate a validated stack into one stock shader group. No context or file writes."""
KEY = "sl_key"
IMAGE = "sl_image"
EDIT = "surface_layers_edit"
STATE = "surface_layers_state"
PORTS = {"base_color": "Base Color", "roughness": "Roughness", "metallic": "Metallic",
         "normal": "Normal", "ao": "AO", "alpha": "Alpha",
         "transmission": "Transmission Weight", "ior": "IOR",
         "coat_weight": "Coat Weight", "coat_roughness": "Coat Roughness",
         "sheen_weight": "Sheen Weight", "sheen_roughness": "Sheen Roughness",
         "sheen_tint": "Sheen Tint"}
TYPES = {"base_color": "RGBA", "normal": "VECTOR", "sheen_tint": "RGBA"}
MIX = {"FLOAT": (2, 3, 0), "VECTOR": (4, 5, 1), "RGBA": (6, 7, 2)}


def image_filters(spec):
    """One sampler per image ID. Never promote ordinary data to nearest."""
    filters = {}
    for layer in spec["layers"]:
        for port in layer["inputs"]:
            source = port["source"]
            if source["kind"] != "image":
                continue
            key = source["image"]
            final = layer["kind"] == "final_weight" and port["channel"] == "coverage"
            mode = "Closest" if final else "Linear"
            if filters.setdefault(key, mode) != mode:
                raise ValueError(f"mixed sampling for image {key}: bind final weight under a separate image ID")
    return filters


def validate_gate(spec, gate):
    if gate is None:
        return
    if (not isinstance(gate, dict) or set(gate) != {"layer", "contact", "guard"}
            or not all(isinstance(v, str) and v.strip() and "\0" not in v
                       and len(v.encode("utf-8")) <= 63 for v in gate.values())
            or gate["contact"] == gate["guard"]
            or not any(l["id"] == gate["layer"] and l["kind"] == "final_weight" for l in spec["layers"])):
        raise ValueError("face_gate requires one final_weight layer and two distinct FACE attribute names")


def _gate(tree, weight, gate):
    # Sample each facet separately at the shading point. A filtered or
    # low-resolution texture cannot determine which side of a face edge won.
    flags = {}
    for role in ("contact", "guard"):
        attr = node(tree, "face:" + role, "ShaderNodeAttribute")
        attr.attribute_type = "GEOMETRY"
        attr.attribute_name = gate[role]
        flags[role] = op(tree, "binary:" + role, "GREATER_THAN", attr.outputs[2], 0.5)
    permitted = op(tree, "face:allow", "SUBTRACT", 1.0, flags["guard"])
    restricted = op(tree, "face:contact_weight", "MULTIPLY", weight, flags["contact"])
    return op(tree, "face:weight", "MULTIPLY", restricted, permitted, True)


def node(tree, key, kind):
    n = tree.nodes.new(kind)
    n[KEY] = key
    n.name = n.label = key
    n.width = 190
    return n


def op(tree, key, operation, a, b, clamp=False):
    n = node(tree, key, "ShaderNodeMath")
    n.operation, n.use_clamp = operation, clamp
    for i, source in enumerate((a, b)):
        if isinstance(source, (int, float)):
            n.inputs[i].default_value = source
        else:
            tree.links.new(source, n.inputs[i])
    return n.outputs[0]


def mix(tree, key, channel, weight, a, b):
    n = node(tree, key, "ShaderNodeMix")
    n.data_type = TYPES.get(channel, "FLOAT")
    n.clamp_factor = True
    i, j, k = MIX[n.data_type]
    tree.links.new(weight, n.inputs[0])
    for index, source in ((i, a), (j, b)):
        if isinstance(source, list):
            n.inputs[index].default_value = (*source, 1.0)
        elif isinstance(source, (int, float)):
            n.inputs[index].default_value = source
        else:
            tree.links.new(source, n.inputs[index])
    return n.outputs[k]


def bind(tree, uv, images, spec):
    signals = {}
    filters = image_filters(spec)
    for row in spec["images"]:
        key = row["id"]
        tex = node(tree, "tex:" + key, "ShaderNodeTexImage")
        tex.width = 230
        tex.image = images[key]
        tex.extension, tex.interpolation = 'EXTEND', filters[key]
        tree.links.new(uv, tex.inputs[0])
        signals[key, "RGB"] = tex.outputs[0]
        if any(r["component"] != "RGB" for r in row["bindings"]):
            separate = node(tree, "split:" + key, "ShaderNodeSeparateColor")
            separate.mode = 'RGB'
            tree.links.new(tex.outputs[0], separate.inputs[0])
            for i, c in enumerate("RGB"):
                signals[key, c] = separate.outputs[i]
    return signals


def source(tree, uv, images, p):
    port, ch, s = p["port"], p["channel"], p["source"]
    color = ch in TYPES  # Normal is still a packed RGB signal at this point.
    key = "src:" + port
    if s["kind"] == "image":
        out = images[s["image"], s["component"]]
    elif s["kind"] == "constant":
        n = node(tree, key, "ShaderNodeRGB" if color else "ShaderNodeValue")
        out = n.outputs[0]
        out.default_value = (*s["value"], 1.0) if color else s["value"]
    elif s["kind"] == "checker":
        n = node(tree, key, "ShaderNodeTexChecker")
        tree.links.new(uv, n.inputs["Vector"])
        n.inputs["Scale"].default_value = s["scale"]
        out = mix(tree, "range:" + port, ch, n.outputs["Fac"], s["low"], s["high"])
    else:
        raise ValueError("unknown source")
    # An explicit typed pin at every stable input makes reused image
    # channels independently traceable even when their destinations differ.
    key = "port:" + port
    if ch == "ior":
        if s["kind"] != "image" or s.get("encoding") != "ior_x3_plus_1":
            raise ValueError("expected explicitly encoded IOR image: " + port)
        # Decode before mixing. Only the layer weight is clamped to [0,1].
        scaled = op(tree, "ior_scale:" + port, "MULTIPLY", out, 3.0)
        return op(tree, key, "ADD", scaled, 1.0)
    if color:
        pin = node(tree, key, "ShaderNodeMixRGB")
        pin.inputs[0].default_value = 0.0
        tree.links.new(out, pin.inputs[1])
        return pin.outputs[0]
    return op(tree, key, "MULTIPLY", out, 1.0)


def surface_normal(tree, spec, values, layer):
    n = node(tree, "normal:" + layer, "ShaderNodeNormalMap")
    n.space, n.convention = "TANGENT", "OPENGL"
    n.uv_map = spec["normal"]["basis_uv"]
    tree.links.new(values["normal"], n.inputs["Color"])
    if "height" not in values:
        return n.outputs[0]
    h = spec["height"]
    centered = op(tree, "center:" + layer, "SUBTRACT", values["height"], h["zero"])
    bump = node(tree, "bump:" + layer, "ShaderNodeBump")
    bump.inputs["Distance"].default_value = h["metres_per_unit"]
    tree.links.new(centered, bump.inputs["Height"])
    tree.links.new(n.outputs[0], bump.inputs["Normal"])
    return bump.outputs[0]


def _layout(tree):
    # Longest path columns. Reserve space for expanded image, mix and checker nodes.
    depths, y = {}, {}
    for n in tree.nodes:
        if n.type == "GROUP_OUTPUT":
            continue
        level = max((depths[e.from_node] + 1 for s in n.inputs for e in s.links), default=0)
        depths[n] = level
        n.location = (level * 285 - 1460, y.get(level, 640))
        height = 390 if n.type == "TEX_IMAGE" else 320
        if n.type == "GROUP_INPUT":
            height = max(height, len(n.outputs) * 26 + 90)
        y[level] = n.location.y - height
    tree.nodes["out"].location = ((max(depths.values()) + 1) * 285 - 1460, 580)


def make_graph(mat, plan, images, face_gate=None):
    import bpy
    spec = plan["spec"]
    root = mat.node_tree
    root.nodes.clear()  # Only the newly created material.
    tree = bpy.data.node_groups.new(mat.name + " · Layers", "ShaderNodeTree")
    new = tree.interface.new_socket
    for ch, label in PORTS.items():
        if ch in plan["outputs"]:
            typ = {"VECTOR": "Vector", "RGBA": "Color"}.get(TYPES.get(ch), "Float")
            new(name=label, in_out="OUTPUT", socket_type="NodeSocket" + typ)
    public = []
    for layer in sorted(spec["layers"][1:], key=lambda row: row["id"]):
        lid = layer["id"]
        new(name="W:" + lid, in_out="OUTPUT", socket_type="NodeSocketFloat")
        if layer["kind"] != "final_weight":
            sock = new(name=lid, in_out="INPUT", socket_type="NodeSocketFloat")
            sock.min_value, sock.max_value = 0.0, 1.0
            sock.default_value = layer["strength"]
            public.append(lid)
    group = node(root, "stack", "ShaderNodeGroup")
    group.node_tree, group.location, group.width = tree, (-480, 240), 260
    shader = node(root, "shader", "ShaderNodeBsdfPrincipled")
    shader.location, shader.width = (-110, 240), 260
    for ch in plan["outputs"]:
        if ch != "ao":
            label = PORTS[ch]
            root.links.new(group.outputs[label], shader.inputs[label])
    out = node(root, "output", "ShaderNodeOutputMaterial")
    out.location = (260, 240)
    root.links.new(shader.outputs[0], out.inputs["Surface"])
    controls = node(tree, "controls", "NodeGroupInput") if public else None
    dst = node(tree, "out", "NodeGroupOutput")
    uv = node(tree, "uv", "ShaderNodeUVMap")
    uv.uv_map = spec["uv"]
    signals = bind(tree, uv.outputs[0], images, spec)
    results = {}
    for l, step in zip(spec["layers"], plan["steps"], strict=True):
        lid = l["id"]
        values = {p["channel"]: source(tree, uv.outputs[0], signals, p) for p in l["inputs"]}
        if "normal" in values:
            values["normal"] = surface_normal(tree, spec, values, lid)
        if l["kind"] != "base":
            mask = values.get("coverage", 1.0)
            if "exposure" in values:
                mask = op(tree, "invert:" + lid, "SUBTRACT", 1.0, values["exposure"])
            if lid in public:
                group.inputs[lid].default_value = l["strength"]
                mask = op(tree, "gain:" + lid, "MULTIPLY", mask, controls.outputs[lid], True)
            weight = op(tree, "weight:" + lid, "MULTIPLY", mask, float(l["enabled"]), True)
            if face_gate and face_gate["layer"] == lid:
                weight = _gate(tree, weight, face_gate)
            tree.links.new(weight, dst.inputs["W:" + lid])
        for ch in step["writes"]:
            signal = values[ch]
            if ch in step["below"]:
                prior = results[step["below"][ch], ch]
                signal = mix(tree, "mix:" + lid + ":" + ch, ch, weight, prior, signal)
                if ch == "normal":
                    unit = node(tree, "unit:" + lid, "ShaderNodeVectorMath")
                    unit.operation = "NORMALIZE"
                    tree.links.new(signal, unit.inputs[0])
                    signal = unit.outputs[0]
            results[lid, ch] = signal
    for ch, lid in plan["outputs"].items():
        tree.links.new(results[lid, ch], dst.inputs[PORTS[ch]])
    _layout(tree)
