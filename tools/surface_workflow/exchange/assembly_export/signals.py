"""Read stock Principled sockets and bake a full mesh with one writable material."""
import time

import bpy
import numpy as np

from ... import studio
from . import SHEEN
from ..assembly_receive.contract import SRGB_WHITE, white_endpoint
from ..common import check, sha, PORTS, PROFILE

PORT = {**PORTS, "coat_weight":"Coat Weight", "coat_roughness":"Coat Roughness", "ior":"IOR", **SHEEN}
REQUIRED = ("base_color","roughness","metallic")
COLOR = {"base_color","sheen_tint"}


def _value(pin):
    v = pin.default_value
    return v if isinstance(v,(float,int,str)) else tuple(v)


def _shader(tree):
    check(tree and not tree.animation_data, "STATIC_NODE_TREE_REQUIRED")
    outputs = [n for n in tree.nodes if n.type=="OUTPUT_MATERIAL"]
    check(len(outputs)==1 and outputs[0].target=="ALL" and outputs[0].is_active_output,
          "SINGLE_MATERIAL_OUTPUT_REQUIRED")
    output = outputs[0]
    check(all(not k.is_linked for k in output.inputs if k.name!="Surface"), "VOLUME_OR_DISPLACEMENT")
    links = output.inputs["Surface"].links
    check(len(links)==1 and links[0].from_node.type=="BSDF_PRINCIPLED", "DIRECT_PRINCIPLED_REQUIRED")
    shader = links[0].from_node
    check(shader.distribution=="MULTI_GGX" and not shader.mute and not output.mute, "SHADER_MODEL")
    return output,shader


def _stock(tree, shader, uv):
    # No metadata: support only inspectable direct sources. Do not infer AO
    # from unrelated channels, names, packed RGB components or custom groups.
    allowed = {"OUTPUT_MATERIAL","BSDF_PRINCIPLED","RGB","VALUE","UVMAP","TEX_IMAGE",
               "NORMAL_MAP","BUMP","SEPARATE_COLOR","TEX_CHECKER"}
    check(all(n.type in allowed and not n.mute for n in tree.nodes)
          and all(l.is_valid and not l.is_muted for l in tree.links), "UNSUPPORTED_STOCK_GRAPH")
    for n in tree.nodes:
        if n.type=="UVMAP":
            check(n.uv_map==uv and not n.from_instancer, "AUTHOR_UV_MISMATCH")
        if n.type in ("TEX_IMAGE","TEX_CHECKER"):
            links = n.inputs["Vector"].links
            check(len(links)==1 and links[0].from_node.type=="UVMAP", "EXPLICIT_UV_REQUIRED")
        if n.type=="TEX_IMAGE":
            im = n.image
            check(n.projection=="FLAT" and im and im.source=="FILE" and im.packed_file
                  and len(im.packed_files)==1 and min(im.size)>0 and im.has_data
                  and not getattr(im,"animation_data",None) and not im.is_dirty
                  and im.colorspace_settings.name in ("Non-Color","sRGB"), "PACKED_TEXTURE_REQUIRED")
        if n.type=="NORMAL_MAP":
            check(n.uv_map==uv and n.space=="TANGENT" and n.convention=="OPENGL", "NORMAL_BASIS")
            links = n.inputs["Color"].links
            check(not links or links[0].from_node.type=="RGB" or
                  (links[0].from_node.type=="TEX_IMAGE" and
                   links[0].from_node.image.colorspace_settings.name=="Non-Color"), "NORMAL_SOURCE")
    normal = shader.inputs["Normal"].links
    check(not normal or normal[0].from_node.type in ("NORMAL_MAP","BUMP"), "NORMAL_ROUTE")


def _unit(value, role):
    values = value if isinstance(value,tuple) else (value,)
    check(all(0 <= x <= 1 for x in values) and (len(values)==1 or values[3]==1),
          "SHEEN_RANGE " + role)


