"""Narrow native profile for the first Surface host.

Use only inside an isolated candidate process. A host exception invalidates
that process's entire unsaved candidate. Neither this module nor Rust saves.
"""
import hashlib
import struct
from types import SimpleNamespace

from . import SCHEMA, apply_request, decode, encode, require_ready

TEXT = "surface_lineage"
CHECK = "surface_lineage_sha256"
ORIGINAL = "surface_lineage_color_base"


def _need(ok, message):
    if not ok:
        raise ValueError(message)


def _sha(blob):
    return hashlib.sha256(blob).hexdigest()


def _f32(value):
    return struct.unpack("<f", struct.pack("<f", value))[0]


def _node(tree, key):
    matches = [n for n in tree.nodes if n.get("surface_key") == key]
    _need(len(matches) == 1, f"unknown or duplicate node {key}")
    return matches[0]


def _paint(mat):
    return _node(_node(mat.node_tree, "stack").node_tree, "paint").node_tree


def _distance(mat):
    return _node(_paint(mat), "bump").inputs["Distance"]


def _pixels(image):
    import numpy as np
    w,h = image.size
    result = np.empty((h,w,4), dtype=np.float32)
    image.pixels.foreach_get(result.ravel())
    return result


def _mask(mat):
    import numpy as np
    pixels = _pixels(mat["surface_mask"])
    _need(np.isfinite(pixels).all(), "nonfinite pixels")
    codes = np.rint(pixels*255).astype(np.uint8)
    _need((codes[:,:,:3] == codes[:,:,0:1]).all(), "expected greyscale coverage")
    return codes


def raster(mat):
    image = mat["surface_mask"]
    _need(image.packed_file and not image.is_dirty, "packed source mask required")
    w,h = image.size
    return dict(width=w, height=h, source_sha256=_sha(image.packed_file.data),
                base_hex=_mask(mat)[:,:,0].tobytes().hex())


def mapping_sha256(obj, slot):
    """Fingerprint the actual target corners, UV, face membership and geometry."""
    mesh = obj.data
    uv = mesh.uv_layers.get("FinishUV")
    _need(uv is not None and len(uv.data) == len(mesh.loops), "missing FinishUV")
    return _sha(encode(dict(object=obj.name, slot=slot, link=obj.material_slots[slot].link,
                            matrix=[list(row) for row in obj.matrix_world],
                            vertices=[list(v.co) for v in mesh.vertices],
                            polygons=[[p.material_index, list(p.vertices)] for p in mesh.polygons],
                            uv=[list(x.uv) for x in uv.data])))


def _ownership(obj, slot):
    import bpy
    from ..host.isolation import check_target
    check_target(obj, slot)
    mat = obj.material_slots[slot].material
    _need(mat and mat.users == 1 and not mat.library and mat.is_editable and not mat.asset_data
          and not mat.override_library and "blender_ai_individual_asset_origin_v1" not in mat,
          "expected one private non-asset material")
    blocks = set()

    def check(block, users=1):
        _need(block and block not in blocks and block.users == users and not block.library
              and not block.override_library and block.is_editable, "shared or linked data")
        blocks.add(block)

    def walk(tree):
        for n in tree.nodes:
            if n.type == "GROUP":
                check(n.node_tree)
                walk(n.node_tree)
            elif n.type == "TEX_IMAGE":
                check(n.image, 2 if n.image == mat.get("surface_mask") else 1)

    walk(mat.node_tree)
    for key in ("surface_edit", TEXT):
        if key in mat:
            check(mat[key])
            _need(isinstance(mat[key], bpy.types.Text) and not mat[key].use_module
                  and not mat[key].filepath, "external or executable text")
    if ORIGINAL in mat:
        check(mat[ORIGINAL])
    # The stock host gives each unpack target its own random directory.
    def norm(raw):
        return raw.replace("\\","/").casefold()

    for image in [b for b in blocks if isinstance(b, bpy.types.Image)]:
        path = norm(image.filepath_raw)
        _need(not image.is_dirty and len(image.packed_files) == 1 and path.startswith("//surface/")
              and ".." not in path and norm(image.packed_files[0].filepath) == path
              and not any(other != image and norm(other.filepath_raw) == path
                          for other in bpy.data.images), "unverified unpack path")
    instance = decode(mat["surface_edit"].as_string())["instance_id"]
    for other in bpy.data.materials:
        if other != mat and "surface_edit" in other:
            _need(decode(other["surface_edit"].as_string())["instance_id"] != instance,
                  "duplicate instance")
    return mat


