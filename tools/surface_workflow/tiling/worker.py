"""The asset contains exactly one material plus packed PNGs. Scenes are disposable."""
from hashlib import sha256
from pathlib import Path
from shutil import copyfile

import bpy
import numpy as np

from ..jobs import require, sha, write
from .contract import NORMALS, SPLIT, map_dimensions
from .grain import Grain, PREFIX as MICRO_PREFIX
from .ends import EndProjection, PREFIX
from .usage import PORTS, _instructions, _normals, _transform, _units, _value
from .seams import analyze, band_profiles, triage, linearize_byte_color


def _empty():
    require("FINISHED" in bpy.ops.wm.read_factory_settings(use_empty=True), "empty startup failed")


def _build(recipe, folder):
    mat = bpy.data.materials.new(recipe["name"])
    mat.use_nodes = True
    mat.asset_mark()
    mat["tile_size_m"] = recipe["size_m"]
    mat["tile_normal"] = "tangent +Y"
    if "height" in recipe:
        mat["height_zero"] = recipe["height"]["zero"]
        mat["height_scale_m"] = recipe["height"]["scale_m"]
    tree = mat.node_tree
    tree.nodes.clear()

    def node(kind, x, y):
        n = tree.nodes.new("ShaderNode" + kind)
        n.location = x, y
        return n

    link = tree.links.new
    capped = "end_projection" in recipe
    uv = node("TexCoord", -4500 if capped else -1550, 510)
    mapping = node("Mapping", -4250 if capped else -1290, -135)
    mapping.label = "Tile scale / offset"
    link(uv.outputs["UV"], mapping.inputs["Vector"])
    ends = EndProjection(tree, uv, recipe["end_projection"], recipe=recipe) if "end_projection" in recipe else None
    bsdf = node("BsdfPrincipled", 0, 240)
    mapping.inputs["Scale"].default_value, mapping.inputs["Location"].default_value = _transform(recipe)
    output = node("OutputMaterial", 360, 240)
    link(bsdf.outputs[0], output.inputs["Surface"])
    # Blender's implicit tangent is radial. Brushed finishes need the U tangent
    # from whichever UV layer the receiving object has active for rendering.
    if "anisotropy" in recipe["maps"] or recipe["params"].get("anisotropy", 0):
        tangent = node("Tangent", -340, 400)
        turning = ends and ends.turned
        tangent.direction_type = "RADIAL" if recipe.get("tangent")=="RADIAL_Z" and not turning else "UV_MAP"
        if tangent.direction_type == "RADIAL":
            tangent.axis = "Z"
            tangent.label = "Circumferential / UV Map for flat stock"
        tangent.uv_map = ""
        if turning:
            tangent.location=(-2100,1610)
            tangent.label="Straight stock / active UV"
        link(ends.tangent(tangent.outputs[0]) if turning else tangent.outputs[0], bsdf.inputs["Tangent"])
    for key in recipe["params"]:
        if key in PORTS:
            bsdf.inputs[PORTS[key]].default_value = _value(recipe, key)
    if "subsurface_scale" in recipe["params"]:
        bsdf.subsurface_method = "RANDOM_WALK"
    if "transmission" in recipe["maps"] or recipe["params"].get("transmission", 0):
        if hasattr(mat, "use_raytrace_refraction"):
            mat.use_raytrace_refraction = True
    if "relief" in recipe:
        r = recipe["relief"]
        mat.displacement_method = r.get("method", "DISPLACEMENT")
        mat["tile_units_per_metre"] = _units(recipe)
        mat["tile_subdivision"] = r.get("subdivision", 5)
        mat["tile_displacement_scale_m"] = r["scale_m"]
        mat["tile_displacement_zero"] = r["zero"]
    # Keep editable parts in aligned rows. Auxiliary images sit below the
    # active layers. No group nodes, drivers, callbacks or external assets.
    surface_keys = [k for _, k, _ in _normals(recipe)]
    order = list(dict.fromkeys(surface_keys + list(PORTS) + ["displacement"]))
    order = [k for k in order if k in recipe["maps"]] + sorted(set(recipe["maps"])-set(order))
    if "micro" in recipe:
        order.remove("microheight")
        order.append("microheight")
    for i, key in enumerate(order):
        path = folder / (key + ".png")
        img = bpy.data.images.load(str(path), check_existing=False)
        img.name = path.name
        img.colorspace_settings.name = "sRGB" if key == "base_color" else "Non-Color"
        if key in {"displacement", "microheight"}:
            # Differentiating a half-precision ramp creates false ridges in EEVEE.
            # Keep the original PNG bytes and request full precision on the GPU.
            img.use_half_precision = False
        require(tuple(img.size) == map_dimensions(key, recipe["resolution"], recipe.get("micro")), "image decode failed: " + key)
        img.filepath_raw = "//" + path.name
        # Pack the original bytes, never a view-transformed re-save.
        raw = path.read_bytes()
        img.pack(data=raw, data_len=len(raw))
        tex = node("TexImage", -3160 if capped else -960, -180 - 395*i)
        tex.image, tex.extension, tex.interpolation = img, "REPEAT", "Linear"
        tex.name = key
        if key != "microheight":
            link(mapping.outputs[0], tex.inputs[0])
    # The end blend may read both displacement samples before connecting
    # any other layer. All image nodes must exist before the first mix.
    for key in order:
        tex = tree.nodes[key]
        if key == "displacement":
            disp = node("Displacement", -190, -1290)
            disp.space = "OBJECT"
            disp.label = "Macro relief / object units"
            disp.inputs["Midlevel"].default_value = r["zero"]
            disp.inputs["Scale"].default_value = r["scale_m"]*_units(recipe)
            link(ends.channel(key) if ends else tex.outputs[0], disp.inputs["Height"])
            link(disp.outputs[0], output.inputs["Displacement"])
        elif key in PORTS:
            link(ends.channel(key) if ends else tex.outputs[0], bsdf.inputs[PORTS[key]])
        elif key in {"normal", "coat_normal_full"} and "relief" in recipe:
            tex.label = "Full +Y / flat fallback"
        elif key == "microheight":
            tex.label = "Micro height / linear scalar"
        elif key in NORMALS:
            tex.label = key + " / tangent +Y"
        else:
            # Never multiply AO into albedo or apply height twice.
            tex.label = key + " / auxiliary only"
    grain = Grain(tree, recipe, mapping, ends, bsdf) if "micro" in recipe else None
    for i, (pin, key, strength) in enumerate(_normals(recipe)):
        tex = tree.nodes[key]
        normal = node("NormalMap", -1270 if capped else -520, 690 + 345*i)
        normal.label = "Surface detail" if not i else "Coating detail"
        normal.space = "TANGENT"
        normal.convention = "OPENGL"
        normal.inputs["Strength"].default_value = recipe["params"].get(strength, 1.)
        link(tex.outputs[0], normal.inputs["Color"])
        direction = normal.outputs[0]
        if ends:
            normal.name = "UV | " + pin
            direction = ends.normal(key, pin, recipe["params"].get(strength,1.), direction)
        link(direction, grain.target(bsdf, pin) if grain else bsdf.inputs[pin])
    for n in tree.nodes:
        n.select = False
    tree.nodes.active = bsdf
    return mat