def _stock_sheen(signal, role):
    """Only unambiguous stock routes. In particular, no alpha or implicit tint conversion."""
    color = role=="sheen_tint"
    node = signal.node
    split = node.type=="SEPARATE_COLOR"
    if split:
        check(not color and node.mode=="RGB" and signal in node.outputs[:3] and node.inputs[0].is_linked,
              "SHEEN_SPLIT " + role)
        signal = node.inputs[0].links[0].from_socket
        node = signal.node
    if node.type=="TEX_IMAGE":
        im = node.image
        check(signal==node.outputs["Color"] and im.colorspace_settings.name==(
              "sRGB" if color else "Non-Color"), "SHEEN_TEXTURE_COLORSPACE_OR_ROUTE " + role)
        check(max(im.size)<=4096 and im.channels==4, "SHEEN_TEXTURE_SIZE")
        pixels = np.empty(len(im.pixels), dtype=np.float32)
        im.pixels.foreach_get(pixels)
        rgb = pixels.reshape(-1,4)[:,:3]
        check(np.isfinite(rgb).all() and rgb.min()>=0, "SHEEN_RANGE " + role)
        if color:
            white_endpoint(im,pixels,bpy.data.images)
        else:
            check(rgb.max()<=1, "SHEEN_RANGE " + role)
        if not color and not split:
            check(np.array_equal(rgb[:,0],rgb[:,1]) and np.array_equal(rgb[:,1],rgb[:,2]),
                  "SHEEN_EXPLICIT_COMPONENT " + role)
        return
    check(not split and signal.type==("RGBA" if color else "VALUE"), "SHEEN_TYPE " + role)
    if node.type=="TEX_CHECKER":
        check(all(not p.is_linked for p in list(node.inputs)[1:]), "SHEEN_CHECKER_ROUTE")
        if color:
            for pin in node.inputs[1:3]:
                _unit(_value(pin),role)
        return
    check(node.type==("RGB" if color else "VALUE"), "SHEEN_ROUTE " + role)
    _unit(_value(signal),role)


def _sheen_inputs(shader, group):
    sources = {}
    for role, label in SHEEN.items():
        pin = shader.inputs[label]
        check(pin.type==("RGBA" if role=="sheen_tint" else "VALUE"), "SHEEN_SOCKET " + role)
        if not pin.is_linked:
            _unit(_value(pin),role)
            sources[role] = dict(value=_value(pin))
            continue
        signal = pin.links[0].from_socket
        if group:
            check(signal==group.outputs.get(label) and signal.type==pin.type, "SHEEN_ROUTE " + role)
        else:
            _stock_sheen(signal,role)
        sources[role] = dict(node=signal.node.name, socket=signal.identifier)
    return sources


def _white_source(shader):
    # For a typed stack only image-backed tint pins can contribute an
    # out-of-unit value. Constants/checker endpoints are bounded by Rust.
    links = shader.inputs["Sheen Tint"].links
    if not links:
        return False
    src = links[0].from_node
    nodes = [src]
    if src.type=="GROUP":
        nodes = [n.inputs[1].links[0].from_node for n in src.node_tree.nodes
                 if n.get("sl_key","").startswith("port:") and n["sl_key"].endswith(".sheen_tint")]
    for n in nodes:
        if n.type=="TEX_IMAGE" and n.image.is_float:
            rgba = np.empty(len(n.image.pixels),dtype=np.float32)
            n.image.pixels.foreach_get(rgba)
            if white_endpoint(n.image,rgba,bpy.data.images):
                return True
    return False


