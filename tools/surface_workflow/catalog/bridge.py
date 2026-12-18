"""Blender-side bridge for the accepted B2 compose profile. No standalone writer."""
from copy import deepcopy
import json
from pathlib import Path

import bpy

from .. import studio
from ..host.isolation import check_target
from ..jobs import require
from . import ASSET, LIBRARY, MASTER, ORIGIN, TRACE, POLICY


def clean_report(mat, obj=None):
    result = studio.inspect(mat, obj, 0 if obj else None)
    require(not result["issues"] and not result["changes"], "unresolved native or author edits")
    return result


def create(job, host):
    """Make a new native-only master in an empty physical sandbox. No indexing or publication."""
    target = Path(host.new_file(job["out"]))
    require(target.name == ASSET and target.parent.parent == Path(job["directory"]).parent and
            target.parent.name == "library" and not any(target.parent.iterdir()), "expected empty trial library")
    config = Path(bpy.utils.user_resource("CONFIG"))
    require(config == Path(job["directory"])/"config" and not (config/"userpref.blend").exists(),
            "expected fresh trial preferences")
    obj = bpy.context.scene.objects[job["object"]]
    check_target(obj, 0)
    mat = obj.material_slots[0].material
    require(not mat.asset_data and not any(k in mat for k in (ORIGIN, "asset_id", TRACE, MASTER)) and
            mat.users == 1, "expected local work material")
    before = host.snapshot(mat)
    report = clean_report(mat,obj)
    require(report == job["written"]["surface"] and mat[studio.HASH] == job["written"]["author_sha256"] and
            before["packed"] == job["written"]["weight"], "working source content changed")
    master = dict(schema="surface.catalog.native.v1", id="workshop.case-blue", revision=1,
                  source=job["provenance"], use=POLICY, license="unconfirmed", redistribute=False)
    mat[MASTER] = host.stringify(master)
    mat.asset_mark()
    mat.asset_data.description = "B2 local technical trial only. Redistribution not cleared."
    bpy.data.libraries.write(str(target), {mat}, path_remap="NONE", fake_user=False, compress=True)
    entry = bpy.context.preferences.filepaths.asset_libraries.new(name=LIBRARY, directory=str(target.parent))
    entry.import_method = "APPEND"
    require("FINISHED" in bpy.ops.wm.save_userpref() and (config/"userpref.blend").is_file(),
            "could not save private test profile")
    return dict(candidate=dict(file=str(target),sha256=host.file_sha(target)), row=before, master=master)


def check_master(job, host, mat):
    require(mat.asset_data and json.loads(mat[MASTER]) == job["master"] and
            mat.asset_data.catalog_id == "00000000-0000-0000-0000-000000000000" and
            not any(k in mat for k in ("asset_id", TRACE)), "invalid source identity")
    row = host.snapshot(mat)
    clean_report(mat)
    # On first append Blender may remap the packed FILE name. It must stay fixed thereafter.
    expected = deepcopy(job["baseline"])
    if not job.get("anchor"):
        expected.update(path=row["path"],packed_path=row["packed_path"])
    require(row == (job.get("anchor") or expected), "source content differs from approved baseline")
    return row