def _produce(job):
    p = job["request"]
    out = Path(job["package"])
    bake_info = None
    if p["mode"] == "maps":
        for key, ref in p["maps"].items():
            copyfile(ref["path"], out / (key + ".png"))
            require(sha(out / (key + ".png")) == ref["sha256"], "map changed")
        keys = p["maps"]
    else:
        from .cycles import bake
        path = job["token"]["source"]
        require(sha(path) == job["token"]["expected"], "stale source")
        require("FINISHED" in bpy.ops.wm.open_mainfile(filepath=path, load_ui=False, use_scripts=False),
                "open failed")
        require(not bpy.data.libraries and all(im.packed_file for im in bpy.data.images
                if im.source not in {"VIEWER","GENERATED"}), "pack source images and localize libraries first")
        require(bpy.context.scene.unit_settings.scale_length == 1, "expected one metre per unit")
        bake_info = bake(p, out, strict_inputs=job.get("strict_inputs", False))
        keys = p["channels"]
    recipe = {key:p[key] for key in ("schema","name","size_m","params","height","resolution","mapping","relief","end_projection","tangent","micro") if key in p}
    split = None
    if "split_sigma_px" in p.get("relief", {}):
        from .relief import split_maps
        _empty()
        split = split_maps(out, p)
        keys = sorted(set(keys) | SPLIT)
        recipe["relief"] = {k:v for k, v in p["relief"].items() if k != "split_sigma_px"}
    if "relief" in recipe:
        recipe["relief"] = dict(recipe["relief"], full_precision=True)
    recipe.update(mode="maps", maps={key:dict(path=key+".png", sha256=sha(out/(key+".png"))) for key in keys})
    _empty()
    mat = _build(recipe, out)
    if p["preview"]:
        from .preview import render
        views, _ = render(mat, out.parent, 256, ["CYCLES"], p["size_m"], thumbnail=True,
                          recipe=recipe, studio=p.get("studio"))
        with bpy.context.temp_override(id=mat):
            require("FINISHED" in bpy.ops.ed.lib_id_load_custom_preview(filepath=views[0]["path"]),
                    "failed to embed default sphere preview")
    library = out / "material.blend"
    bpy.data.libraries.write(str(library), {mat}, fake_user=True, path_remap="NONE", compress=True)
    active = set(keys) & set(PORTS) | {k for _, k, _ in _normals(recipe)}
    if "relief" in recipe:
        active.add("displacement")
    sampling="active UV; REPEAT both axes; normal tangent +Y"
    if "micro" in recipe:
        active.add("microheight")
        sampling += f"; scalar microheight x{recipe['micro']['repeat']} after normals"
    if "end_projection" in recipe:
        sampling+=("; turned ends" if "turn_radius" in recipe["end_projection"] else "; planar ends")
        if recipe["end_projection"].get("turn_sampling")=="DUAL":
            sampling+=" (dual tangential sampling)"
        if recipe["end_projection"].get("turn_frame")=="TOOL":
            sampling+=" (tool tangent and meridian correction)"
        if recipe["end_projection"].get("normal_core"):
            active.add("normal")
            sampling+=" (full central normal and displaced slopes)"
            if "coat_normal_full" in keys:
                active.add("coat_normal_full")
                sampling+=" (independent central coat normal)"
        sampling+=" via Generated XY (End | Blend (0 = UV) disables)"
    if recipe.get("tangent")=="RADIAL_Z":
        sampling+=("; axial tangent, UV on flats perpendicular to Z" if "turn_radius" in recipe.get("end_projection",{})
                   else "; anisotropic tangent RADIAL Z (select UV Map for straight stock)")
    stamp = write(out/"manifest.json", dict(schema="surface.tile.package.v1", recipe=recipe,
        material_sha256=sha(library), colorspace="base_color sRGB, data Non-Color",
        sampling=sampling,
        auxiliary=sorted(set(keys)-active), accepted=False))
    spare = sorted(set(keys)-active)
    extra = "独立保留的备用图包括 " + "、".join(k + ".png" for k in spare) + "。" if spare else ""
    with (out/"USAGE.md").open("x", encoding="utf-8") as guide:
        guide.write("# 可平铺材质候选\n\n"
                    "在新工程选择文件 → 追加 → material.blend → Material。直接赋给使用活动渲染 UV 的物体。"
                    "使用映射节点调重复数。无需原场景或插件。\n\n"
                    f"一个周期占 {p['size_m'][0]} × {p['size_m'][1]} 米。基础色是 sRGB，数据图是 Non-Color。"
                    f"法线为 OpenGL +Y，读取活动 UV。{extra}避免重复凹凸。\n\n"
                    "贴图、参数及可用的高度解码值见 manifest.json 的 recipe。导出只证明生成了候选，"
                    "双轴无缝、关键材质特征和实时引擎适用性须看对应版本的独立复核。\n")
        guide.write(_instructions(recipe,p.get("studio") or {}))
    if p["preview"]:
        # Nothing from the photographic scene may be written to the library.
        require(views[0]["view"] == "sphere", "missing default sphere thumbnail")
    return dict(manifest_sha256=stamp, bake=bake_info, split=split)


