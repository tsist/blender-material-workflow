"""Pure native RNA checks shared by the read-only extension and the CLI."""
import hashlib
import json
import re
import struct
import bpy
from ..layers._audit import Graph, _value, _animated, digest, dump


def require(ok, message):
    if not ok:
        raise ValueError(message)


EDIT = "surface_procedural_edit"
HASH = "surface_procedural_sha256"
SCHEMA = "surface.procedural.native.v1"


def f32(v):
    require(type(v) in (float, int) and 0 <= v <= 1, "unit scalar expected")
    return struct.unpack("f", struct.pack("f", v))[0]


def native(mat, recipe):
    issues = []
    require(mat and not mat.library and not mat.animation_data and not mat.asset_data
            and not mat.use_fake_user and mat.is_editable, "private local material required")
    root = Graph(mat.node_tree, issues, "material")
    stack = root.nodes["stack"]
    tree = stack.node_tree
    group = Graph(tree, issues, "program")
    require(not issues and tree.users == 1, "invalid or shared graph: " + str(issues))
    require(root.nodes["output"].is_active_output and group.nodes["out"].is_active_output,
            "inactive output")
    iface = [[s.identifier, s.name, s.in_out, s.socket_type,
              *[_value(getattr(s, k, None)) for k in ("min_value","max_value","default_value")]]
             for s in tree.interface.items_tree if s.item_type == "SOCKET"]
    controls = {}
    for layer in recipe["layers"]:
        if layer["kind"] not in ("base", "final_weight"):
            socket = stack.inputs[layer["id"]]
            require(not socket.is_linked and socket.enabled, "invalid control")
            controls[layer["id"]] = f32(socket.default_value)
    extra = {}
    for key, n in group.nodes.items():
        if n.type == "TEX_COORD":
            require(n.object is None and not n.from_instancer, "coordinate owner changed")
        if n.type == "TEX_NOISE":
            extra[key] = [n.noise_dimensions, n.normalize, n.noise_type]
    images = {}
    for row in recipe["images"]:
        k = row["id"]
        tex = group.nodes["tex:" + k]
        im = tex.image
        require(im and not im.library and not _animated(im) and im.users == 1 and
                not im.is_dirty and im.source == "FILE" and im.get("sl_image") == k
                and im.packed_file and len(im.packed_files) == 1 and im.alpha_mode == "CHANNEL_PACKED"
                and im.colorspace_settings.name == row["role"] and list(im.size) == row["size_px"]
                and im.has_data and re.fullmatch(r"//layers/[a-f0-9]{32}/source\.png",
                                                  im.filepath_raw.replace("\\","/"))
                and im.packed_files[0].filepath.replace("\\","/") == im.filepath_raw.replace("\\","/"),
                "image changed: " + k)
        raw = im.packed_file.data
        require(hashlib.sha256(raw).hexdigest() == row["sha256"] and raw[24] == row["bits"],
                "packed PNG changed: " + k)
        images[k] = dict(sha256=row["sha256"], role=row["role"], size=row["size_px"],
                         bits=row["bits"], packed=True)
    settings = {k:_value(getattr(mat,k,None)) for k in (
        "use_backface_culling","use_backface_culling_shadow","use_backface_culling_lightprobe_volume",
        "surface_render_method","use_transparency_overlap","displacement_method","use_transparent_shadow",
        "diffuse_color","metallic","roughness","pass_index","max_vertex_displacement")}
    signature = [root.signature(), group.signature(), iface, extra, settings]
    return dict(structure_sha256=digest(signature), images=images, controls=controls,
                uv_nodes=[n.uv_map for n in tree.nodes if n.type=="UVMAP"], nodes=len(tree.nodes))


def read(mat, expected=None):
    require(mat and EDIT in mat and HASH in mat and mat.users == 1
            and not any(k.startswith("surface_") and k not in (EDIT,HASH) for k in mat.keys()),
            "expected one private procedural material")
    text = mat[EDIT]
    require(isinstance(text,bpy.types.Text) and text.users == 1 and not text.library
            and not text.filepath and not text.use_module, "external, shared or executable edit record")
    raw = text.as_string().encode()
    require(len(raw) <= 2_000_000, "record size")
    data = json.loads(raw)
    require(data["schema"] == SCHEMA and data["material"] == mat.name and dump(data).encode() == raw
            and digest(data) == mat[HASH] and (expected is None or expected == mat[HASH]),
            "stale or unknown procedural record")
    event = data["history"][-1]
    require(event["recipe_sha256"] == digest(data["recipe"])
            and event["binding_sha256"] == digest(data["binding"])
            and data["instance_id"] == event["intent"][:32],
            "edit history disagrees with material")
    return data


def control_changes(mat, data):
    recipe = data["recipe"]
    actual = native(mat, recipe)
    saved = data["native"]
    controls = {l["id"]:f32(l["strength"]) for l in recipe["layers"]
                if l["kind"] not in ("base","final_weight")}
    require(controls == saved["controls"] and dict(actual, controls=controls) == saved,
            "unknown native edits, original preserved")
    changes = {k:v for k,v in actual["controls"].items() if v != controls[k]}
    return changes


def inspect_material(mat):
    try:
        data = read(mat)
        return dict(kind="procedural", instance_id=data["instance_id"], issues=[],
                    changes=control_changes(mat,data), geometry_checked=False)
    except Exception as exc:
        return dict(kind="procedural", issues=[str(exc)], geometry_checked=False)