def inspect(t):
    obj = bpy.context.scene.objects[t["object"]]
    mat = obj.material_slots[t["slot"]].material
    check(not mat.animation_data and not mat.library, "STATIC_MATERIAL_REQUIRED")
    tree = mat.node_tree
    _, shader = _shader(tree)
    facts = dict(material=mat.name, material_users=mat.users, mesh_users=obj.data.users,
                 slots=[s.name for s in obj.material_slots], mode="stock", warnings=[])
    layered = any(k in mat for k in (studio.EDIT,studio.HASH,"surface_layers_edit","surface_layers_state"))
    procedural = "surface_procedural_edit" in mat or "surface_procedural_sha256" in mat
    if procedural:
        from ...procedural.record import assembly_info
        facts.update(assembly_info(obj, t["slot"], t["uv"]))
        group = next(n for n in tree.nodes if n.get("sl_key")=="stack")
    elif layered:
        check((studio.EDIT in mat)==(studio.HASH in mat), "INCOMPLETE_STUDIO_RECORD")
        info = studio.inspect(mat,obj,t["slot"])
        check(not info["issues"] and not info["changes"], "NATIVE_INSPECTION " + str(info["issues"] or info["changes"]))
        check(info["sampling"]["uv"]==info["observed"]["uv"]==t["uv"], "AUTHOR_UV_MISMATCH")
        if studio.EDIT in mat:
            check(info["geometry_checked"], "UNBOUND_STUDIO_GEOMETRY")
        check(all(v["packed"] for v in info["images"].values()), "PACKED_TEXTURE_REQUIRED")
        group = next(n for n in tree.nodes if n.get("sl_key")=="stack")
        facts.update(mode="studio" if studio.EDIT in mat else "layers", group_users=group.node_tree.users,
                     structure=info["structure_sha256"], pixels=info["pixels_sha256"],
                     instance=info["instance_id"], height=info["observed"].get("height"),
                     local_origin=bool(info.get("local_origin")))
        if info.get("face_gate"):
            facts["warnings"].append("FACE_GATE_FLATTENED_LINEAR_FILTER")
    else:
        check(not any(str(k).startswith("surface_") for k in mat.keys()), "UNKNOWN_MATERIAL_RECORD")
        _stock(tree,shader,t["uv"])
    defaults = bpy.data.materials.new("Assembly.Defaults")
    try:
        for prop in ("use_backface_culling","use_backface_culling_shadow","surface_render_method",
                     "use_transparency_overlap","displacement_method"):
            check(getattr(mat,prop,None)==getattr(defaults,prop,None), "UNSUPPORTED_MATERIAL "+prop)
        default = next(n for n in defaults.node_tree.nodes if n.type=="BSDF_PRINCIPLED")
        channels = list(REQUIRED)
        changed = [s.name for s,d in zip(shader.inputs,default.inputs,strict=True)
                   if s.is_linked or _value(s)!=_value(d)]
        bad = [name for name in changed if name not in PORT.values()]
        check(not bad, "UNSUPPORTED_PRINCIPLED " + ", ".join(bad))
        if "Normal" in changed:
            check(shader.inputs["Normal"].is_linked, "NORMAL_MUST_BE_LINKED")
            channels.append("normal")
        if (layered or procedural) and group.outputs.get("AO"):
            check(not group.outputs["AO"].is_linked, "AO_MUST_BE_SEPARATE")
            channels.append("ao")
        for role in ("coat_weight","coat_roughness","ior"):
            if PORT[role] in changed:
                channels.append(role)
        if any(label in changed for label in SHEEN.values()):
            facts["sheen_inputs"] = _sheen_inputs(shader,group if (layered or procedural) else None)
            channels.extend(SHEEN)
        for role in channels:
            if role in ("normal","ao"):
                continue
            pin = shader.inputs[PORT[role]]
            if pin.is_linked:
                link = pin.links[0]
                check(link.from_socket.type in ("VALUE","RGBA"),"EXPLICIT_CHANNEL_REQUIRED " + role)
                if role not in COLOR and link.from_node.type=="TEX_IMAGE":
                    check(link.from_node.image.colorspace_settings.name=="Non-Color",
                          "DATA_TEXTURE_COLORSPACE " + role)
        # Pair inspection supplies the public manifest, export supplies a request.
        maps = t.get("maps", {})
        if t.get("height_mode") == "separate" or "height" in maps:
            from .bump import trace
            check(facts["mode"] in ("layers","studio") and facts.get("height")
                  and "normal" in channels, "SEPARATE_REQUIRES_MANAGED_BUMP")
            attrs, _, _ = trace(tree,t["uv"])
            if maps:
                check(all(all(maps[k].get(name)==v for name,v in row.items())
                          for k,row in attrs.items()), "BUMP_METADATA_MISMATCH")
            facts["bump"] = attrs
            channels.append("height")
        elif facts.get("height") or any(node.type=="BUMP" for node in tree.nodes):
            facts["warnings"].append("BUMP_FLATTENED_LINEAR_FILTER_HIGHLIGHT_RISK")
        facts["channels"] = channels
    finally:
        bpy.data.materials.remove(defaults)
    return facts


