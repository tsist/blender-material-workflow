"""Author-side v2 validation and isolated native reconstruction, only in offline workers."""
from copy import deepcopy
from pathlib import Path
import sys
import uuid

import bpy

from guard import (AUTHOR, COPY, POLICY, STUDIO, TRACE, decode, digest, encode, file_hash,
                   need, trace_check)
from stock import bundle, cold, open_file, target, uv_state

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from surface_workflow import layers, studio
from surface_workflow.host.isolation import check_target
from surface_workflow.jobs import Runtime, read, write
from surface_workflow.studio import family


def validate(rt, mat, obj=None):
    info = studio.inspect(mat, obj, 0 if obj else None)
    need(not info["issues"] and not info["changes"], "UNRESOLVED_V2_EDIT")
    record = studio._load(mat)
    family.check(studio._family_call(rt), record["family"])
    need(info["order"] == ["base", "grip"] and not record["base"]["images"] and
         info["weight"] == info["images"]["gripWeight"]["sha256"] and
         info["face_gate"] == record["gate"] and
         info["observed"]["uv"] == info["sampling"]["uv"] == record["geometry"]["uv"]
         == record["grip"]["uv"] == record["base"]["uv"], "NOT_A_V2_GRIP")
    return info


def extract(p, root, rt):
    before = uv_state()
    obj = target(p)
    check_target(obj, 0)
    mat = obj.material_slots[0].material
    need(mat and TRACE in mat and not mat.use_fake_user, "NOT_A_CATALOG_COPY")
    trace = decode(mat[TRACE])
    trace_check(trace, p)
    summary, record, layer, blocks = bundle(mat, source=True)
    need(not any(b.library_weak_reference for b in blocks), "WEAK_ASSIGNED_COPY")
    need(summary["instance"] == trace["instance"] and summary["uv"] == p["uv"] and
         record["geometry"]["slot"] == 0 and layer["revision"] == 1 and not layer["edits"],
         "WRONG_INSTANCE_OR_UV")
    info = validate(rt, mat, obj)
    need(info["geometry_checked"] and info["instance_id"] == summary["instance"], "MISSING_GEOMETRY")
    need(not set(record["grip"]).intersection(
        ("exports", "prior", "rebind", "coverage_png", "instance")), "UNSUPPORTED_GRIP_SOURCE")
    raw = studio._old_sources(mat, record, root)
    studio._validate_prior(rt, obj, 0, raw, record, info, root)
    after = uv_state()
    need(after == before, "UV_CHANGED")
    weak = sum(bool(b.library_weak_reference) for b in bpy.data.user_map())
    solo = None
    if "solo" in p:
        # No reads through Blender weak pointers. The second independent pin is the only input.
        open_file(p["solo"], p["solo_sha256"])
        need(not bpy.data.objects and len(bpy.data.materials) == 1, "WRONG_SOLO")
        m, = bpy.data.materials
        s, r, l, deps = bundle(m, source=True)
        refs = [d.library_weak_reference for d in deps if d.library_weak_reference]
        need(m.use_fake_user and decode(m[TRACE]) == trace and dict(s, path=summary["path"]) == summary
             and r == record and l == layer and validate(rt, m)["structure_sha256"] == summary["graph"],
             "SOLO_DRIFT")
        need(len(refs) == 5 and all(Path(ref.filepath) == Path(p["file"]) for ref in refs),
             "WRONG_WEAK_ORIGIN")
        solo = dict(weak=len(refs), sha256=p["solo_sha256"])
        blocks = deps
        need(file_hash(p["solo"]) == p["solo_sha256"], "SOLO_CHANGED")
    with (root/"weight.png").open("xb") as stream:
        stream.write(blocks[3].packed_file.data)
    need(file_hash(root/"weight.png") == record["weight"], "PACKED_WEIGHT_CHANGED")
    transfer = write(root/"author.json", dict(record=record, trace=trace, summary=summary))
    return dict(summary=summary, weak=weak, solo=solo, uv_before=before, uv_after=after,
                transfer_sha256=transfer)


def independent(rt, previous, identity):
    """Replay only the supported base and pins. Prove every non-identity field survived."""
    native = studio._family_call(rt)
    old = family.check(native, previous)["record"]
    expected = deepcopy(old)
    expected["instance_id"] = expected["payload"]["grip"]["instance"] = identity
    stations = {site:dict(base=old[site]["base"], mode="independent") for site in ("material", "mask")}
    fresh = family._collect(family._ready(native, "bind", instance_id=identity, **stations,
                            binding=old["binding"], raster=old["raster"], payload=expected["payload"]))
    edits = [dict(op="pin", site=site, id=k, value=old[site]["local"]["items"][k]["value"], origin=v)
             for site in stations for k,v in old[site]["pins"].items()]
    result = family.revise(native, fresh, edits, {})
    need(result["record"] == expected and result["record_sha256"] != previous["record_sha256"],
         "LOSSY_FAMILY_FORK")
    return result


