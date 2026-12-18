"""Verify one self-contained Case_A author candidate, with no project extension loaded."""
import argparse
from collections import Counter
import hashlib
import json
import math
from pathlib import Path
import shutil
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from isolated import check_host, discover, launch, new_root, sha, write_json


def require(flag, message):
    if not flag:
        raise RuntimeError(message)


def read_json(path):
    return json.loads(path.read_bytes())


def open_local(bpy, path):
    result = bpy.ops.wm.open_mainfile(filepath=str(path), load_ui=False, use_scripts=False)
    require("FINISHED" in result and Path(bpy.data.filepath).resolve() == path,
            "Could not reopen the exact file")
    check_host(bpy)


def dependencies(bpy, expected_append_source=None, during_append=False):
    # Blender records one weak provenance path per appended ID. This is distinct
    # from a linked library; demonstrate that distinction by moving our private
    # input copy away before the next process opens the edited file.
    paths = Counter(Path(p).resolve() for p in bpy.utils.blend_paths(absolute=True, packed=False))
    weak_ids = []
    ids = list(bpy.data.user_map())
    for block in ids:
        require(block.library is None, "Linked ID: " + block.name)
        weak = block.library_weak_reference
        if weak:
            origin = Path(bpy.path.abspath(weak.filepath)).resolve()
            require(origin == expected_append_source, "Unexpected append origin")
            weak_ids.append(block.name)
            paths[origin] -= 1
    for library in bpy.data.libraries:
        record = Path(bpy.path.abspath(library.filepath)).resolve()
        require(during_append and record == expected_append_source, "Unexpected library")
        paths[record] -= 1
    require(not any(paths.values()), f"Unexpected external references: {paths}")
    return {"required": [], "weak_append_ids": sorted(weak_ids)}


def inspect_material(bpy, mat):
    require(mat is not None and mat.node_tree is not None, "Missing author material")
    stacks = [x for x in mat.node_tree.nodes if x.get("surface_key") == "stack"]
    require(len(stacks) == 1, "Expected one public stack")
    stack = stacks[0]
    strength = stack.inputs["Strength"]
    require(not strength.is_linked, "Public Strength is overridden by a link")
    require(all(stack.outputs.get(x) is not None for x in ("Roughness", "Grip Weight")),
            "Public diagnostic outputs unavailable")
    text, mask = mat.get("surface_edit"), mat.get("surface_mask")
    require(isinstance(text, bpy.types.Text), "Missing Text pointer")
    require(isinstance(mask, bpy.types.Image) and mask.packed_file is not None,
            "Missing packed mask pointer")
    raw = text.as_string().encode("utf8")
    require(isinstance(json.loads(raw), dict), "Invalid author JSON")
    record = {"material": mat.name, "fake_user": mat.use_fake_user, "strength": strength.default_value,
              "text_sha256": hashlib.sha256(raw).hexdigest(),
              "packed_mask_sha256": hashlib.sha256(mask.packed_file.data).hexdigest(),
              "mask_size": list(mask.size)}
    return record, stack


def inspect_case(bpy):
    obj = bpy.context.scene.objects["Case_A"]
    require(obj.data.uv_layers.get("FinishUV") is not None and obj.material_slots,
            "Fixture lost its UV or target slot")
    require(any(p.material_index == 0 for p in obj.data.polygons), "No face uses slot zero")
    return inspect_material(bpy, obj.material_slots[0].material)


def render(bpy, out, filename, engine, *, data=False):
    scene = bpy.context.scene
    scene.render.engine = engine
    scene.render.use_file_extension = True
    scene.render.use_compositing = False
    scene.render.use_sequencer = False
    scene.render.resolution_percentage = 100
    if engine == "CYCLES":
        scene.cycles.device = "CPU"
        scene.cycles.samples = 2 if data else 12
        scene.cycles.use_denoising = False
    elif hasattr(scene, "eevee") and hasattr(scene.eevee, "taa_render_samples"):
        scene.eevee.taa_render_samples = 12
    path = out/filename
    require(not path.exists(), f"Refusing to replace {path}")
    settings = scene.render.image_settings
    settings.file_format = "OPEN_EXR" if data else "PNG"
    settings.color_depth = "32" if data else "8"
    settings.color_mode = "RGB"
    if data:
        settings.exr_codec = "ZIP"
    scene.render.filepath = str(path)
    result = bpy.ops.render.render(write_still=True)
    require("FINISHED" in result and path.is_file() and path.stat().st_size, "Render failed")
    image = bpy.data.images.load(str(path), check_existing=False)
    w,h = image.size
    require((w,h) == (scene.render.resolution_x, scene.render.resolution_y), "Render size changed")
    meta = {"file": filename, "engine": scene.render.engine, "sha256": sha(path),
            "size": [w,h], "device": scene.cycles.device if engine == "CYCLES" else "EEVEE"}
    return image, meta


