"""Standard nodes only. Reinspect actual links and decoded, packed pixels after reopening."""
from hashlib import sha256

import bpy
import numpy as np
from contract import COLOR, check, local, white_endpoint
from geometry import simple, target


PORTS = {"base_color": "Base Color", "roughness": "Roughness", "metallic": "Metallic",
         "normal": "Normal", "coat_weight": "Coat Weight", "coat_roughness": "Coat Roughness",
         "ior": "IOR", "sheen_weight": "Sheen Weight",
         "sheen_roughness": "Sheen Roughness", "sheen_tint": "Sheen Tint"}


def space(role):
    return "sRGB" if role in COLOR else "Non-Color"


def build(t, index, root):
    obj = target(t)
    mat = bpy.data.materials.new(f"Assembly {index+1:02d} · {obj.name} · {t['slot']}")
    if obj.material_slots:
        old = obj.material_slots[t["slot"]].material
        check(not old or simple(old) == simple(mat), "OCCUPIED_NONDEFAULT_TARGET")
    tree = mat.node_tree
    tree.nodes.clear()

    def node(kind, name, x, y):
        n = tree.nodes.new("ShaderNode" + kind)
        n.name, n.location = name, (x, y)
        return n

    link = tree.links.new
    out = node("OutputMaterial", "Output", 360, 350)
    bsdf = node("BsdfPrincipled", "Principled", 0, 350)
    bsdf.width = 270
    link(bsdf.outputs[0], out.inputs["Surface"])
    uv = node("UVMap", "UV", -975, 375)
    uv.uv_map = t["uv"]
    for i, role in enumerate(k for k in [*PORTS, "height", "ao"] if k in t["maps"]):
        entry = t["maps"][role]
        path = local(root / entry["path"])
        data = path.read_bytes()
        check(sha256(data).hexdigest() == entry["sha256"], "STAGED_MAP_DRIFT")
        image = bpy.data.images.load(str(path), check_existing=False)
        image.colorspace_settings.name = space(role)
        image.filepath_raw = "//" + entry["path"]
        image.pack(data=data, data_len=len(data))
        image.reload()
        y = 700 - i*320
        tex = node("TexImage", role, -720, y)
        tex.label = "Height" if role == "height" else PORTS.get(role, "AO · separate")
        tex.extension = "EXTEND"
        tex.image = image
        link(uv.outputs["UV"], tex.inputs["Vector"])
        signal = tex.outputs["Color"]
        if role == "ao":
            continue
        if role == "normal":
            norm = node("NormalMap", "Tangent +Y", -330, y)
            norm.space, norm.convention, norm.uv_map = "TANGENT", "OPENGL", t["uv"]
            norm.inputs["Strength"].default_value = 1.0
            link(signal, norm.inputs["Color"])
            signal = norm.outputs["Normal"]
            if "height" in t["maps"]:
                continue
        if role == "height":
            split = node("SeparateColor", "Height R", -460, y)
            split.mode = "RGB"
            center = node("Math", "Zero level", -270, y)
            center.operation = "SUBTRACT"
            center.inputs[1].default_value = entry["zero"]
            bump = node("Bump", "Height once", -70, y)
            bump.inputs["Distance"].default_value = entry["metres_per_unit"]
            link(signal, split.inputs[0])
            link(split.outputs[0], center.inputs[0])
            link(center.outputs[0], bump.inputs["Height"])
            link(tree.nodes["Tangent +Y"].outputs["Normal"], bump.inputs["Normal"])
            link(bump.outputs["Normal"], bsdf.inputs["Normal"])
            continue
        if role == "ior":
            math = node("Math", "IOR decode", -330, y)
            math.operation = "MULTIPLY_ADD"
            math.inputs[1].default_value, math.inputs[2].default_value = 3., 1.
            link(signal, math.inputs[0])
            signal = math.outputs[0]
        link(signal, bsdf.inputs[PORTS[role]])
    if not obj.material_slots:
        obj.data.materials.append(mat)
    else:
        obj.material_slots[t["slot"]].material = mat


