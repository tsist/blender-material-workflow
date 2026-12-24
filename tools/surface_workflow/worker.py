"""Only entered by blenderctl in a fresh offline process with factory settings."""
import json
import os
from pathlib import Path
import sys

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import surface_workflow
from surface_workflow import host
from surface_workflow.host.isolation import check_target
from surface_workflow.jobs import digest, lock, read, require, sha, write


def slot(name, index):
    obj = bpy.context.scene.objects.get(name)
    require(obj is not None and obj.type == "MESH", "missing mesh: " + name)
    require(0 <= index < len(obj.material_slots), "missing material slot")
    return obj, obj.material_slots[index]


def geometry(obj, index):
    mesh = obj.data
    return dict(mesh=mesh.name, users=mesh.users, vertices=len(mesh.vertices),
                polygons=len(mesh.polygons), assigned=sum(p.material_index == index for p in mesh.polygons),
                uv=sorted(layer.name for layer in mesh.uv_layers))


def checked(mat, *, adopt=False):
    require(mat and "surface_edit" in mat and not mat.library, "local Surface material required")
    info = host.inspect_material(mat)
    require(not info["issues"], f"native edits need review: {info['issues']}")
    require(adopt == info["strength_changed"], "unexpected native strength state, inspect before editing")
    return info


def check_private(mat):
    """Reject shared, linked or animated editable dependencies, including nested groups."""
    require(mat.users - int(mat.use_fake_user) == 1 and mat.is_editable and not mat.asset_data,
            "expected one private, editable assignment")
    text = mat["surface_edit"]
    require(text.users == 1 and not text.library, "shared edit data")
    seen = set()

    def visit(tree):
        require(not tree.library and tree not in seen, "shared or recursive graph")
        seen.add(tree)
        for node in tree.nodes:
            if node.type == "GROUP":
                require(node.node_tree and node.node_tree.users == 1, "shared group")
                visit(node.node_tree)
            elif node.type == "TEX_IMAGE":
                im = node.image
                require(im and not im.library and im.users == (2 if im == mat["surface_mask"] else 1),
                        "shared image")
    visit(mat.node_tree)


def observe(r, *, strict=True, after=False):
    name, index = r["object"], r["slot"]
    obj, ref = slot(name, index)
    mat = ref.material
    geo = geometry(obj, index)
    edit = r.get("edit", {})
    op = edit.get("op")
    info = host.inspect_material(mat) if mat and "surface_edit" in mat else None
    target = dict(object=name, slot=index, link=ref.link, geometry=geo, surface=info,
                  material=mat.name if mat else None, material_users=mat.users if mat else 0)
    others = {}
    ids = set()
    for m in bpy.data.materials:
        if "surface_edit" not in m:
            continue
        record = info if mat == m else host.inspect_material(m)
        instance = record["instance_id"]
        if strict:
            require(instance and instance not in ids, "duplicate instance identity")
        ids.add(instance)
        if m != mat:
            others[m.name] = digest(record)
    result = dict(target=target, others=others)
    if not strict:
        return result
    check_target(obj, index)
    require(not bpy.data.libraries and not any(im.source=="FILE" and not im.packed_file
            for im in bpy.data.images), "only self-contained local projects supported")
    require(not obj.library and not obj.data.library and obj.data.users == 1
            and obj.is_editable and obj.data.is_editable and geo["assigned"], "shared or unused target")
    require(bpy.context.scene.unit_settings.scale_length == 1, "expected one metre per unit")
    creating = op in ("clone", "build")
    if after:
        checked(mat)
        check_private(mat)
        if op == "patch_mask":
            import hashlib
            import numpy as np
            image = mat["surface_mask"]
            buffer = np.empty(image.size[0]*image.size[1]*4, dtype=np.float32)
            image.pixels.foreach_get(buffer)
            result["mask_rgba"] = hashlib.sha256(np.rint(buffer*255).astype(np.uint8)).hexdigest()
            for p in edit["points"]:
                start = 4*(p["y"]*image.size[0] + p["x"])
                code = int(p["value"]*255+0.5)
                require(all(int(v*255+0.5) == code for v in image.pixels[start:start+3]),
                        "patched pixel value mismatch")
    else:
        require(target["material"] == r["expected_material"], "target material changed")
        if creating:
            require(edit["name"] not in bpy.data.materials, "name collision")
        else:
            info = checked(mat, adopt=op == "adopt")
            check_private(mat)
            if op == "adopt":
                require(abs(info["strength"]-edit["strength"]) < 1e-7, "native edit value mismatch")
            if op == "patch_mask":
                w, h = mat["surface_mask"].size
                require(all(p["x"] < w and p["y"] < h for p in edit["points"]), "point outside image")
    if op == "clone" and not after:
        _, original = slot(edit["source_object"], edit["source_slot"])
        result["clone_source"] = checked(original.material)
        mat = original.material
    uv = (r["_uv"] if op == "build" and not after else json.loads(mat["surface_edit"].as_string())["uv"])
    require(uv in geo["uv"], "missing UV layer: " + uv)
    return result