class _RootView:
    """Read-only comparison against the known root *without* a single extra curve.

    Keep the original baseline on disk. The curve stays connected and is
    reported separately on every reopen; never mark its branch synchronized.
    """
    def __init__(self, mat, curve, before, after):
        self.mat = mat
        t = mat.node_tree
        self.animation_data = mat.animation_data
        original = SimpleNamespace(from_node=before.from_node, from_socket=before.from_socket,
                                   to_node=after.to_node, to_socket=after.to_socket,
                                   is_muted=False, is_valid=True)
        self.node_tree = SimpleNamespace(
            nodes=[n for n in t.nodes if n != curve],
            links=[x for x in t.links if x not in (before, after)] + [original],
            animation_data=t.animation_data)

    def get(self, key, default=None):
        return self.mat.get(key, default)

    def __getitem__(self, key):
        return self.mat[key]


def _observe(mat):
    from .. import host
    tree = mat.node_tree
    unknown = [n for n in tree.nodes if not n.get("surface_key")]
    view, pending = mat, None
    if unknown:
        _need(len(unknown) == 1 and unknown[0].bl_idname == "ShaderNodeFloatCurve",
              "unresolved native node")
        curve = unknown[0]
        incoming = [l for l in tree.links if l.to_node == curve]
        outgoing = [l for l in tree.links if l.from_node == curve]
        _need(len(incoming) == len(outgoing) == 1 and not curve.mute and
              all(x.is_valid and not x.is_muted for x in incoming+outgoing), "curve wiring")
        left, right = incoming[0], outgoing[0]
        _need(left.from_socket == _node(tree, "stack").outputs["Roughness"]
              and left.to_socket == curve.inputs[1] and right.from_socket == curve.outputs[0]
              and right.to_socket == _node(tree, "shader").inputs["Roughness"], "curve scope")
        view = _RootView(mat, curve, left, right)
        pending = dict(branch="roughness", type=curve.bl_idname, factor=curve.inputs[0].default_value,
                       points=[[list(p.location), p.handle_type] for p in curve.mapping.curves[0].points])
    report = host.inspect_material(view)
    _need(not report["issues"], f"native drift: {report['issues']}")
    if pending:
        actual = host.inspect_material(mat)
        pending.update(actual_issues=actual["issues"], direct_routes=actual["routes"])
    return view, report, pending


def _store(mat, data):
    import bpy
    raw = encode(data)
    if TEXT not in mat:
        mat[TEXT] = bpy.data.texts.new("Surface · 关联记录")
        mat[TEXT].use_fake_user = False
    text = mat[TEXT]
    text.clear()
    text.write(raw.decode("utf8"))
    _need(text.as_string().encode("utf8") == raw, "truncated lineage")
    mat[CHECK] = _sha(raw)


def _load(mat):
    raw = mat[TEXT].as_string().encode("utf8")
    _need(_sha(raw) == mat[CHECK], "changed lineage text")
    data = decode(raw)
    _need(data["schema"] == "surface.lineage.carrier.v1", "unknown lineage version")
    return data


