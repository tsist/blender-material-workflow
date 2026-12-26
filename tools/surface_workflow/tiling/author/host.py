"""Blender adapter for a single, private tile author file. No external scripts or links."""
import hashlib
import json
from pathlib import Path

import bpy
import numpy as np

from ...jobs import digest, encode, read, require, sha, write
from .. import controls
from ..worker import _build, _empty
from ..seams import linearize_byte_color
from .contract import MARK, STAMP, check_record, refs
from .masks import influence, thumbnail, visible


def _raw(image):
    require(image and not image.library and not image.is_dirty and image.source == "FILE"
            and image.packed_file, "missing, linked or edited image")
    return image.packed_file.data


def _key(i):
    return "input_%04d" % i


def _save(job):
    out = Path(job["folder"])
    recipe = job["recipe"]
    record = check_record(job["record"])
    _empty()
    mat = _build(recipe, out/"raw")
    controls.equip(mat, recipe)
    mat.asset_clear()
    text = bpy.data.texts.new("Surface • " + record["project"][:16])
    text.use_fake_user = False  # The owning material provides the single real reference.
    text.write(encode(record).decode())
    require(text.as_string().encode() == encode(record), "truncated author record")
    mat[MARK] = text
    mat[STAMP] = digest([record,mat[controls.META]])
    current = {item["sha256"]:mat.node_tree.nodes[k].image for k,item in recipe["maps"].items()}
    for i, key in enumerate(sorted({v["sha256"] for v in refs(record["spec"])})):
        im = current.get(key)
        if im is None:
            f = Path(job["blobs"][key])
            raw = f.read_bytes()
            require(hashlib.sha256(raw).hexdigest() == key, "frozen input changed")
            im = bpy.data.images.load(str(f), check_existing=False)
            im.name = "Source • " + key[:24]
            im.colorspace_settings.name = "Non-Color"
            im.filepath_raw = "//source-" + key[:24] + ".png"
            im.pack(data=raw,data_len=len(raw))
            del raw
        text[_key(i)] = im
    for k,gain in job["gains"].items():
        mat.node_tree.nodes[controls.CONTROL+k].inputs[1].default_value = gain
    # This is a disposable preview sphere in a dedicated author file, never the delivery library.
    bpy.ops.mesh.primitive_uv_sphere_add(segments=64,ring_count=32)
    obj = bpy.context.object
    obj.name = "Surface · 周期预览"
    obj.data.name = "Surface · UV"
    obj.data.materials.append(mat)
    bpy.ops.object.shade_smooth()
    bpy.context.scene.render.engine = "CYCLES"
    if "relief" in recipe:
        sub = obj.modifiers.new("Surface · 预览细分", "SUBSURF")
        sub.levels = sub.render_levels = min(3, recipe["relief"].get("subdivision", 3))
        sub.uv_smooth = "NONE"
    dest = out/"author.blend"
    require(not dest.exists(),"occupied author file")
    bpy.context.preferences.filepaths.save_version = 0
    require("FINISHED" in bpy.ops.wm.save_as_mainfile(filepath=str(dest),compress=True,copy=True,
            relative_remap=False,check_existing=True), "candidate save failed")
    return dict(sha256=sha(dest), record=digest(record))


def _pixels(im, size):
    require(tuple(im.size)==tuple(size), "incorrect input image size")
    buf = np.empty((size[1],size[0],4), np.float32)
    im.pixels.foreach_get(buf.ravel())
    return buf


def _wet(job):
    from .wet import solve
    _empty()
    planes = {}
    for key, ref in job["inputs"].items():
        require(sha(ref["path"])==ref["sha256"],"wet source changed")
        im=bpy.data.images.load(ref["path"],check_existing=False)
        # Read raw PNG codes for both float and byte buffers. The host only decodes
        # sRGB automatically on float buffers. Apply the transfer exactly once.
        im.colorspace_settings.name = "Non-Color"
        buf=_pixels(im,job["size"])
        if key=="base_color":
            linearize_byte_color(buf[...,:3])
        planes[key]=(buf[:,:,:3] if key=="base_color" else buf[:,:,0]).copy()
        del buf
        bpy.data.images.remove(im)
    stats = solve(planes,job["size_m"],job["height"],job["settings"],Path(job["folder"]))
    require(not stats["clipped_backfaces"] and not stats["reconstruction"]["over_3"],
            "wet displacement cannot reproduce full normals; inspect height or reduce sigma")
    return stats