def _cold(job):
    token, recipe = job["token"], job["recipe"]
    path = Path(token["source"])
    require(sha(path) == token["expected"] and list(path.parent.iterdir()) == [path], "isolate library first")
    _empty()
    with bpy.data.libraries.load(str(path), link=False) as (src, dst):
        require(src.materials == [recipe["name"]] and
                sorted(src.images) == sorted(k + ".png" for k in recipe["maps"]) and
                not any((src.objects, src.meshes, src.scenes,
                src.node_groups, src.collections, src.texts, src.actions, src.curves, src.cameras, src.lights)),
                "expected one Material without scene, objects, mesh or extra dependencies")
        dst.materials = list(src.materials)
    mat, = dst.materials
    require(mat and mat.asset_data and not mat.library and not mat.animation_data and
            not bpy.data.objects and not bpy.data.meshes and not bpy.data.node_groups and
            not any(block.library for block in bpy.data.user_map()), "non-local asset")
    tree = mat.node_tree
    require(tuple(mat["tile_size_m"]) == tuple(recipe["size_m"]) and mat["tile_normal"] == "tangent +Y",
            "wrong physical scale or normal convention")
    if "height" in recipe:
        require(mat["height_zero"] == recipe["height"]["zero"] and
                mat["height_scale_m"] == recipe["height"]["scale_m"], "wrong height scale")
    nodes = tree.nodes
    expected = ["TEX_COORD","MAPPING","BSDF_PRINCIPLED","OUTPUT_MATERIAL"]
    brushed = "anisotropy" in recipe["maps"] or recipe["params"].get("anisotropy", 0)
    extra = ["NORMAL_MAP" for _ in _normals(recipe)]
    if "relief" in recipe:
        extra.append("DISPLACEMENT")
    additions = {n for n in nodes if n.name.startswith(PREFIX)}
    micro_nodes = {n for n in nodes if n.name.startswith(MICRO_PREFIX)} if "micro" in recipe else set()
    require(not tree.animation_data and sorted(n.type for n in nodes if n not in (additions | micro_nodes)) ==
            sorted(expected + extra + ["TEX_IMAGE"]*len(recipe["maps"]) + (["TANGENT"] if brushed else [])), "unexpected graph")
    coord, mapping, shader, output = [next(n for n in nodes if n.type == k) for k in expected]

    checked_links = set()

    def wired(socket, src):
        require(len(socket.links) == 1 and socket.links[0].from_socket == src and socket.links[0].is_valid
                and not socket.links[0].is_muted, "unexpected link " + socket.node.name + "." + socket.name)
        checked_links.add(socket.links[0])

    wired(output.inputs["Surface"], shader.outputs[0])
    ends = EndProjection(tree,coord,recipe["end_projection"],wired,recipe) if "end_projection" in recipe else None
    if brushed:
        tangent = next(n for n in nodes if n.type == "TANGENT")
        turning = ends and ends.turned
        radial = recipe.get("tangent")=="RADIAL_Z" and not turning
        require(not tangent.uv_map and tangent.direction_type == ("RADIAL" if radial else "UV_MAP")
                and (not radial or tangent.axis == "Z"), "invalid tangent direction")
        wired(shader.inputs["Tangent"], ends.tangent(tangent.outputs[0]) if turning else tangent.outputs[0])
    wired(mapping.inputs[0], coord.outputs["UV"])
    scale, loc = _transform(recipe)
    require(not any(n.mute for n in nodes) and not coord.object and mapping.vector_type == "POINT"
            and np.allclose(mapping.inputs["Location"].default_value, loc)
            and np.allclose(mapping.inputs["Scale"].default_value, scale)
            and not any(mapping.inputs["Rotation"].default_value) and output.target == "ALL", "mapping changed")
    active = set(PORTS)
    if ends and ends.core:
        active.add("normal")
        if ends.separate_core:
            active.add("coat_normal_full")
    grain = Grain(tree, recipe, mapping, ends, shader, wired) if "micro" in recipe else None
    if grain:
        active.add("microheight")
    normal_nodes = set()
    for pin, key, strength in _normals(recipe):
        target = grain.target(shader, pin) if grain else shader.inputs[pin]
        require(target.is_linked, "unconnected " + pin)
        normal = nodes["UV | " + pin] if ends else target.links[0].from_node
        require(normal.type == "NORMAL_MAP" and normal.space == "TANGENT" and not normal.uv_map
                and normal not in normal_nodes and not normal.inputs["Strength"].is_linked
                and abs(normal.inputs["Strength"].default_value-recipe["params"].get(strength,1)) < 1e-5,
                "tangent frame or strength changed: " + key)
        require(normal.convention == "OPENGL", "expected tangent +Y for " + key)
        normal_nodes.add(normal)
        active.add(key)
        direction = normal.outputs[0]
        if ends:
            direction = ends.normal(key, pin, recipe["params"].get(strength,1.), direction)
        wired(target, direction)
        wired(normal.inputs["Color"], nodes[key].outputs[0])
    r = recipe.get("relief")
    if r:
        disp = next(n for n in nodes if n.type == "DISPLACEMENT")
        wired(disp.inputs["Height"], ends.channel("displacement") if ends else nodes["displacement"].outputs[0])
        wired(output.inputs["Displacement"], disp.outputs[0])
        active.add("displacement")
        require(disp.space == "OBJECT" and mat.displacement_method == r.get("method","DISPLACEMENT")
                and mat["tile_units_per_metre"] == _units(recipe) and mat["tile_subdivision"] == r.get("subdivision",5)
                and mat["tile_displacement_scale_m"] == r["scale_m"] and mat["tile_displacement_zero"] == r["zero"]
                and np.isclose(disp.inputs["Midlevel"].default_value, r["zero"])
                and np.isclose(disp.inputs["Scale"].default_value, r["scale_m"]*_units(recipe), atol=1e-10),
                "wrong displacement mode, zero, or scale")
    else:
        require(not output.inputs["Displacement"].is_linked, "unexpected displacement")
    for key in recipe["params"]:
        if key in PORTS:
            pin = shader.inputs[PORTS[key]]
            require(not pin.is_linked and np.allclose(pin.default_value, _value(recipe,key)),
                    "parameter mismatch: " + key)
    if "subsurface_scale" in recipe["params"]:
        require(shader.subsurface_method == "RANDOM_WALK", "scatter method changed")
    reference = nodes.new("ShaderNodeBsdfPrincipled")
    overrides = {PORTS[k] for k in recipe["params"] if k in PORTS}
    for pin, default in zip(shader.inputs, reference.inputs):
        if not pin.is_linked and pin.name not in overrides and hasattr(pin, "default_value"):
            require(np.array_equal(pin.default_value, default.default_value), "untracked value " + pin.name)
    nodes.remove(reference)
    from .preview import render, channel_sheet
    reviews, sheets = {}, {}
    split_pixels={}
    proof = Path(job["evidence"])
    for key, row in recipe["maps"].items():
        tex = nodes[key]
        im = tex.image
        require(tex.type == "TEX_IMAGE" and tex.extension == "REPEAT" and tex.projection == "FLAT"
                and tex.interpolation == "Linear" and im and im.name == key + ".png"
                and im.source == "FILE" and im.packed_file
                and sha256(im.packed_file.data).hexdigest() == row["sha256"]
                and tuple(im.size) == map_dimensions(key, recipe["resolution"], recipe.get("micro")) and
                im.colorspace_settings.name == ("sRGB" if key == "base_color" else "Non-Color"),
                "packed image or sampler mismatch: " + key)
        if key != "microheight":
            wired(tex.inputs[0], mapping.outputs[0])
        else:
            require(im.is_float and not im.use_half_precision and not getattr(im, "animation_data", None) and
                    im.packed_file.data[24:26] == bytes((16, 0)), "microheight precision or format changed")
        if key in PORTS:
            wired(shader.inputs[PORTS[key]], ends.channel(key) if ends else tex.outputs[0])
        elif key not in active:
            require(not tex.outputs[0].is_linked, "unexpected auxiliary signal")
        w, n = map_dimensions(key, recipe["resolution"], recipe.get("micro"))
        buffer = np.empty((n,w,4), np.float32)
        im.pixels.foreach_get(buffer.reshape(-1))
        require(buffer[...,3].min() == 1., "non-opaque PNG: " + key)
        if key == "base_color":
            require(buffer.max() <= 1.00003, "albedo outside sRGB")
            np.minimum(buffer, 1, out=buffer)
            if not im.is_float:
                linearize_byte_color(buffer[..., :3])
        elif key not in NORMALS:
            for block in range(0, n, 64):
                require(np.max(np.ptp(buffer[block:block+64,:,:3],axis=2)) < 1e-5, "non-gray scalar: " + key)
        reviews[key] = analyze(buffer[...,:3], key)
        if key == "microheight":
            reviews[key]["gpu_half_precision"] = bool(im.use_half_precision)
            reviews[key]["micro"] = recipe["micro"]
        if key == "displacement":
            reviews[key]["gpu_half_precision"] = bool(im.use_half_precision)
            if r.get("full_precision"):
                require(not im.use_half_precision, "displacement GPU precision changed")
        if r and (key in {"normal","detail_normal","displacement"} or
                  ("coat_normal_full" in recipe["maps"] and key in {"coat_normal","coat_normal_full"})):
            split_pixels[key] = buffer[...,0].copy() if key=="displacement" else buffer[...,:3].copy()
        if key in ("height", "displacement"):
            unit = recipe["height" if key == "height" else "relief"]
            reviews[key]["range_m"] = [(float(v)-unit["zero"])*unit["scale_m"]
                                       for v in (buffer[...,0].min(),buffer[...,0].max())]
        reviews[key]["pixel_source"] = "float" if im.is_float else "byte"
        profiles = band_profiles(buffer[...,:3], key, candidates=True)
        reviews[key]["profiles"] = profiles
        reviews[key]["bands"] = {a:p for a,p in profiles.items() if p["rms_ratio"] >= .8}
        if job["preview"]:
            from .preview import edge_crops
            reviews[key]["crops"] = edge_crops(buffer[...,:3], key, proof, reviews[key])
            sheets[key] = channel_sheet(buffer[...,:3], key, proof, job["preview"])
        del buffer
    require(additions == (ends.nodes if ends else set()), "unexpected projection graph")
    require(micro_nodes == (grain.nodes if grain else set()), "unexpected micro graph")
    require(checked_links == set(tree.links), "unexpected extra link")
    check_relief=None
    if r:
        from .relief import reconstruction_stats
        check_relief=reconstruction_stats(split_pixels["displacement"],split_pixels["normal"],
                                          split_pixels["detail_normal"],recipe["size_m"],r["scale_m"])
        if "coat_normal_full" in split_pixels:
            del split_pixels["normal"], split_pixels["detail_normal"]
            check_relief["coat"] = reconstruction_stats(
                split_pixels["displacement"], split_pixels["coat_normal_full"],
                split_pixels["coat_normal"], recipe["size_m"], r["scale_m"])
        split_pixels.clear()
        write(proof/"relief_check.json",check_relief)
    write(proof/"seams.json", reviews)
    summary = triage(reviews, sheets)
    write(proof/"triage.json", summary)
    thumb = mat.preview
    thumbnail = dict(size=list(thumb.image_size), custom=thumb.is_image_custom) if thumb else None
    if thumb and thumb.is_image_custom and min(thumb.image_size):
        from .cycles_png import write_png
        target = proof/"embedded.png"
        pixels = np.asarray(thumb.image_pixels_float[:]).reshape((*reversed(thumb.image_size),4))
        write_png(target, "normal", np.clip(pixels[...,:3],0,1))
        thumbnail.update(path=str(target), sha256=sha(target))
    previews, consumers = render(mat, proof, job["preview"], job["engines"], recipe["size_m"],
                                 recipe=recipe, studio=job.get("studio"))
    pairs = []
    if job.get("compare"):
        from .preview import compare_views
        pairs = compare_views(job["compare"], previews)
    return dict(pairs=pairs, material=mat.name, asset=True, objects_in_library=0, meshes_in_library=0,
                independent_append=True, isolated_library_only=True, packed=True, active_uv=True,
                flagged={k:v["reasons"] for k,v in reviews.items() if v["flagged"]},
                triage=summary, thumbnail=thumbnail, diagnostics=str(proof/"seams.json"), previews=previews, channel_sheets=sheets,
                uv_consumers=consumers, active_maps=sorted(set(recipe["maps"]) & active),
                auxiliary=sorted(set(recipe["maps"]) - active), relief=r, relief_check=check_relief,
                displacement_gpu_half_precision=reviews["displacement"]["gpu_half_precision"] if r else None)


def run(job):
    if job["token"]["mode"] == "tile-produce":
        return _produce(job)
    return _cold(job)