def _profile(obj, slot, record, info):
    b = record["binding"]
    _need(b["target"] == obj.name and b["mapping_sha256"] == mapping_sha256(obj,slot),
          "REBIND_REQUIRED: target mapping changed")
    _need(info["instance_id"] == record["instance_id"], "wrong instance")
    coat = record["material"]["local"]
    mask = record["mask"]["local"]
    _need(coat["id"] == "coat" and mask["id"] == "mask.grip"
          and coat["order"] == ["steel","paint","bump","guard","grip.mask"]
          and mask["order"] == ["strength","coverage_scale"], "unsupported native profile")
    _need(b["mask_site"] == "grip.mask" and {k:v["id"] for k,v in b["inputs"].items()} ==
          dict(contact=obj.name+".inner", coverage="grip.coverage", guard="guard"),
          "wrong binding profile")
    fields = coat["items"]
    material_contract = {
        "steel": ("layer","steel","opaque",[]),
        "paint": ("layer","paint","opaque",["steel"]),
        "bump": ("parameter","paint_height","mm",["paint"]),
        "guard": ("anchor","exclusion","bool",[]),
        "grip.mask": ("mask_port","mask.grip","ratio",["guard"]),
    }
    mask_contract = {k:("parameter",k,"ratio",[]) for k in ("strength","coverage_scale")}
    for items, expected in ((fields,material_contract),(mask["items"],mask_contract)):
        _need({k:(v["kind"],v["semantic"],v["unit"],v["depends"]) for k,v in items.items()} == expected,
              "unsupported native field contract")
    _need(mask["inputs"] == {
        "contact":dict(kind="face_set",semantic="contact",unit="bool"),
        "coverage":dict(kind="scalar_field",semantic="coverage",unit="ratio"),
        "guard":dict(kind="anchor",semantic="exclusion",unit="bool"),
    }, "unsupported native input contract")
    _need(fields["steel"]["value"] == {"role":"sC"} and fields["paint"]["value"] == {"role":"pC"}
          and fields["guard"]["value"] is False and fields["grip.mask"]["value"] == 1,
          "only full contact, no exclusion supported")
    strength = _f32(mask["items"]["strength"]["value"])
    distance = _f32(fields["bump"]["value"]/1000.0)
    return strength,distance


def inspect(execute, obj, slot):
    mat = _ownership(obj, slot)
    _, info, pending = _observe(mat)
    data = _load(mat)
    current = require_ready(execute(dict(schema=SCHEMA, op="inspect", record=data["record"])))
    _need(current["record_sha256"] == data["record_sha256"], "record digest mismatch")
    strength, distance = _profile(obj,slot,current["record"],info)
    _need(info["recorded_strength"] == strength and _distance(mat).default_value == distance,
          "record vs native parameters")
    _need(data["editor"] == info["edit_sha256"], "prior host edit outside lineage")
    codes = _mask(mat)
    _need(_sha(codes.tobytes()) == data["rgba_sha256"] and
          codes[:,:,0].tobytes().hex() == current["effective"]["paint"]["coverage_hex"],
          "mask readback mismatch")
    if current["record"]["layers"]:
        _need(_sha(mat[ORIGINAL].packed_file.data) == data["original_color"], "original color changed")
        _check_patch(mat, current["record"]["layers"])
    current.update(native=info, unresolved=pending, rgba_sha256=data["rgba_sha256"])
    return current


def _save_record(mat, result, info):
    _store(mat, dict(schema="surface.lineage.carrier.v1", record=result["record"],
                     record_sha256=result["record_sha256"], editor=info["edit_sha256"],
                     rgba_sha256=_sha(_mask(mat).tobytes()),
                     original_color=_sha(mat[ORIGINAL].packed_file.data) if ORIGINAL in mat else None))


def attach(execute, obj, slot, request):
    """Install a fresh record on a matching verified B1 clone, once only."""
    mat = _ownership(obj,slot)
    _need(TEXT not in mat and CHECK not in mat and ORIGINAL not in mat and request["op"] == "bind",
          "occupied or invalid site")
    _, info, pending = _observe(mat)
    _need(not pending and not info["strength_changed"] and request["raster"] == raster(mat),
          "native source mismatch")
    result = require_ready(execute(request))
    strength,distance = _profile(obj,slot,result["record"],info)
    _need(info["strength"] == strength and _distance(mat).default_value == distance
          and result["effective"]["paint"]["coverage_hex"] == request["raster"]["base_hex"],
          "fresh record does not describe native graph")
    _save_record(mat,result,info)
    return inspect(execute,obj,slot)

def _rect(mat, layers):
    import numpy as np
    _need(len(layers) == 1 and layers[0]["after"] == "paint"
          and layers[0]["item"]["semantic"] == "base_color_patch"
          and layers[0]["item"]["unit"] == "opaque" and layers[0]["item"]["depends"] == ["paint"]
          and set(layers[0]["item"]["value"]) == {"rect","linear_rgb"}, "unsupported private layer")
    value = layers[0]["item"]["value"]
    x,y,u,v = value["rect"]
    color = value["linear_rgb"]
    w,h = mat["surface_mask"].size
    _need(all(type(i) is int for i in (x,y,u,v)) and 0 <= x < u <= w and 0 <= y < v <= h
          and len(color) == 3 and all(type(i) in (float,int) and 0 <= i <= 1 for i in color),
          "invalid private patch")
    return np.s_[y:v,x:u,:3], color