def _load(job):
    t = job["token"]
    require("FINISHED" in bpy.ops.wm.open_mainfile(filepath=t["source"],load_ui=False,use_scripts=False),
            "cannot open author file")
    authors = [m for m in bpy.data.materials if MARK in m]
    if not authors and t["mode"] == "author-inspect":
        return dict(editable=False, reason="没有可验证的分件记录。仅可使用成品已有的调节。", materials=[
            m.name for m in bpy.data.materials if controls.META in m])
    require(len(authors)==1 and not bpy.data.libraries,"expected exactly one local author")
    mat, = authors
    obj = next((o for o in bpy.data.objects if o.type=="MESH" and o.active_material==mat),None)
    require(obj and len(bpy.data.objects)==1 and obj.data.users==1 and not obj.animation_data
            and not obj.data.animation_data and len(obj.material_slots)==1 and not obj.data.shape_keys
            and mat.users-int(mat.use_fake_user)==1 and not mat.asset_data and not mat.library,
            "single private preview and material required, shared assignments cannot be rebuilt")
    text = mat[MARK]
    require(isinstance(text,bpy.types.Text) and not text.library and text.users==1 and
            not text.filepath and not text.use_module, "missing, external or shared author record")
    record = check_record(json.loads(text.as_string()))
    require(mat[STAMP]==digest([record,mat[controls.META]]),"author or material metadata changed")
    recipe, values = controls.state(mat)
    controls.check_calibration(mat, recipe)
    require(recipe==job.get("expected_recipe",recipe),"generated recipe mismatch")
    require(digest(record)==job.get("expected_record",digest(record)), "author round trip mismatch")
    active = {k:v for k,v in values.items() if v!=1.0}
    require(active==job.get("expected_gains",active),"control gains were not preserved")
    spec=record["spec"]
    root = Path(job["folder"]) if job.get("folder") else None
    extracting=t["mode"]=="author-extract"
    if extracting:
        (root/"inputs").mkdir()
        (root/"before").mkdir()
    images = {}
    seen = {}
    for i,key in enumerate(sorted({v["sha256"] for v in refs(spec)})):
        im = text[_key(i)]
        data = _raw(im)
        require(hashlib.sha256(data).hexdigest()==key,"frozen input changed")
        images[key]=im
        seen[im]=seen.get(im,0)+1
        if extracting:
            with (root/"inputs"/(key+".png")).open("xb") as f:
                f.write(data)
        del data
    for k,item in recipe["maps"].items():
        im = mat.node_tree.nodes[k].image
        seen[im] = seen.get(im,0)+1
        data = _raw(im)
        require(hashlib.sha256(data).hexdigest()==item["sha256"] and
                item["path"]==k+".png","replaced image or broken output reference: "+k)
        if extracting:
            with (root/"before"/(k+".png")).open("xb") as f:
                f.write(data)
        del data
    require(all(im.users==count and not im.use_fake_user for im,count in seen.items()),
            "shared image; detach before rebuilding")
    result=dict(editable=True,record=record,recipe=recipe,gains=active,
                controls=sorted(values),record_sha256=digest(record),source_count=len(images))
    if "target" in job:
        layer = next((v for v in spec["layers"] if v["id"]==job["target"]),None)
        require(layer is not None,"part has no verified editable mask")
        size=recipe["resolution"]
        def mask(p):
            area=_pixels(images[p["mask"]["sha256"]],size)[::-1,:,0]
            return area>.5
        radii = {k:0 for k in (layer["maps"] if layer["kind"]!="tint" else ["base_color"])}
        if "wet" in spec:
            from .wet import radii as wet_radii
            radii=wet_radii(spec["wet"])
        groups,binary = visible(spec, layer, radii, mask)
        allowed = influence(root, groups, radii)
        result.update(allowed=allowed)
        im=mat.node_tree.nodes["base_color"].image
        rgb=_pixels(im,size)[::-1,:,:3]
        if not im.is_float:
            linearize_byte_color(rgb)
        result["preview"] = thumbnail(root, rgb,binary)
    if job.get("export"):
        full=controls.export_current(mat,root/"textures")
        result["export"]=full["recipe"]
    elif extracting and active:
        result["prior_export"]=controls.export_current(mat,root/"prior-export")["recipe"]
    return result


def run(job):
    t=job["token"]
    require(sha(t["source"])==t["expected"],"source changed before worker","CONFLICT")
    if t["mode"]=="author-save":
        return _save(job)
    if t["mode"]=="author-wet":
        return _wet(job)
    return _load(job)