def release(job, host):
    """Consume the real placement first. Keep its unique anchor, release only the fresh empty DATA slot."""
    obj = bpy.context.scene.objects[job["object"]]
    check_target(obj, 0)
    slot, = obj.material_slots
    mat = slot.material
    require(mat and slot.link == "OBJECT" and obj.data.materials[0] is None and
            [m for m in bpy.data.materials if ORIGIN in m] == [mat] and
            json.loads(mat[ORIGIN]) == job["origin"], "wrong placement or occupied DATA slot")
    require(mat.users-int(mat.use_fake_user) == 1, "source still in use")
    row = check_master(job, host, mat)
    rec = studio._load(mat)
    grip = deepcopy(rec["grip"])
    require(not rec["base"]["images"] and rec["family"] and not any(
        rec["family"]["record"][field]["pins"] for field in ("material","mask")), "unsupported source")
    # Rebind only a clean B2 definition. No generic copying or removal of the asset tool's origin.
    grip.pop("mode")
    grip.pop("probes", None)
    anchor, = grip["anchors"]
    anchor["object"] = obj.name
    edit = dict(op="compose", layers=dict(op="layers.prepare", recipe=rec["base"], paths={}),
                grip=grip, target_roughness=rec["family"]["roughness"], name=job["material"],
                modes=dict(material="independent", mask="independent"))
    mat.use_fake_user = True
    slot.material = None
    slot.link = "DATA"
    require(mat.users == 1 and slot.material is None and mat.use_fake_user, "anchor not released")
    return dict(anchor=row, candidate=host.save(job["out"]), edit=edit)


def retire_previous(prior, host):
    """In a verified revision copy only. Remove exactly the obsolete dependency set or fail."""
    groups = [g for g in bpy.data.node_groups if g.users == 0]
    texts = [t for t in bpy.data.texts if t.users == 0]
    if not groups and not texts:
        return
    require(len(groups) == 1 and len(texts) == 2 and
            {host.sha(t.as_string().encode()) for t in texts} == {prior["layer"],prior["studio"]},
            "unknown orphan author records")
    old, = groups
    image, = [n.image for n in old.nodes if n.type == "TEX_IMAGE"]
    require(old.name == prior["name"]+" · Layers" and image.users == 1 and
            image.filepath == prior["path"] and host.sha(image.packed_file.data) == prior["packed"] and
            all(not b.library and not b.asset_data for b in (old,image,*texts)),
            "unexpected old graph or image ownership")
    bpy.data.batch_remove(ids=[old,image,*texts])


def perform(job, host):
    mode = job["mode"]
    if mode == "master":
        return create(job,host)
    if mode in ("verify-master","repack"):
        mat, = bpy.data.materials
        require(ORIGIN not in mat and not bpy.data.objects and not bpy.data.libraries, "contaminated library")
        if mode == "repack":
            check_master(job,host,mat)
            out = host.new_file(job["out"])
            bpy.data.libraries.write(out, {mat}, path_remap="NONE", fake_user=False, compress=False)
            return dict(candidate=dict(file=out,sha256=host.file_sha(out)))
        return dict(row=check_master(job,host,mat))
    if mode == "release":
        return release(job,host)
    if mode == "stamp":
        obj = bpy.context.scene.objects[job["object"]]
        check_target(obj, 0)
        mat = obj.material_slots[0].material
        result = clean_report(mat,obj)
        require(TRACE not in mat and result["instance_id"] == job["instance"] and
                result["family"]["record_sha256"] == job["record_sha256"], "unexpected compose result")
        prior = job.get("parent")
        if prior:
            retire_previous(prior,host)
        meta = dict(schema="surface.catalog.instance.v1", definition=job["definition"],
                    instance=result["instance_id"], target=obj.name, slot=0, link="DATA",
                    receipt_sha256=job["receipt_sha256"], placement_sha256=job.get("placement_sha256"),
                    parent=prior["instance"] if prior else None)
        mat[TRACE] = host.stringify(meta)
        rows = host.audit(job)
        return dict(candidate=host.save(job["out"]), rows=rows)
    if mode == "check":
        rows = host.audit(job)
        for name in job["objects"]:
            obj = bpy.context.scene.objects[name]
            if name not in job["drift"]:
                clean_report(obj.material_slots[0].material,obj)
            else:
                require(studio.inspect(obj.material_slots[0].material,obj,0)["issues"],
                        "native edits not detected")
        if job.get("origin"):
            mat, = [m for m in bpy.data.materials if ORIGIN in m]
            check_master(job,host,mat)
        return dict(rows=rows)
    raise ValueError("unknown bridge action")