def _tangent(tree, shader, uv):
    # Cycles NORMAL averages closure normals (coat included) and can use the
    # active render UV for its basis despite uv_layer changing pixel placement.
    # Project the actual Normal input, including bump, in the requested Mikk
    # frame. Only positive UV orientation and handedness are accepted.
    def op(kind,a,b=None):
        node = tree.nodes.new("ShaderNodeVectorMath")
        node.operation = kind
        tree.links.new(a,node.inputs[0])
        if b is not None:
            tree.links.new(b,node.inputs[1])
        return node.outputs["Value" if kind=="DOT_PRODUCT" else "Vector"]
    normal = op("NORMALIZE",shader.inputs["Normal"].links[0].from_socket)
    geo = tree.nodes.new("ShaderNodeNewGeometry")
    tangent = tree.nodes.new("ShaderNodeTangent")
    tangent.direction_type = "UV_MAP"
    tangent.uv_map = uv
    z = op("NORMALIZE",geo.outputs["Normal"])
    y = op("NORMALIZE",op("CROSS_PRODUCT",z,tangent.outputs["Tangent"]))
    x = op("CROSS_PRODUCT",y,z)
    components = tree.nodes.new("ShaderNodeCombineXYZ")
    for axis, vector in enumerate((x,y,z)):
        tree.links.new(op("DOT_PRODUCT",normal,vector),components.inputs[axis])
    remap = tree.nodes.new("ShaderNodeVectorMath")
    remap.operation = "MULTIPLY_ADD"
    tree.links.new(components.outputs[0],remap.inputs[0])
    remap.inputs[1].default_value = remap.inputs[2].default_value = (0.5,0.5,0.5)
    return remap.outputs[0]


def _emit(tree, shader, role, uv):
    node = tree.nodes.new("ShaderNodeEmission")
    pin = node.inputs["Color"]
    if role=="coverage":
        pin.default_value = (1,1,1,1)
    elif role=="normal":
        tree.links.new(_tangent(tree,shader,uv),pin)
    elif role=="ao":
        group = next(n for n in tree.nodes if n.get("sl_key")=="stack")
        tree.links.new(group.outputs["AO"],pin)
    else:
        src = shader.inputs[PORT[role]]
        if src.is_linked:
            signal = src.links[0].from_socket
            if signal.type=="RGBA" and role not in COLOR:
                # Preserve Blender's color -> value luminance conversion; the
                # PNG scalar encoder takes R, not the original color's red.
                cast = tree.nodes.new("ShaderNodeMath")
                cast.operation = "MULTIPLY"
                cast.inputs[1].default_value = 1
                tree.links.new(signal,cast.inputs[0])
                signal = cast.outputs[0]
            tree.links.new(signal,pin)
        else:
            value = _value(src)
            pin.default_value = value if isinstance(value,tuple) else (value,value,value,1)
    return node