def screen_points(scene, image):
    # Fixture's front polygon uses a planar mapping. Check the geometry before relying on it.
    obj = scene.objects["Case_A"]
    mesh = obj.data
    uv = mesh.uv_layers["FinishUV"]
    face = mesh.polygons[0]
    require(face.material_index == 0, "Fixture front no longer uses the expected material")
    for i in face.loop_indices:
        pos = mesh.vertices[mesh.loops[i].vertex_index].co
        u,v = uv.data[i].uv
        require(abs(u - (0.5+pos.x*0.50/0.91)) < 1e-5 and
                abs(v - (0.57+pos.z*0.46/0.91)) < 1e-5, "Unexpected Case_A UV projection")
    from bpy_extras.object_utils import world_to_camera_view
    from mathutils import Vector
    w,h = image.size
    for label,col,row in (("steel",4,27), ("mixture",8,27), ("zero",16,27),
                         ("half",32,27), ("full",51,27), ("top",51,45)):
        u,v = (col+0.5)/64, (row+0.5)/64
        p = Vector(((u-0.5)*0.91/0.5, -0.155, (v-0.57)*0.91/0.46))
        point = world_to_camera_view(scene, scene.camera, obj.matrix_world @ p)
        x,y = int(point.x*w), int(point.y*h)
        require(0 <= x < w and 0 <= y < h and point.z > 0, "Camera misses Case_A")
        idx = (y*w+x)*image.channels
        rgb = list(image.pixels[idx:idx+3])
        require(len(rgb) == 3 and all(map(math.isfinite, rgb)), "Invalid readback")
        yield {"region":label, "target_uv":[u,v], "xy_from_bottom":[x,y], "linear_rgb":rgb}


def render_pass(bpy, out, task, stack):
    if task == "channels":
        # Transient isolated process. Never save this modified node tree.
        tree = stack.id_data
        surface = tree.get_output_node("CYCLES").inputs["Surface"]
        comb = tree.nodes.new("ShaderNodeCombineColor")
        comb.mode = "RGB"
        em = tree.nodes.new("ShaderNodeEmission")
        tree.links.new(stack.outputs["Roughness"], comb.inputs[0])
        tree.links.new(stack.outputs["Grip Weight"], comb.inputs[1])
        comb.inputs[2].default_value = 0.375
        tree.links.new(comb.outputs[0], em.inputs["Color"])
        tree.links.new(em.outputs[0], surface)
        image, info = render(bpy, out, "channels.exr", "CYCLES", data=True)
        info["channels"] = ["Roughness", "Grip Weight", "marker"]
    else:
        engine = {"eevee": "BLENDER_EEVEE", "cycles": "CYCLES"}[task]
        image, info = render(bpy, out, task+".png", engine)
    info["samples"] = list(screen_points(bpy.context.scene, image))
    if task == "channels":
        for sample in info["samples"]:
            r,g,b = sample["linear_rgb"]
            require(abs(b-0.375) < 0.002 and -0.002 <= r <= 1.002 and -0.002 <= g <= 1.002,
                    f"Invalid emission probe: {sample}")
    else:
        require(max(max(p["linear_rgb"]) for p in info["samples"]) > 0.001, "Case_A is black")
    return info


