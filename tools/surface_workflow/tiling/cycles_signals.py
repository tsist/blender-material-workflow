"""Route only temporary copies of source materials. Shared groups remain read-only."""
from contextlib import contextmanager
from math import isclose

from ..jobs import require


PORTS = {"base_color": "Base Color", "roughness": "Roughness", "metallic": "Metallic",
         "anisotropy":"Anisotropic", "anisotropic_rotation":"Anisotropic Rotation",
         "coat_weight":"Coat Weight", "coat_roughness":"Coat Roughness",
         "transmission":"Transmission Weight", "subsurface":"Subsurface Weight"}


def _source(pin):
    links = pin.links
    require(len(links) == 1 and links[0].is_valid and not links[0].is_muted
            and not links[0].from_socket.is_unavailable, "INVALID_LINK " + pin.name)
    return links[0].from_socket


def _custom(tree, spec):
    node = tree.nodes.get(spec["node"])
    require(node and not node.mute, "SIGNAL_NODE " + spec["node"])
    sockets = [p for p in node.outputs if p.enabled and not p.is_unavailable
               and spec["socket"] in (p.name, p.identifier)]
    require(len(sockets) == 1 and sockets[0].type == "VALUE",
            "UNIQUE_FLOAT_OUTPUT_REQUIRED " + node.name + "." + spec["socket"])
    return sockets[0]


def inspect(material, signals):
    tree = material.node_tree
    require(tree and not tree.animation_data and not material.animation_data,
            "STATIC_MATERIAL_REQUIRED " + material.name)
    output = tree.get_output_node("CYCLES")
    require(output and not output.mute, "CYCLES_OUTPUT_REQUIRED " + material.name)
    require(not any(pin.is_linked for pin in output.inputs if pin.name != "Surface"),
            "SURFACE_ONLY_REQUIRED " + material.name)
    source = _source(output.inputs["Surface"])
    require(source.node.type == "BSDF_PRINCIPLED" and not source.node.mute,
            "DIRECT_PRINCIPLED_REQUIRED " + material.name)
    alpha = source.node.inputs["Alpha"]
    require(not alpha.is_linked and alpha.default_value == 1.0,
            "OPAQUE_UNLINKED_ALPHA_REQUIRED " + material.name)
    return tree, output, source, {key: _custom(tree, spec) for key, spec in signals.items()}


def _value(pin):
    value = pin.default_value
    return value if isinstance(value, (int, float, str)) else list(value)


def omitted_inputs(material_name, shader, defaults, request):
    """Compare against this Blender build's unmodified Principled input values."""
    channels = set(request["channels"])
    params = request.get("params", {})
    names = {name: key for key, name in PORTS.items()}
    names.update({"IOR": "ior", "Normal": "normal", "Coat IOR": "coat_ior",
                  "Subsurface Scale": "subsurface_scale", "Subsurface Radius": "subsurface_radius"})
    # Hidden sockets such as Weight are iterable but not name-addressable.
    for pin, default in zip(shader.inputs, defaults.inputs, strict=True):
        require(pin.identifier == default.identifier, "incompatible Principled input layout")
        key = names.get(pin.name)
        if key in channels:
            continue
        linked = pin.is_linked
        value = _value(pin)
        if not linked and (value == _value(default) or
                           (key in params and _matches(value, params[key]))):
            continue
        item = dict(code="PRINCIPLED_INPUT_NOT_EXPORTED", material=material_name,
                    socket=pin.name, source="linked" if linked else "constant")
        if not linked:
            item["value"] = value
        if key in params:
            item["replacement"] = params[key]
        yield item


def _matches(a, b):
    if isinstance(a, list):
        return isinstance(b, list) and len(a) == len(b) and all(
            isclose(i, j, rel_tol=1e-7) for i, j in zip(a, b))
    return isclose(a, b, rel_tol=1e-7)


