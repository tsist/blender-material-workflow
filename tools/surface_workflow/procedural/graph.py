"""Materialize a compiled program entirely in stock shader nodes (Blender 5.3)."""
from copy import deepcopy
from pathlib import Path

import bpy

from ..jobs import require, sha
from ..layers import _graph as g, _portable
from ..layers._audit import one, digest


def _images(spec, paths):
    images = {}
    for row in spec["images"]:
        k = row["id"]
        path = Path(paths[k])
        require(sha(path) == row["sha256"], "image changed: " + k)
        im = bpy.data.images.load(str(path), check_existing=False)
        im[g.IMAGE], im.name = k, "Surface · " + k
        im.alpha_mode, im.colorspace_settings.name = "CHANNEL_PACKED", row["role"]
        require(list(im.size) == row["size_px"] and im.has_data, "cannot decode " + k)
        im.pack()
        _portable(im)
        require(digest(im.packed_file.data) == row["sha256"], "changed packed pixels")
        images[k] = im
    return images


def _vector(tree, key, operation, value, factor):
    n = g.node(tree, key, "ShaderNodeVectorMath")
    n.operation = operation
    tree.links.new(value, n.inputs[0])
    n.inputs[1].default_value = factor
    return n.outputs["Value" if operation == "DOT_PRODUCT" else "Vector"]


def _fields(tree, recipe, plan, geometry):
    if not recipe["fields"]:
        return {}
    local = g.node(tree, "local", "ShaderNodeTexCoord").outputs["Object"]
    coord = _vector(tree, "object_mm", "MULTIPLY", local, geometry["mm_per_axis"])
    fields = {}
    for f in recipe["fields"]:
        key = f["id"]
        rate = 1.0 / f["period_mm"]
        unit = _vector(tree, "rate:" + key, "MULTIPLY", coord, (rate,) * 3)
        seeded = _vector(tree, "seed:" + key, "ADD", unit, plan["offsets"][key])
        noise = g.node(tree, "noise:" + key, "ShaderNodeTexNoise")
        noise.label = f"{key} · {f['period_mm']} mm · seed {f['seed']}"
        noise.noise_dimensions, noise.normalize, noise.noise_type = "3D", True, "FBM"
        tree.links.new(seeded, noise.inputs["Vector"])
        for pin, v in (("Scale", 1.), ("Detail", f["detail"]), ("Roughness", f["roughness"]),
                       ("Distortion", 0.), ("Lacunarity", 2.)):
            noise.inputs[pin].default_value = v
        delta = g.op(tree, "centered:" + key, "SUBTRACT", noise.outputs["Fac"], 0.5)
        high = g.op(tree, "contrast:" + key, "MULTIPLY", delta, f["contrast"])
        fields[key] = g.op(tree, "field:" + key, "ADD", high, 0.5, True)
    return fields


def _masks(tree, recipe, fields):
    if not recipe["masks"]:
        return
    normal = g.node(tree, "world", "ShaderNodeNewGeometry").outputs["True Normal"]
    anchors = {}

    def anchor(name):
        if name not in anchors:
            k = str(len(anchors))
            node = g.node(tree, "anchor:" + k, "ShaderNodeAttribute")
            node.attribute_type, node.attribute_name, node.label = "GEOMETRY", name, name
            anchors[name] = g.op(tree, "flag:" + k, "GREATER_THAN", node.outputs["Fac"], 0.5)
        return anchors[name]

    for i, mask in enumerate(recipe["masks"]):
        layer = mask["layer"]
        prefix = f"dust{i}:"

        def op(key, mode, a, b, clamp=False):
            return g.op(tree, prefix + key, mode, a, b, clamp)

        dot = _vector(tree, prefix + "up", "DOT_PRODUCT", normal, mask["up"])
        stem = op("start", "SUBTRACT", dot, mask["start"])
        t = op("slope", "DIVIDE", stem, mask["end"] - mask["start"], True)
        t2 = op("square", "MULTIPLY", t, t)
        tail = op("tail", "SUBTRACT", 3., op("twice", "MULTIPLY", t, 2.))
        weight = op("baseline", "MULTIPLY", t2, tail, True)
        if mask.get("field"):
            q = mask["variation"]
            grain = op("grain", "MULTIPLY", fields[mask["field"]], q)
            weight = op("weather", "MULTIPLY", weight, op("range", "ADD", grain, 1.-q))
        for j, c in enumerate(mask["corrections"]):
            value = c["amount"]
            strength = op("amount" + str(j), "MULTIPLY", anchor(c["anchor"]), abs(value))
            weight = g.mix(tree, prefix + "stroke" + str(j), "coverage", strength,
                           weight, float(value > 0))
        if mask.get("region"):
            weight = op("region", "MULTIPLY", weight, anchor(mask["region"]))
        if mask.get("guard"):
            allow = op("allow", "SUBTRACT", 1., anchor(mask["guard"]))
            weight = op("guard", "MULTIPLY", weight, allow)
        # Preserve all existing gates, including image coverage, enabled, and gain=0.
        pin = one(tree, "weight:" + layer).inputs[0]
        result = op("final", "MULTIPLY", weight, pin.links[0].from_socket, True)
        tree.links.new(result, pin)


def _layout(tree):
    """Replacement pins are not in construction order. Lay out by dependency."""
    depth, heights = {}, {}
    deps = {node: [] for node in tree.nodes}
    for link in tree.links:
        deps[link.to_node].append(link.from_node)
    while deps:
        ready = [n for n, inputs in deps.items() if all(s in depth for s in inputs)]
        require(ready, "cycle in generated graph")
        for n in ready:
            d = max((depth[s]+1 for s in deps.pop(n)), default=0)
            depth[n] = d
            n.location = (d*275-1400, heights.get(d, 550))
            heights[d] = n.location.y - max(390, 170 + 28*(len(n.inputs)+len(n.outputs)))


def make(name, recipe, paths, plan, geometry):
    mat = bpy.data.materials.new(name)
    require(mat.name == name, "name collision")
    graph = deepcopy(plan["graph"])
    spec = graph["spec"]
    require(graph["schema"] == "surface.procedural.graph.v1" and spec["uv"] == recipe["uv"],
            "wrong procedural plan")
    # Reuse v1's typed pins, mix order and normal/IOR handling. A no-UV plan
    # has no UV consumers. Remove the unused socket provider before recording.
    if spec["uv"] is None:
        spec["uv"] = ""
    g.make_graph(mat, graph, _images(spec, paths))
    tree = one(mat.node_tree, "stack").node_tree
    if not spec["uv"]:
        uv = one(tree, "uv")
        require(not uv.outputs[0].is_linked, "undeclared UV dependency")
        tree.nodes.remove(uv)
    fields = _fields(tree, recipe, plan, geometry)
    for key, source in plan["ports"].items():
        src = one(tree, "src:" + key)
        channel = key.rsplit(".", 1)[-1]
        pin = one(tree, "port:" + key).inputs[int(channel in ("base_color","sheen_tint"))]
        require(len(pin.links) == 1 and pin.links[0].from_node == src, "ambiguous signal pin")
        value = g.mix(tree, "range:" + key, channel, fields[source["field"]],
                      source["low"], source["high"])
        tree.nodes.remove(src)
        tree.links.new(value, pin)
    _masks(tree, recipe, fields)
    _layout(tree)
    return mat
