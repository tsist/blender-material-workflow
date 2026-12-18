"""Disposable negative controls. Rendering continues ONLY in this test after recording a rejection."""
from pathlib import Path
import sys
sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import bpy
from common import check, read, save, sha, native, verified
from stage import geometry, host, render
from receive import inspect_scene


def rejected(fn, token):
    try:
        fn()
    except ValueError as e:
        check(token in str(e), f"wrong diagnostic {e}")
        return str(e)
    raise AssertionError("expected rejection " + token)


def handedness(g):
    # Blender.calc_tangents rejects ngons. Use Blender's own frozen loop triangles
    # on a diagnostic-only mesh. The authoring and delivery meshes stay unchanged.
    mesh = bpy.data.meshes.new("Handedness")
    order = [v for face in g["faces"] for v in face]
    mesh.from_pydata(g["vertices"], [], [[order[i] for i in t] for t in g["triangles"]])
    mesh.update()
    uv = mesh.uv_layers.new(name="Test")
    indices = [i for tri in g["triangles"] for i in tri]
    for slot, idx in zip(uv.data, indices, strict=True):
        slot.uv = g["uv"][idx]
    mesh.calc_tangents(uvmap="Test")
    signs = [x.bitangent_sign for x in mesh.loops]
    bpy.data.meshes.remove(mesh)  # Only the scratch mesh just created here.
    return dict(plus=signs.count(1), minus=signs.count(-1), zero=signs.count(0))


def main(job):
    host()
    root = Path(job["blend"]).parent
    d, g = verified(root/"manifest.json", job["digest"])
    check(sha(job["blend"]) == job["blend_sha256"], "BLEND_CHANGED")
    bpy.ops.wm.open_mainfile(filepath=job["blend"], load_ui=False, use_scripts=False)
    scene = bpy.context.scene
    obj = scene.objects[g["object"]]
    nodes = obj.active_material.node_tree.nodes
    def inspect():
        return inspect_scene(root, d, g)
    inspect()
    report = {}
    if "normal" in d["maps"]:
        # Reversible operator mistakes and a genuinely flipped RGB16 PNG.
        normal = nodes["Tangent +Y"]
        normal.uv_map = "WrongUV"
        report["basis"] = rejected(inspect, "NORMAL_ROUTE")
        normal.uv_map = d["uv"]
        normal.convention = "DIRECTX"
        report["convention"] = rejected(inspect, "NORMAL_ROUTE")
        normal.convention = "OPENGL"
        inspect()
        start = handedness(g)
        report["original"] = start
        check(start["plus"] == 3*len(g["triangles"]), "BASE_HAND")
        for key in ("U", "V", "1002"):
            uv = obj.data.uv_layers[d["uv"]]
            for corner, (u, v) in zip(uv.data, g["uv"], strict=True):
                corner.uv = (1-u if key == "U" else u + (key=="1002"), 1-v if key == "V" else v)
            changed = geometry(obj, d["uv"])
            name = key + ".json"
            save(name, changed)
            tag = "UDIM_OR_OUTSIDE" if key == "1002" else "MIRRORED_UV"
            error = rejected(lambda: native(job["core"], "chart", name), tag)
            signs = handedness(changed)
            if key != "1002":
                check(signs["minus"] == start["plus"], "MIRROR_TEST")
            report[key] = dict(rejected=error, bitangent=signs)
        for corner, point in zip(obj.data.uv_layers[d["uv"]].data, g["uv"], strict=True):
            corner.uv = point
        obj.scale.x = -1
        bpy.context.view_layer.update()
        report["reflection"] = rejected(lambda: geometry(obj, d["uv"]), "MIRRORED_TRANSFORM")
        obj.scale.x = 1
        bpy.context.view_layer.update()
        inspect()
        flipped = bpy.data.images.load(job["flipped"], check_existing=False)
        flipped.colorspace_settings.name = "Non-Color"
        nodes["normal"].image = flipped
        report["forced_flip"] = render(scene, "forced-flip")
    else:
        wrong = read(job["wrong"])
        check(wrong["faces"] == g["faces"] and wrong["uv"] != g["uv"], "EXPECTED_REAL_SECOND_UV")
        error = rejected(lambda: native(job["core"], "chart", job["wrong"]), "OVERLAP")
        layer = obj.data.uv_layers.new(name="WrongUV")
        for corner, value in zip(layer.data, wrong["uv"], strict=True):
            corner.uv = value
        nodes["UV"].uv_map = layer.name
        report["wrong_uv"] = dict(chart=error, route=rejected(inspect, "TEXTURE_UV"))
        report["forced_uv"] = render(scene, "forced-uv")
    check(sha(job["blend"]) == job["blend_sha256"], "BLEND_CHANGED")
    save("result.json", report)


if __name__ == "__main__":
    main(read(sys.argv[-1]))