def apply(plan, instance):
    r = plan["request"]
    edit = r["edit"]
    _, ref = slot(r["object"], r["slot"])
    op = edit["op"]
    if op == "build":
        binding = plan["binding"]
        require(all(sha(p) == binding["files"][k] for k,p in binding["paths"].items()),
                "texture changed after planning")
        ref.material = host.build_material(edit["name"], binding["spec"], binding["paths"],
                                           instance, edit["strength"])
        actual = host.inspect_material(ref.material)["images"]
        require(all(actual[k]["sha256"] == s for k,s in binding["files"].items()),
                "source and packed bytes differ")
    elif op == "clone":
        _, original = slot(edit["source_object"], edit["source_slot"])
        ref.material = host.clone_independent(original.material, edit["name"], instance)
    elif op == "patch_mask":
        host.patch_mask(ref.material, edit["points"])
    elif op in ("adopt","set_strength"):
        host.set_strength(ref.material, host.strength_socket(ref.material).default_value
                          if op == "adopt" else edit["strength"])
    else:
        raise ValueError("unknown edit")


def execute(job):
    token = job["token"]
    mode = token["mode"]
    require(bpy.app.background and bpy.app.version == (5,3,0) and bpy.app.build_hash == b"02f0899d78e3"
            and not bpy.app.online_access and not bpy.context.preferences.filepaths.use_scripts_auto_execute,
            "unexpected Blender build or runtime")
    source = Path(token["source"])
    if mode=="tile-direction":
        from surface_workflow.tiling.direction_proof import run
        return run(job)
    if mode in ("tile-retrieve","tile-check-receiver"):
        from surface_workflow.tiling.finish_receive import run
        return run(job)
    if mode in ("finish-build","finish-reopen","finish-rebuild"):
        from surface_workflow.tiling.finish_host import run
        return run(job)
    if mode in ("tile-produce", "tile-reopen"):
        from surface_workflow.tiling.worker import run
        return run(job)
    require(sha(source) == token["expected"], "project changed before open")
    require("FINISHED" in bpy.ops.wm.open_mainfile(filepath=str(source), load_ui=False, use_scripts=False),
            "project open failed")
    require(sha(source) == token["expected"], "project changed during open")
    if sys.platform == "linux" and os.environ.get("SURFACE_PRIVATE_COMPOSE_JOBS"):
        from surface_workflow.linux_compose import check_images
        check_images(bpy.data.images)
    if mode == "inspect":
        if not job.get("object"):
            return {"meshes":[dict(object=o.name, uv=[u.name for u in o.data.uv_layers],
                                   materials=[s.material.name if s.material else None for s in o.material_slots])
                              for o in bpy.context.scene.objects if o.type=="MESH"]}
        obj = bpy.context.scene.objects.get(job["object"])
        if obj and obj.type == "MESH" and not obj.material_slots and job["slot"] == 0:
            # Describe the empty handoff. Only a successful v2 plan can authorize creation.
            return dict(target=dict(object=obj.name, slot=0, slot_exists=False, link=None,
                                    geometry=geometry(obj, 0), surface=None,
                                    material=None, material_users=0), others={})
        result = observe(job, strict=False)
        result["target"]["slot_exists"] = True
        obj, ref = slot(job["object"], job["slot"])
        if ref.material and ("surface_procedural_edit" in ref.material or "surface_procedural_sha256" in ref.material):
            from surface_workflow.procedural.record import observe as probe
            data, geo, changes = probe(obj, job["slot"], ref.material, allow_transform=True, allow_strength=True)
            result["target"]["surface"] = dict(kind="procedural", instance_id=data["instance_id"],
                    record_sha256=ref.material["surface_procedural_sha256"], changes=changes,
                    refresh_required=geo != data["binding"], next_action="procedural", issues=[])
        elif ref.material and "surface_layers_edit" in ref.material:
            from surface_workflow.studio import inspect
            result["target"]["surface"] = inspect(ref.material, obj, job["slot"])
        return result
    plan = job["plan"]
    r = plan["request"].copy()
    if r["schema"] == "surface.request.v2":
        from surface_workflow.studio import process
        return process(job, root)
    if plan["binding"]:
        r["_uv"] = plan["binding"]["spec"]["sampling"]["uv"]
    if mode == "observe":
        from surface_workflow.observation import render
        observe(r, after=True)
        obj, _ = slot(r["object"], r["slot"])
        return render(obj, r["slot"], Path(job["directory"]))
    if mode == "verify":
        return observe(r, after=True)
    before = observe(r)
    if mode == "plan":
        if r["edit"]["op"] == "patch_mask":
            _, ref = slot(r["object"], r["slot"])
            with (root / "original.png").open("xb") as stream:
                stream.write(ref.material["surface_mask"].packed_file.data)
        return before
    require(mode == "write" and before == plan["observation"], "plan no longer matches Blender")
    attempt = Path(job["attempt"])
    candidate = attempt / "candidate.blend"
    with lock(attempt / "worker.lock"):
        require(not candidate.exists() and read(attempt / "permit.json") == job["permit"],
                "expired or occupied writer")
        apply(plan, job["permit"]["instance_id"])
        observation = observe(r, after=True)
        require(observation["others"] == before["others"], "unrelated instance changed")
        bpy.context.preferences.filepaths.save_version = 0
        require("FINISHED" in bpy.ops.wm.save_as_mainfile(filepath=str(candidate), check_existing=True,
                relative_remap=False, compress=True, copy=True), "save failed")
        write(attempt / "written.json", dict(permit=job["permit"], candidate_sha256=sha(candidate),
                                               observation=observation))
        return observation


if __name__ == "__main__":
    root = Path(sys.argv[sys.argv.index("--")+1])
    job = read(root / "job.json")
    if os.environ.get("SURFACE_PRIVATE_COMPOSE_JOBS") and sys.platform == "linux":
        from surface_workflow.jobs import compose_scope
        from surface_workflow.linux_compose import check_request
        require(root.parent == compose_scope()/"surface/processes" and root.name == job["token"]["id"]
                and job["token"]["mode"] in ("plan","write","verify","observe"), "unregistered Compose worker")
        check_request(job["plan"]["request"],compose_scope())
    standalone = job["token"]["mode"] in ("tile-reopen","finish-reopen","finish-rebuild")
    if not standalone:
        surface_workflow.register()
    try:
        observation = execute(job)
        write(root / "result.json", dict(token=job["token"], ok=True, observation=observation))
    except Exception as exc:
        write(root / "result.json", dict(token=job["token"], ok=False, error=str(exc)))
        raise
    finally:
        if not standalone:
            surface_workflow.unregister()