def inspect_image(image, role, entry, n):
    label = entry["path"]
    check(image and image.source == "FILE" and image.users == 1 and len(image.packed_files) == 1
          and image.filepath_raw == image.packed_files[0].filepath == "//" + label,
          "PACK_OR_PATH " + label)
    actual = sha256(image.packed_file.data).hexdigest()
    check(actual == entry["sha256"] and image.colorspace_settings.name == space(role)
          and list(image.size) == [n, n] and image.is_float and image.channels == 4,
          "IMAGE_BINDING " + label)
    pixels = np.empty(n*n*4, dtype=np.float32)
    image.pixels.foreach_get(pixels)
    rgb = pixels.reshape(n, n, 4)[:, :, :3]
    check(np.isfinite(rgb).all() and rgb.min() >= -1e-5, "PIXEL_RANGE")
    endpoints = 0
    if role in COLOR and rgb.max() > 1:
        endpoints = white_endpoint(image, pixels, bpy.data.images)
    else:
        check(rgb.max() <= 1.00001, "PIXEL_RANGE")
    if role not in COLOR and role != "normal":
        check(np.array_equal(rgb[:, :, 0], rgb[:, :, 1])
              and np.array_equal(rgb[:, :, 1], rgb[:, :, 2]), "NOT_GRAY")
    result = dict(file=image.filepath_raw, sha256=actual, space=space(role), size=n,
                  socket=PORTS.get(role), rgba_f32_sha256=sha256(pixels).hexdigest(),
                  samples=[dict(x=x, y=y, linear_rgb=rgb[y, x].tolist())
                           for x, y in [(n//4, n//4), (3*n//4, n//4), (n//4, 3*n//4)]])
    if endpoints:
        result["verified_full_scale_components"] = endpoints
    if role == "normal":
        delta = float(np.abs(np.linalg.norm(2*rgb-1, axis=2)-1).max())
        check(delta <= .005, "NORMAL_LENGTH")
        result.update(max_length_error=delta, convention="OPENGL", strength=1)
    if role == "ior":
        result["decoded"] = [3*s["linear_rgb"][0]+1 for s in result["samples"]]
    return result


def _unlinked(shader):
    return {p.identifier: (v if isinstance(v, (float, int, str)) else list(v))
            for p in shader.inputs if not p.is_linked for v in (p.default_value,)}


def inspect(targets):
    # Two passes over a consistently modified file must not endorse a drift
    # in an absent input. Take defaults from this exact factory build.
    probe = bpy.data.materials.new("Assembly.FactoryProbe")
    try:
        factory = next(n for n in probe.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
        baseline = _unlinked(factory)
        distribution = factory.distribution
    finally:
        bpy.data.materials.remove(probe)
    rows = []
    for t in targets:
        obj = target(t)
        slot = obj.material_slots[t["slot"]]
        mat = slot.material
        check(mat and mat.users == 1 and mat.node_tree and not mat.node_tree.animation_data,
              "MATERIAL_BINDING")
        tree = mat.node_tree
        nodes = tree.nodes
        kinds = dict(Output="OUTPUT_MATERIAL", Principled="BSDF_PRINCIPLED", UV="UVMAP")
        kinds.update({role: "TEX_IMAGE" for role in t["maps"]})
        if "normal" in t["maps"]:
            kinds["Tangent +Y"] = "NORMAL_MAP"
        if "height" in t["maps"]:
            kinds.update({"Height R":"SEPARATE_COLOR", "Zero level":"MATH", "Height once":"BUMP"})
        if "ior" in t["maps"]:
            kinds["IOR decode"] = "MATH"
        check({n.name: n.type for n in nodes} == kinds and not any(n.mute for n in nodes), "NODE_SET")
        output, shader, uv = nodes["Output"], nodes["Principled"], nodes["UV"]
        check(output.is_active_output and output.target == "ALL" and
              shader.inputs["Alpha"].default_value == 1 and uv.uv_map == t["uv"]
              and not uv.from_instancer, "OUTPUT_OR_UV")
        expected = {(shader.outputs[0], output.inputs["Surface"])}
        files = {}
        for role, entry in t["maps"].items():
            tex = nodes[role]
            check(tex.extension == "EXTEND" and tex.interpolation == "Linear"
                  and tex.projection == "FLAT", "SAMPLING")
            expected.add((uv.outputs["UV"], tex.inputs["Vector"]))
            files[role] = inspect_image(tex.image, role, entry, entry.get("resolution", t["resolution"]))
            signal = tex.outputs["Color"]
            if role == "ao":
                continue
            if role == "normal":
                norm = nodes["Tangent +Y"]
                check(norm.space == "TANGENT" and norm.convention == "OPENGL"
                      and norm.uv_map == t["uv"] and norm.inputs["Strength"].default_value == 1.,
                      "NORMAL_UV_OR_BASIS")
                files[role]["uv"] = norm.uv_map
                expected.add((signal, norm.inputs["Color"]))
                signal = norm.outputs["Normal"]
                if "height" in t["maps"]:
                    files[role]["stage"] = "pre_bump"
                    expected.add((signal, nodes["Height once"].inputs["Normal"]))
                    continue
            if role == "height":
                split, center, bump = nodes["Height R"], nodes["Zero level"], nodes["Height once"]
                check(split.mode == "RGB" and center.operation == "SUBTRACT" and not center.use_clamp
                      and center.inputs[1].default_value == entry["zero"]
                      and not bump.invert and bump.inputs["Distance"].default_value == entry["metres_per_unit"]
                      and bump.inputs["Strength"].default_value == 1.
                      and bump.inputs["Filter Width"].default_value == float(np.float32(.1)), "BUMP_DECODE")
                files[role].update(socket="Height", zero=entry["zero"], metres_per_unit=entry["metres_per_unit"])
                expected.update({(signal, split.inputs[0]), (split.outputs[0], center.inputs[0]),
                                 (center.outputs[0], bump.inputs["Height"]),
                                 (bump.outputs["Normal"], shader.inputs["Normal"])})
                continue
            if role == "ior":
                math = nodes["IOR decode"]
                check(math.operation == "MULTIPLY_ADD" and not math.use_clamp
                      and [s.default_value for s in math.inputs[1:3]] == [3., 1.], "IOR_DECODE")
                expected.add((signal, math.inputs[0]))
                signal = math.outputs[0]
            expected.add((signal, shader.inputs[PORTS[role]]))
        check({(l.from_socket, l.to_socket) for l in tree.links if l.is_valid and not l.is_muted}
              == expected and len(tree.links) == len(expected), "SHADER_ROUTE")
        defaults = _unlinked(shader)
        check(shader.distribution == distribution and all(baseline[k] == v for k,v in defaults.items()),
              "NONDEFAULT_PRINCIPLED")
        rows.append(dict(object=obj.name, slot=t["slot"], link=slot.link, uv=uv.uv_map,
                         unlinked_principled=defaults,
                         material=mat.name, maps=files))
    allowed = {f["file"] for row in rows for f in row["maps"].values()}
    images = [i for i in bpy.data.images if i.source != "VIEWER"]
    check(len(images) == len(allowed) and {i.filepath_raw for i in images} == allowed
          and set(bpy.utils.blend_paths(packed=True)) <= allowed, "UNEXPECTED_IMAGE_OR_PATH")
    return rows