def _check_patch(mat, layers):
    import numpy as np
    region,color = _rect(mat,layers)
    current = _pixels(_node(_paint(mat),"pC").image)
    _need(np.max(np.abs(current[region]-color)) <= 0.005, "patch color mismatch")
    base = _pixels(mat[ORIGINAL])
    current[region] = base[region]
    _need(np.max(np.abs(current-base)) < 0.00001, "patch changed other texels")


def _add_patch(mat, layers):
    from .. import host
    from ..host._inspect import evidence
    region,color = _rect(mat,layers)
    node = _node(_paint(mat),"pC")
    mat[ORIGINAL] = node.image
    node.image = node.image.copy()
    pixels = _pixels(node.image)
    pixels[region] = color
    node.image.pixels.foreach_set(pixels.ravel())
    node.image.update()
    node.image.pack()
    host._portable(node.image)
    _check_patch(mat,layers)
    actual = evidence(mat)
    _need(not actual["issues"], "color packing failed")
    recipe = decode(mat["surface_edit"].as_string())
    recipe["pixels_sha256"] = actual["pixels_sha256"]
    recipe["images"]["pC"]["sha256"] = actual["images"]["pC"]["sha256"]
    recipe["revision"] += 1
    host._store(mat,recipe)


def apply(execute, obj, slot, request, *, adopt=None):
    """Recheck the frozen parent before any writes. Return conflicts unchanged.

    adopt is a separate explicit observed float and must be the only edit.
    No persistence on exception: abandon this private worker's candidate.
    """
    from .. import host
    from ..host._inspect import evidence
    current = inspect(execute,obj,slot)
    mat = obj.material_slots[slot].material
    info = current["native"]
    _need(request["op"] == "apply" and request["expected_sha256"] == current["record_sha256"]
          and encode(request["record"]) == encode(current["record"]), "stale native parent")
    if adopt is not None:
        _need(type(adopt) in (float,int) and info["strength_changed"] and _f32(adopt) == info["strength"]
              and not request.get("upgrades") and request["edits"] ==
              [dict(op="pin",site="mask",id="strength",value=adopt,origin="observed_native")],
              "adoption must match one observed public edit")
    else:
        _need(not info["strength_changed"], "explicit adoption required")
    result = execute(request)
    if result["state"] == "blocked" or not result["changed"]:
        return result
    r,old = result["record"], current["record"]
    strength,distance = _profile(obj,slot,r,info)
    _need(r["binding"] == old["binding"], "target changes require a verified geometry adapter")
    if current["unresolved"] and adopt is None:
        _need(r["mask"] == old["mask"] and r["events"] == old["events"] and r["layers"] == old["layers"],
              "unresolved roughness branch")
    if r["layers"] != old["layers"]:
        _rect(mat,r["layers"])
        _need(not old["layers"], "cannot replace an existing private patch")
    paint = result["effective"]["paint"]
    before = _mask(mat)
    import numpy as np
    desired = np.frombuffer(bytes.fromhex(paint["coverage_hex"]), dtype=np.uint8).reshape(before.shape[:2])
    ys,xs = np.where(desired != before[:,:,0])
    _need(len(xs) <= 4096, "B1 host accepts at most 4096 changed texels")
    if adopt is not None:
        _need(strength == info["strength"], "wrong observed value")
        recipe = decode(mat["surface_edit"].as_string())
        recipe["strength"] = strength
        recipe["revision"] += 1
        host._store(mat,recipe)
    elif strength != info["strength"]:
        host.set_strength(mat,strength)
    if len(xs):
        host.patch_mask(mat,[dict(x=int(x),y=int(y),value=int(desired[y,x])/255)
                             for x,y in zip(xs,ys,strict=True)])
    if r["layers"] != old["layers"]:
        _add_patch(mat,r["layers"])
    if distance != _distance(mat).default_value:
        view,_,_ = _observe(mat)
        _distance(mat).default_value = distance
        graph = evidence(view)
        _need(not graph["issues"], "invalid graph after bump edit")
        recipe = decode(mat["surface_edit"].as_string())
        recipe["structure_sha256"] = graph["structure_sha256"]
        recipe["revision"] += 1
        host._store(mat,recipe)
    _, updated, pending = _observe(mat)
    _need(pending == current["unresolved"] and not updated["strength_changed"],
          "unresolved branch changed")
    before[:,:,:3] = desired[:,:,None]
    _need(np.array_equal(before,_mask(mat)), "unexpected RGBA change")
    _save_record(mat,result,updated)
    verified = inspect(execute,obj,slot)
    _need(verified["record_sha256"] == result["record_sha256"], "installed state mismatch")
    return result


