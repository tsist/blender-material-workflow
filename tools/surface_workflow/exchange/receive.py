"""Consumer. Nothing from the authoring package is imported or appended."""
from pathlib import Path
import os
import sys
sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

import bpy
import numpy as np
from common import PORTS, check, read, save, sha, verified
from stage import host, stage, select, render, check_geometry


def build(root, d, g):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    mesh = bpy.data.meshes.new("Receiver")
    mesh.from_pydata(g["vertices"], [], g["faces"])
    mesh.update()
    uv = mesh.uv_layers.new(name=d["uv"])
    check(len(mesh.loops) == len(g["uv"]), "UV_COUNT")
    for corner, coord in zip(uv.data, g["uv"], strict=True):
        corner.uv = coord
    obj = bpy.data.objects.new(d["object"], mesh)
    scene.collection.objects.link(obj)
    obj.location = g["location"]
    select(obj, d["uv"])
    check_geometry(obj, g)
    mat = bpy.data.materials.new("Standard PBR")
    mesh.materials.append(mat)
    tree = mat.node_tree
    tree.nodes.clear()

    def node(kind, name, x, y):
        n = tree.nodes.new("ShaderNode" + kind)
        n.name = name
        n.location = (x, y)
        return n

    link = tree.links.new
    output = node("OutputMaterial", "Output", 355, 290)
    shader = node("BsdfPrincipled", "Principled", 0, 290)
    shader.width = 280
    link(shader.outputs[0], output.inputs["Surface"])
    source = node("UVMap", "UV", -970, 370)
    source.uv_map = d["uv"]
    for i, key in enumerate(("base_color", "metallic", "roughness", "normal")):
        if key not in d["maps"]:
            continue
        desc = d["maps"][key]
        img = bpy.data.images.load(str(root / desc["path"]), check_existing=False)
        img.colorspace_settings.name = desc["space"]
        tex = node("TexImage", key, -710, 560 - 325*i)
        tex.image = img
        tex.label = PORTS[key]
        tex.extension = "EXTEND"
        tex.interpolation = "Linear"
        link(source.outputs[0], tex.inputs["Vector"])
        result = tex.outputs["Color"]
        if key == "normal":
            norm = node("NormalMap", "Tangent +Y", -335, -385)
            norm.space, norm.convention, norm.uv_map = "TANGENT", "OPENGL", d["uv"]
            link(result, norm.inputs["Color"])
            result = norm.outputs[0]
        link(result, shader.inputs[PORTS[key]])
    stage(scene, obj)
    target = root / "receiver.blend"
    check(not target.exists(), "TARGET_EXISTS")
    check("FINISHED" in bpy.ops.wm.save_as_mainfile(filepath=str(target), relative_remap=True,
          compress=True, check_existing=False), "SAVE_FAILED")
    return target