def build(p, folder, rt):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    need(not bpy.data.filepath and not bpy.data.materials and not bpy.data.objects, "NOT_EMPTY")
    source = folder/"extract"
    transfer = read(source/"author.json", p["transfer_sha256"])
    summary, trace, record = (transfer[k] for k in ("summary", "trace", "record"))
    trace_check(trace, p)
    instance, family_id = uuid.uuid4().hex, uuid.uuid4().hex
    local = dict(schema="surface.portable.local.v1", policy=POLICY, source_sha256=p["source_sha256"],
                 instance=instance, family=family_id, trace=trace,
                 upstream_family_sha256=summary["family_sha256"])
    record["family"] = independent(rt, record["family"], family_id)
    raw = layers.with_final_weight(dict(op="layers.prepare", recipe=record["base"], paths={}),
             image_id="gripWeight", layer_id="grip", path=str(source/"weight.png"), sha256=record["weight"],
             size_px=record["grip"]["size"], uv=p["uv"], registration=record["base"]["registration"],
             target=record["family"]["roughness"])
    binding = rt.native("layers", body=raw)
    need(binding["recipe"]["sha256"] == summary["recipe"], "DIFFERENT_RECIPE")
    # Never set any Blender filename field to the staging path. Shorter replacements can
    # leave bytes past NUL in fixed-size Image and PackedFile buffers.
    recipe = binding["recipe"]
    layers.check_plan(recipe)
    layers.validate_gate(recipe["spec"], record["gate"])
    image_row, = recipe["spec"]["images"]
    data = (source/"weight.png").read_bytes()
    need(image_row["id"] == "gripWeight" and image_row["sha256"] == digest(data) == record["weight"]
         and image_row["role"] == "Non-Color" and image_row["size_px"] == [512, 512], "BAD_IMAGE_SPEC")
    image = bpy.data.images.new("Layer · gripWeight", width=512, height=512)
    image.source = "FILE"
    image["sl_image"] = "gripWeight"
    image.filepath_raw = "//layers/" + uuid.uuid4().hex + "/source.png"
    image.alpha_mode, image.colorspace_settings.name = "CHANNEL_PACKED", "Non-Color"
    image.pack(data=data, data_len=len(data))
    image.packed_files[0].filepath = image.filepath_raw
    # Drop the generated blank buffer, then decode only the packed file. reload() tries disk.
    image.buffers_free()
    need(list(image.size) == [512, 512] and image.has_data, "BAD_DECODE")
    mat = layers._make("Local Grip " + instance[:12], recipe, {"gripWeight":image}, instance,
                       face_gate=record["gate"])
    record["layer_sha256"] = layers.inspect_material(mat)["edit_sha256"]
    text = bpy.data.texts.new(mat.name+" · Surface")
    text.use_fake_user = False
    text.write(studio._portable(record))
    mat[STUDIO], mat[AUTHOR], mat[COPY] = text, digest(record), encode(local).decode()
    mat.use_fake_user = True
    validate(rt, mat)
    audit = cold(p)
    current = audit["summary"]
    need(all(summary[k] == current[k] for k in
             ("graph","uv","geometry","recipe","packed","pixels","target")) and
         all(summary[k] != current[k] for k in
             ("instance","family","family_sha256","path","author","layer")), "COPY_DRIFT")
    path = folder/".staging"/"material.blend"
    need(not path.exists(), "DESTINATION_EXISTS")
    # Writing just the selected ID closure avoids saving factory workspaces and their file browser.
    bpy.data.libraries.write(str(path), {mat}, path_remap="NONE", compress=False, fake_user=True)
    return dict(audit=audit, blend_sha256=file_hash(path))


def run(mode, p, root):
    rt = Runtime(bpy.app.binary_path, root, p["timeout"])
    if mode == "extract":
        return extract(p, root, rt)
    if mode == "build":
        return build(p, root.parent, rt)
    need(mode == "verify", "BAD_MODE")
    audit = cold(p)
    info = validate(rt, bpy.data.materials[0])
    return dict(audit=audit, graph=info["structure_sha256"], recipe=info["recipe_sha256"],
                issue_count=len(info["issues"]))