def _identity_normal(tree, n, uv, root):
    # Only a validated Layers graph, one slot, no bump/mix, identical grid.
    # Avoid an extra raster sample (especially costly on narrow UV borders).
    def source(pin):
        return pin.links[0].from_node if pin.is_linked else None
    _,shader = _shader(tree)
    group = source(shader.inputs["Normal"])
    if not group or group.type!="GROUP" or group.get("sl_key")!="stack":
        return
    nodes = {node.get("sl_key"):node for node in group.node_tree.nodes}
    normal = source(nodes["out"].inputs["Normal"])
    if not (normal and normal.type=="NORMAL_MAP" and normal.uv_map==uv
            and not normal.inputs["Strength"].is_linked and normal.inputs["Strength"].default_value==1):
        return
    color = source(normal.inputs["Color"])
    if not (color and color.type=="MIX_RGB" and color.blend_type=="MIX"
            and not color.inputs[0].is_linked and color.inputs[0].default_value==0):
        return
    tex = source(color.inputs[1])
    if not (tex and tex.type=="TEX_IMAGE" and tuple(tex.image.size)==(n,n)
            and tex.image.colorspace_settings.name=="Non-Color" and tex.image.is_float
            and tex.interpolation=="Linear" and tex.extension=="EXTEND" and tex.projection=="FLAT"
            and source(tex.inputs["Vector"])==nodes["uv"] and not nodes["uv"].from_instancer):
        return
    start = time.monotonic()
    pixels = np.empty(n*n*4,dtype="<f4")
    tex.image.pixels.foreach_get(pixels)
    pixels = pixels.reshape(-1,4)
    vectors = pixels[:,:3]*2-1
    lengths = np.linalg.norm(vectors,axis=1)
    if not (np.isfinite(pixels).all() and lengths.min()>=0.9 and lengths.max()<=1.1
            and vectors[:,2].min()>=0):
        return
    pixels[:,:3] = 0.5+0.5*vectors/lengths[:,None]
    pixels[:,3] = 1
    with (root/"normal.f32").open("xb") as stream:
        pixels.tofile(stream)
    return dict(pass_type="DIRECT_UNIT_TANGENT",socket="Normal",basis_uv=uv,
                sha256=sha(root/"normal.f32"),valid_pixels=n*n,
                input_unit_error=float(abs(lengths-1).max()),wall_s=round(time.monotonic()-start,4))


def _pass(uv, tree, key, n, root, mask):
    start = time.monotonic()
    output,shader = _shader(tree)
    normal = key=="normal"
    target = tree.nodes.new("ShaderNodeTexImage")
    image = bpy.data.images.new("Assembly."+key,width=n,height=n,alpha=True,float_buffer=True,is_data=True)
    image.colorspace_settings.name = "Non-Color"
    target.image = image
    emitter = None
    try:
        emitter = _emit(tree,shader,key,uv)
        tree.links.new(emitter.outputs[0],output.inputs["Surface"])
        for node in tree.nodes:
            node.select = node==target
        tree.nodes.active = target
        mode = "EMIT"
        result = bpy.ops.object.bake(type=mode, target="IMAGE_TEXTURES",
                 save_mode="INTERNAL",use_clear=True,margin=0 if key=="coverage" else PROFILE["margin_px"],
                 margin_type=PROFILE["margin_type"],use_selected_to_active=False,uv_layer=uv)
        check("FINISHED" in result and image.is_dirty, "BAKE_FAILED " + key)
        pixels = np.empty(n*n*4, dtype="<f4")
        image.pixels.foreach_get(pixels)
        pixels = pixels.reshape(-1,4)
        check(np.isfinite(pixels).all(), "NON_FINITE_PASS " + key)
        if key=="coverage":
            return pixels[:,0] > 0.5
        valid = pixels[:,3] > 0.5
        check(valid[mask].all(), "INCOMPLETE_BAKE " + key)
        extras = {}
        # A legal full-scale sRGB texel can bleed the measured endpoint into
        # interpolated samples. Canonicalize only after independent raw proof.
        if key=="sheen_tint" and pixels[:,:3].max()>1.000001:
            rgb = pixels[:,:3]
            check(rgb.max()<=SRGB_WHITE+1e-6 and _white_source(shader), "SHEEN_RANGE " + key)
            extras.update(full_scale_peak=float(rgb.max()), full_scale_components=int((rgb>1).sum()))
            np.minimum(rgb,1,out=rgb)
        if key in SHEEN:
            rgb = pixels[valid,:3]
            check(rgb.min()>=-1e-6 and rgb.max()<=1.000001, "SHEEN_RANGE " + key)
            if key!="sheen_tint":
                check(np.max(np.ptp(rgb,axis=1))<=1e-6, "NON_GRAY_SHEEN " + key)
            extras["covered_linear_range"] = [pixels[mask,:3].min(axis=0).tolist(),
                                               pixels[mask,:3].max(axis=0).tolist()]
        if normal:
            # Cycles EXTEND averages padding vectors (even opposite slopes).
            # Normalize ONLY outside the independently baked face mask. Rust
            # checks every covered sample with the unchanged 0.005 threshold.
            extras["basis_uv"] = uv
            pixels[~valid,:3] = (0.5,0.5,1)
            margin = pixels[~mask,:3]*2-1
            if len(margin):
                lengths = np.linalg.norm(margin,axis=1)
                check(lengths.min()>1e-6 and lengths.max()<=1.005, "INVALID_NORMAL_PADDING")
                extras["padding_length_error"] = float(np.max(abs(lengths-1)))
                pixels[~mask,:3] = 0.5+0.5*margin/lengths[:,None]
        elif key=="ior":
            values = pixels[valid,0]
            check(values.min()>=1-1e-6 and values.max()<=4+1e-6, "IOR_OUT_OF_RANGE")
            pixels[valid,:3] = (pixels[valid,:3]-1)/3
            pixels[~valid,:3] = 1/6
        path = root/(key+".f32")
        with path.open("xb") as f:
            pixels.tofile(f)
        return dict(pass_type=mode, socket=PORT[key], sha256=sha(path), valid_pixels=int(valid.sum()),
                    wall_s=round(time.monotonic()-start,4), **extras)
    finally:
        if emitter:
            tree.nodes.remove(emitter)
            tree.links.new(shader.outputs[0],output.inputs["Surface"])
        tree.nodes.remove(target)
        bpy.data.images.remove(image)