def inspect_scene(root, d, g):
    scene = bpy.context.scene
    obj = scene.objects[d["object"]]
    check_geometry(obj, g)
    check(len(bpy.data.texts) == len(bpy.data.node_groups) == len(bpy.data.libraries) == 0,
          "FOREIGN_DATABLOCK")
    check(len(bpy.data.materials) == len(obj.material_slots) == len(bpy.data.meshes) == 1 and
          len(scene.objects) == 4 and not any(p.material_index for p in obj.data.polygons),
          "UNEXPECTED_SCENE")
    check(not any(k.startswith("surface_") for k in obj.active_material.keys()), "AUTHOR_DATA")
    nodes = obj.active_material.node_tree.nodes
    shader = nodes["Principled"]
    maps = set(d["maps"]) - {"ao"}
    names = {"UV", "Principled", "Output"} | maps
    if "normal" in maps:
        names.add("Tangent +Y")
    check(set(nodes.keys()) == names and not any(n.mute for n in nodes), "NODE_SET")
    def source(n, name):
        links = n.inputs[name].links
        check(len(links) == 1, "UNCONNECTED " + name)
        return links[0].from_socket
    check(source(nodes["Output"], "Surface") == shader.outputs[0], "OUTPUT_ROUTE")
    check(nodes["UV"].uv_map == d["uv"], "TEXTURE_UV")
    check({x.name for x in shader.inputs if x.is_linked} == {PORTS[k] for k in maps},
          "UNEXPECTED_INPUT")
    files = [x for x in bpy.data.images if x.source != "VIEWER"]
    check(len(files) == len(maps), "IMAGE_SET")
    receipt = {}
    for key in sorted(maps):
        tex = nodes[key]
        im = tex.image
        desc = d["maps"][key]
        check(im.source == "FILE" and not im.packed_file and im.filepath == "//" + desc["path"]
              and Path(bpy.path.abspath(im.filepath)).resolve() == root / desc["path"]
              and im.colorspace_settings.name == desc["space"]
              and list(im.size) == [d["resolution"]]*2, "READBACK " + key)
        check(source(tex, "Vector") == nodes["UV"].outputs[0] and tex.extension == "EXTEND"
              and tex.interpolation == "Linear" and tex.projection == "FLAT", "TEXTURE_ROUTE " + key)
        expected = tex.outputs["Color"]
        if key == "normal":
            normal = nodes["Tangent +Y"]
            check(normal.uv_map == d["uv"] and normal.space == "TANGENT"
                  and normal.convention == "OPENGL" and normal.inputs["Strength"].default_value == 1.0
                  and source(normal, "Color") == expected, "NORMAL_ROUTE")
            expected = normal.outputs[0]
            for mark in desc["direction_marks"]:
                start = 4*(mark["y"]*d["resolution"] + mark["x"])
                actual = [round(v*65535) for v in im.pixels[start:start+3]]
                codes = mark["rgb16"]
                if actual != codes:
                    flipped = [codes[0], 65535-codes[1], codes[2]]
                    tag = "NORMAL_GREEN_FLIPPED" if actual == flipped else "NORMAL_MARK_MISMATCH"
                    raise ValueError(f"{tag} xy={mark['x']},{mark['y']} expected={codes} read={actual}")
        check(source(shader, PORTS[key]) == expected, "SOCKET " + key)
        receipt[key] = dict(file=im.filepath, space=im.colorspace_settings.name,
                            uv=nodes["UV"].uv_map, input=PORTS[key], depth=im.depth)
    return dict(files=receipt, nodes=sorted(names), texts=len(bpy.data.texts),
                groups=len(bpy.data.node_groups), libraries=len(bpy.data.libraries),
                geometry="matched including loop triangles and corner normals")


def main(job):
    host()
    root = Path(job["manifest"]).parent
    d, g = verified(job["manifest"], job["digest"])
    if job["op"] == "build":
        target = build(root, d, g)
        result = dict(blend_sha256=sha(target))
    else:
        target = root / "receiver.blend"
        check(sha(target) == job["blend_sha256"], "BLEND_CHANGED")
        bpy.ops.wm.open_mainfile(filepath=str(target), load_ui=False, use_scripts=False)
        result = inspect_scene(root, d, g)
        if job["capture"]:
            # Unconnected AO remains an independent delivery map. Decode for QA only.
            for key, desc in d["maps"].items():
                im = (bpy.data.images.load(str(root / desc["path"]), check_existing=False) if key == "ao"
                      else bpy.data.materials[0].node_tree.nodes[key].image)
                if key == "ao":
                    im.colorspace_settings.name = desc["space"]
                arr = np.empty(d["resolution"]**2 * 4, dtype="<f4")
                im.pixels.foreach_get(arr)
                with Path(key + ".f32").open("xb") as f:
                    f.write(arr.tobytes())
                if key == "ao":
                    bpy.data.images.remove(im)
        if job["render"]:
            result["stage"] = render(bpy.context.scene, "renders", repeat=True)
        check(sha(target) == job["blend_sha256"], "BLEND_CHANGED")
    verified(job["manifest"], job["digest"])
    result.update(pid=os.getpid(), surface_modules=[x for x in sys.modules if "surface_workflow" in x])
    check(not result["surface_modules"], "PLUGIN_PRESENT")
    save("result.json", result)


if __name__ == "__main__":
    main(read(sys.argv[-1]))