def check_sources(material, mesh, signals):
    """Follow consumed sockets through groups before Cycles can substitute fallback values."""
    visited = set()

    def uv(name=""):
        if name:
            require(mesh.uv_layers.get(name), "MISSING_TILE_UV " + name)
        else:
            require(any(layer.active_render for layer in mesh.uv_layers),
                    "MISSING_TILE_RENDER_UV " + mesh.name)

    def follow(pin, groups):
        for link in pin.links:
            if not link.is_muted:
                require(link.is_valid, "INVALID_LINK " + pin.name)
                visit(link.from_socket, groups)

    def visit(socket, groups):
        if (socket, groups) in visited:
            return
        visited.add((socket, groups))
        node = socket.node
        if node.type == "GROUP":
            require(node.node_tree, "MISSING_TILE_GROUP " + node.name)
            output = next((n for n in node.node_tree.nodes if n.type == "GROUP_OUTPUT"
                           and n.is_active_output), None)
            require(output, "MISSING_TILE_GROUP_OUTPUT " + node.name)
            pins, groups = output.inputs, groups + (node,)
        elif node.type == "GROUP_INPUT":
            require(groups, "INVALID_TILE_GROUP_INPUT")
            pins, groups = groups[-1].inputs, groups[:-1]
        else:
            pins = None
        if pins is not None:
            match = next((pin for pin in pins if pin.identifier == socket.identifier), None)
            require(match, "UNRESOLVED_GROUP_SOCKET " + socket.identifier)
            follow(match, groups)
            return
        if node.type in {"TEX_COORD", "UVMAP"}:
            require(not node.from_instancer, "TILE_INSTANCER_COORDINATES " + node.name)
        if node.type == "TEX_COORD":
            require(node.object is None, "TILE_EXTERNAL_COORDINATE_OBJECT " + node.name)
            if socket == node.outputs["UV"]:
                uv()
        elif (node.type == "UVMAP" or (node.type == "TANGENT" and node.direction_type == "UV_MAP")
              or (node.type == "NORMAL_MAP" and node.space == "TANGENT")):
            uv(node.uv_map)
        elif node.type == "TEX_IMAGE":
            require(node.image and min(node.image.size) > 0, "MISSING_TILE_IMAGE " + node.name)
            if not any(not link.is_muted for link in node.inputs["Vector"].links):
                uv()
        elif node.type == "ATTRIBUTE":
            require(node.attribute_type == "GEOMETRY" and mesh.attributes.get(node.attribute_name),
                    "MISSING_OR_UNSUPPORTED_TILE_ATTRIBUTE " + node.attribute_name)
        elif node.type == "VERTEX_COLOR":
            colors = mesh.color_attributes
            if node.layer_name:
                require(colors.get(node.layer_name), "MISSING_TILE_VERTEX_COLOR " + node.layer_name)
            else:
                require(0 <= colors.render_color_index < len(colors), "MISSING_TILE_RENDER_COLOR")
        for pin in node.inputs:
            follow(pin, groups)

    tree = material.node_tree
    visit(_source(tree.get_output_node("CYCLES").inputs["Surface"]), ())
    for signal in signals.values():
        visit(_custom(tree, signal), ())


@contextmanager
def emission(route, key, height=None):
    tree, output, shader, signals = route
    emitter = tree.nodes.new("ShaderNodeEmission")
    pin = emitter.inputs["Color"]
    cast = None
    transient = []
    try:
        if key == "coverage":
            pin.default_value = (1, 1, 1, 1)
        elif key in signals:
            tree.links.new(signals[key], pin)
        elif key == "height":
            # Selected-to-active hits supply the high surface position in
            # world space. XY is the tile plane and +Z is height in metres.
            pos = tree.nodes.new("ShaderNodeNewGeometry")
            xyz = tree.nodes.new("ShaderNodeSeparateXYZ")
            encode = tree.nodes.new("ShaderNodeMath")
            transient.extend([pos, xyz, encode])
            encode.operation = "MULTIPLY_ADD"
            encode.inputs[1].default_value = 1.0 / height["scale_m"]
            encode.inputs[2].default_value = height["zero"]
            tree.links.new(pos.outputs["Position"], xyz.inputs[0])
            tree.links.new(xyz.outputs["Z"], encode.inputs[0])
            tree.links.new(encode.outputs[0], pin)
        else:
            src = shader.node.inputs[PORTS[key]]
            if src.is_linked:
                signal = _source(src)
                if key != "base_color" and signal.type != "VALUE":
                    # Preserve the implicit conversion at a Principled float
                    # input (in particular the luminance of a color link).
                    cast = tree.nodes.new("ShaderNodeMath")
                    cast.operation = "MULTIPLY"
                    cast.inputs[1].default_value = 1
                    tree.links.new(signal, cast.inputs[0])
                    signal = cast.outputs[0]
                tree.links.new(signal, pin)
            else:
                value = src.default_value
                pin.default_value = tuple(value) if key == "base_color" else (value, value, value, 1)
        tree.links.new(emitter.outputs[0], output.inputs["Surface"])
        yield
    finally:
        tree.nodes.remove(emitter)
        if cast:
            tree.nodes.remove(cast)
        for node in transient:
            tree.nodes.remove(node)
        tree.links.new(shader, output.inputs["Surface"])
