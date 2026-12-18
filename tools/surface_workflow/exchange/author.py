"""Export side only. Inspect a B2 graph, render intact, then tap its actual outputs."""
from pathlib import Path
import os
import sys
sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

import bpy
import numpy as np
from common import check, read, save, sha, native, PORTS, PROFILE
from stage import host, geometry, stage, render, select


def bake(scene, obj, uv, material, key, size, path):
    tree = material.node_tree
    output = tree.nodes["output"]
    shader = tree.nodes["shader"]
    group = tree.nodes["stack"]
    target = tree.nodes.new("ShaderNodeTexImage")
    image = bpy.data.images.new("Bake." + key, width=size, height=size,
                                alpha=False, float_buffer=True, is_data=True)
    image.colorspace_settings.name = "Non-Color"
    target.image = image
    emission = None
    try:
        if key != "normal":
            emission = tree.nodes.new("ShaderNodeEmission")
            port = PORTS.get(key, key)
            signal = (group.outputs[port] if key == "ao" or key.startswith("W:")
                      else shader.inputs[port].links[0].from_socket)
            tree.links.new(signal, emission.inputs["Color"])
            tree.links.new(emission.outputs[0], output.inputs["Surface"])
        for node in tree.nodes:
            node.select = node == target
        tree.nodes.active = target
        scene.cycles.samples = 1
        result = bpy.ops.object.bake(type="NORMAL" if key == "normal" else "EMIT",
            normal_space="TANGENT", normal_r="POS_X", normal_g="POS_Y", normal_b="POS_Z",
            target="IMAGE_TEXTURES", save_mode="INTERNAL", use_clear=True,
            margin=PROFILE["margin_px"], margin_type=PROFILE["margin_type"],
            use_selected_to_active=False, uv_layer=uv)
        check("FINISHED" in result, "BAKE_FAILED " + key)
        arr = np.empty(size*size*4, dtype="<f4")
        image.pixels.foreach_get(arr)
        with path.open("xb") as f:
            f.write(arr.tobytes())
        return dict(pass_type="NORMAL" if key == "normal" else "EMIT",
                    socket=PORTS.get(key, key), path=path.name, sha256=sha(path))
    finally:
        if emission:
            tree.nodes.remove(emission)
            tree.links.new(shader.outputs[0], output.inputs["Surface"])
        tree.nodes.remove(target)
        bpy.data.images.remove(image)


def main(job):
    host()
    folder = Path.cwd()
    out = folder / "raw"
    out.mkdir()
    check(sha(job["file"]) == job["expected_sha256"], "SOURCE_CHANGED")
    bpy.ops.wm.open_mainfile(filepath=job["file"], load_ui=False, use_scripts=False)
    scene = bpy.context.scene
    src = scene.objects[job["object"]]
    uv = job["uv"]
    check(scene.unit_settings.scale_length == 1 and not src.parent and not src.constraints
          and not src.animation_data and len(src.material_slots) == 1
          and src.material_slots[0].link == "DATA" and all(p.material_index == 0 for p in src.data.polygons),
          "SINGLE_STATIC_DATA_SLOT_METRES_REQUIRED")
    mat = src.material_slots[0].material
    check("surface_studio_edit" in mat and not mat.animation_data, "V2_REQUIRED")
    graph = mat.node_tree
    shader, stack = graph.nodes["shader"], graph.nodes["stack"]
    check(stack.node_tree.nodes["uv"].uv_map == uv, "AUTHOR_UV_MISMATCH")
    check(graph.nodes["output"].inputs["Surface"].links[0].from_node == shader, "SHADER_ROUTE")
    for node in stack.node_tree.nodes:
        if node.type == "TEX_IMAGE":
            check(node.image.packed_file and node.image.source == "FILE", "PACKED_SINGLE_TILE_REQUIRED")
        if node.type == "NORMAL_MAP":
            check(node.uv_map == uv and node.convention == "OPENGL" and node.space == "TANGENT",
                  "NORMAL_OR_UV_MISMATCH")
    channels = [k for k, port in PORTS.items() if stack.outputs.get(port)]
    check(set(channels) >= set(PORTS) - {"normal", "ao"}, "REQUIRED_CHANNEL_MISSING")
    for key in channels:
        if key != "ao":
            port = PORTS[key]
            links = shader.inputs[port].links
            check(len(links) == 1 and links[0].from_socket == stack.outputs[port], "PORT " + port)
    geo = geometry(src, uv)
    save(folder / "geometry.json", geo)
    chart = native(job["core"], "chart", folder / "geometry.json")
    if job["weights"] and "WrongUV" in src.data.uv_layers and uv != "WrongUV":
        save(out / "WrongUV.json", geometry(src, "WrongUV"))
    users = dict(mesh=src.data.users, material=mat.users, group=stack.node_tree.users,
                 images={n.image.name:n.image.users for n in stack.node_tree.nodes if n.type == "TEX_IMAGE"})
    original_uv = next(layer.name for layer in src.data.uv_layers if layer.active_render)
    # Build an isolated scene. Attributes for B2 face gates stay on the mesh copy.
    scene = bpy.data.scenes.new("Author")
    bpy.context.window.scene = scene
    obj = bpy.data.objects.new("Trial", src.data.copy())
    scene.collection.objects.link(obj)
    obj.location = src.location
    material = mat.copy()
    obj.data.materials[0] = material
    select(obj, uv)
    stage(scene, obj)
    tree = material.node_tree
    defaults = tree.nodes.new("ShaderNodeBsdfPrincipled")
    def value(s):
        v = s.default_value
        return v if isinstance(v, (float, int, str)) else tuple(v)
    for real, default in zip(tree.nodes["shader"].inputs, defaults.inputs, strict=True):
        if real.name not in [PORTS[k] for k in channels]:
            check(not real.is_linked and value(real) == value(default), "NON_DEFAULT " + real.name)
    tree.nodes.remove(defaults)
    records = render(scene, folder / "renders", repeat=True) if job["render"] else None
    diagnostics = [s.name for s in stack.outputs if s.name.startswith("W:")] if job["weights"] else []
    passes = {}
    for index, key in enumerate(channels + diagnostics):
        name = key if key in channels else "weight-" + str(index-len(channels))
        passes[key] = bake(scene, obj, uv, material, key, job["resolution"], out/(name+".f32"))
    check(sha(job["file"]) == job["expected_sha256"], "SOURCE_CHANGED")
    save(folder / "result.json", dict(pid=os.getpid(), chart=chart, channels=channels,
         passes=passes, users=users, original_render_uv=original_uv, stage=records))


if __name__ == "__main__":
    main(read(sys.argv[-1]))