def source_receipt(execute, obj, slot):
    """Pin one local candidate's author identity and observed native content.

    An external catalog/plan must freeze the first trusted receipt separately.
    No library registration, placement or origin-marker changes are performed.
    """
    mat = _ownership(obj,slot)
    _,info,pending = _observe(mat)
    _need(not pending and not info["strength_changed"], "unresolved source")
    lineage = inspect(execute,obj,slot)["record_sha256"] if TEXT in mat else None
    _need((CHECK in mat) == (TEXT in mat) and (ORIGINAL not in mat or lineage),
          "incomplete lineage carrier")
    buffers = {}

    def walk(tree):
        for n in tree.nodes:
            if n.type == "GROUP":
                walk(n.node_tree)
            elif n.type == "TEX_IMAGE":
                buffers[n.image["surface_image"]] = _sha(_pixels(n.image).tobytes())

    walk(mat.node_tree)
    if ORIGINAL in mat:
        buffers["base.color"] = _sha(_pixels(mat[ORIGINAL]).tobytes())
    return dict(instance_id=info["instance_id"],revision=info["revision"],
                content_sha256=_sha(encode(info)),pixels_sha256=_sha(encode(buffers)),
                lineage_sha256=lineage,mapping_sha256=mapping_sha256(obj,slot))


def verify_source(execute, obj, slot, expected):
    _need(source_receipt(execute,obj,slot) == expected, "source receipt changed")


def clone(execute, source, target, slot, name, instance_id, binding, verified, *, expected_source):
    """Deep private reuse, requiring caller-supplied correspondence for the new target."""
    import bpy
    from .. import host
    from ..host.isolation import check_target
    check_target(target,slot)
    verify_source(execute,source,slot,expected_source)
    _need(not target.material_slots[slot].material and name not in bpy.data.materials, "occupied target")
    current = inspect(execute,source,slot)
    _need(not current["unresolved"] and not current["native"]["strength_changed"], "resolve before reuse")
    _need(binding["target"] == target.name and binding["mapping_sha256"] == mapping_sha256(target,slot),
          "target mapping mismatch")
    fork = require_ready(execute(dict(schema=SCHEMA, op="fork", record=current["record"],
                                     expected_sha256=current["record_sha256"],instance_id=instance_id)))
    result = require_ready(execute(apply_request(fork,edits=[
        dict(op="rebind", binding=binding, verified=verified)])))
    original = source.material_slots[slot].material
    mat = host.clone_independent(original,name,instance_id)
    if ORIGINAL in original:
        mat[ORIGINAL] = original[ORIGINAL].copy()
        host._portable(mat[ORIGINAL])
    target.material_slots[slot].material = mat
    _,info,_ = _observe(mat)
    _profile(target,slot,result["record"],info)
    _save_record(mat,result,info)
    return inspect(execute,target,slot)


def install(execute, source, target, slot, name, request, *, expected_source):
    """Install a generic candidate on a new independent clone of a verified B1 substrate."""
    import bpy
    from .. import host
    from ..host.isolation import check_target
    check_target(target,slot)
    _need(not target.material_slots[slot].material and name not in bpy.data.materials, "occupied target")
    verify_source(execute,source,slot,expected_source)
    original = source.material_slots[slot].material
    _need(TEXT not in original and request["op"] == "bind", "use clone for authored lineage")
    _need(request["raster"] == raster(original), "wrong original raster")
    result = require_ready(execute(request))
    _need(result["record"]["instance_id"] == request["instance_id"], "wrong new instance")
    info = host.inspect_material(original)
    values = _profile(target,slot,result["record"],dict(info,instance_id=request["instance_id"]))
    _need(values == (info["strength"],_distance(original).default_value) and
          result["effective"]["paint"]["coverage_hex"] == request["raster"]["base_hex"],
          "candidate does not describe the source material")
    mat = host.clone_independent(original,name,request["instance_id"])
    target.material_slots[slot].material = mat
    return attach(execute,target,slot,request)