def bake(src, target, facts, size, root):
    root.mkdir()
    scene = bpy.data.scenes.new("Assembly.Work")
    original = bpy.context.window.scene
    index, uv = target["slot"], target["uv"]
    world = src.matrix_world.copy()
    obj = src.copy()
    obj.data = src.data.copy()
    obj.parent = None
    obj.matrix_world = world
    material = src.material_slots[index].material.copy()
    empty = bpy.data.materials.new("Assembly.Unselected")
    for i in range(len(obj.data.materials)):
        # No image node in other slots. No remeshing, face deletion or UV edits.
        obj.data.materials[i] = material if i==index else empty
    scene.collection.objects.link(obj)
    mesh = obj.data
    try:
        bpy.context.window.scene = scene
        scene.render.engine = "CYCLES"
        scene.render.threads_mode, scene.render.threads = "FIXED",2
        scene.cycles.device, scene.cycles.samples = "CPU",1
        scene.cycles.use_denoising = scene.cycles.use_adaptive_sampling = False
        scene.cycles.seed = 13
        obj.hide_viewport = obj.hide_select = False
        obj.select_set(True)
        bpy.context.view_layer.objects.active = obj
        bpy.context.view_layer.update()
        check(np.allclose(obj.matrix_world,world,rtol=0,atol=1e-6), "BAKE_TRANSFORM")
        def run(key, mask=None):
            if key=="normal" and len(obj.material_slots)==1 and facts["mode"]!="stock":
                direct = _identity_normal(material.node_tree,size,uv,root)
                if direct:
                    return direct
            return _pass(uv,material.node_tree,key,size,root,mask)
        mask = run("coverage")
        check(mask.any(), "NO_COVERAGE")
        with (root/"coverage.bits").open("xb") as stream:
            np.packbits(mask).tofile(stream)
        direct = {}
        if facts.get("bump"):
            from .bump import extract
            direct = extract(material.node_tree,uv,facts["bump"],root)
        facts.update(covered=int(mask.sum()), mask_sha256=sha(root/"coverage.bits"),
                     passes={key:direct[key] if key in direct else run(key,mask) for key in facts["channels"]})
    finally:
        bpy.context.window.scene = original
        bpy.data.objects.remove(obj,do_unlink=True)
        bpy.data.meshes.remove(mesh)
        bpy.data.materials.remove(material)
        bpy.data.materials.remove(empty)
        bpy.data.scenes.remove(scene)