def worker(task, out, source, fixture):
    import bpy
    evidence = {"host":check_host(bpy), "task":task, "opened_sha256":sha(source)}
    if task == "append":
        prior = read_json(out/"cycles.json")["author"]
        open_local(bpy, fixture)
        evidence["fixture_sha256"] = sha(fixture)
        obj = bpy.context.scene.objects["Case_A"]
        require(not bpy.data.materials and not bpy.data.texts and
                not any(s.material is not None for s in obj.material_slots),
                "A new clean fixture is required")
        with bpy.data.libraries.load(str(source), link=False, relative=True) as (src, dst):
            require(prior["material"] in src.materials, "No material to append")
            dst.materials = [prior["material"]]
        mat = dst.materials[0]
        before, stack = inspect_material(bpy, mat)
        for key in ("text_sha256", "packed_mask_sha256", "strength", "mask_size"):
            require(before[key] == prior[key], f"Lost {key} during append")
        if obj.material_slots:
            obj.material_slots[0].material = mat
        else:
            obj.data.materials.append(mat)
        mat.use_fake_user = True
        require(before["strength"] != 0.25, "Use a candidate whose strength is not already 0.25")
        stack.inputs["Strength"].default_value = 0.25
        evidence["before_edit"] = before
        evidence["external"] = dependencies(bpy, source, during_append=True)
        output = out/"edited.blend"
        require(not output.exists(), "Output occupied")
        require("FINISHED" in bpy.ops.wm.save_as_mainfile(filepath=str(output), compress=True),
                "Native save failed")
        evidence["edited_sha256"] = sha(output)
    else:
        open_local(bpy, source)
        origin = out/"detached"/"author.blend" if task == "cold" else None
        if origin:
            require(not origin.exists(), "Cold read requires disconnected append source")
        evidence["external"] = dependencies(bpy, origin)
        evidence["author"], stack = inspect_case(bpy)
        if task == "cold":
            author = evidence["author"]
            previous = read_json(out/"append.json")
            require(previous["edited_sha256"] == evidence["opened_sha256"], "Wrong edited copy")
            require(author["strength"] == 0.25 and author["fake_user"], "Lost native edit")
            for key in ("text_sha256", "packed_mask_sha256", "mask_size"):
                require(author[key] == previous["before_edit"][key], f"Changed {key} on save")
            evidence["carried_materials"] = sorted(m.name for m in bpy.data.materials)
        else:
            evidence["render"] = render_pass(bpy, out, task, stack)
    write_json(out/(task+".json"), evidence)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidate", type=Path, required=True)
    parser.add_argument("--fixture", type=Path, help="Original empty fixture.blend")
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    original = args.candidate.resolve(strict=True)
    fixture = args.fixture.resolve(strict=True) if args.fixture is not None else None
    require(original.suffix.lower() == ".blend" and original != fixture, "Invalid candidate")
    blender = discover()
    out = new_root(args.out)
    if fixture is None:
        seed = out/"empty"
        seed.mkdir()
        launch(blender, seed, Path(__file__).with_name("fixture.py"), "fixture")
        fixture = seed/"fixture.blend"
    hashes = (sha(original), sha(fixture))
    source = out/"detached"/"author.blend"
    source.parent.mkdir()
    with original.open("rb") as inp, source.open("xb") as dest:
        shutil.copyfileobj(inp, dest)
    require(sha(source) == hashes[0], "Candidate changed in transit")
    evidence = {}
    for task in ("cycles", "eevee", "channels", "append", "cold"):
        print(task, flush=True)
        path = out/"edited.blend" if task == "cold" else source
        launch(blender, out, __file__, task, path, fixture)
        result = read_json(out/(task+".json"))
        require(result["opened_sha256"] == sha(path), "Changed receiver input")
        if task == "append":
            require(result["fixture_sha256"] == hashes[1], "Wrong fixture")
            parked = source.with_name("retained-offline.blend")
            require(not parked.exists() and source.resolve().parent == out/"detached"
                    and parked.resolve().parent == source.parent and sha(source) == hashes[0],
                    "Unexpected private staging directory")
            source.rename(parked)
            source = parked
        if task in ("eevee", "channels"):
            require(result["author"] == evidence["cycles"]["author"], "Author mismatch")
        evidence[task] = result
    require((sha(original), sha(fixture), sha(source)) == (*hashes, hashes[0]),
            "Source bytes changed during test")
    write_json(out/"receipt.json", {"candidate":hashes[0], "fixture":hashes[1], "checks":evidence,
               "scope":"Detached candidate copy, stock host, sampled channels and native edit. "
                       "Private append source moved before cold reopen. No plugin re-acceptance."})
    print(out/"receipt.json")


if __name__ == "__main__":
    if "bpy" in sys.modules and "--" in sys.argv:
        task, *paths = sys.argv[sys.argv.index("--")+1:]
        worker(task, *[Path(p) for p in paths])
    else:
        main()
