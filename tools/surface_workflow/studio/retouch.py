"""One explicit change to a private, non-grip studio instance."""
from array import array
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import struct

from ..jobs import digest, require, sha


def _f32(v):
    return struct.unpack("f", struct.pack("f", v))[0]


def _buffer(items, field, code, width=1):
    data = array(code, [0]) * (len(items) * width)
    items.foreach_get(field, data)
    return hashlib.sha256(data).hexdigest()


def scene_digest(obj, index):
    """Guard empty slots too. Read every UV map and selection without activating any layer."""
    import bpy
    seen = set()
    for mat in bpy.data.materials:
        if "surface_layers_state" in mat:
            uid = json.loads(mat["surface_layers_state"])["instance_id"]
            require(uid and uid not in seen, "duplicate layer instance identity")
            seen.add(uid)
    objects = {}
    for item in bpy.data.objects:
        if item.type != 'MESH':
            continue
        mesh = item.data
        layers = mesh.uv_layers
        slots = [[s.link, None if not s.material or (item == obj and i == index) else s.material.name]
                 for i, s in enumerate(item.material_slots)]
        objects[item.name] = dict(mesh=mesh.name, slots=slots, world=[list(r) for r in item.matrix_world],
            vertices=_buffer(mesh.vertices, "co", "f", 3), loops=_buffer(mesh.loops, "vertex_index", "i"),
            starts=_buffer(mesh.polygons, "loop_start", "i"), faces=_buffer(mesh.polygons, "material_index", "i"),
            active=layers.active_index,
            uv=[[u.name, u.active_render, u.active_clone, _buffer(u.uv, "vector", "f", 2)] for u in layers])
    return digest(dict(objects=objects, file_images=sum(i.source=="FILE" for i in bpy.data.images)))


def _textures(mat):
    stack, = [n.node_tree for n in mat.node_tree.nodes if n.get("sl_key") == "stack"]
    return stack, {n.image["sl_image"]:n for n in stack.nodes if n.type == "TEX_IMAGE"}


def retire(old, new, change):
    """Only in the disposable writer, after replacing the sole DATA assignment.

    Blender skips a zero-user material when saving but can still serialize its
    group and every packed image. Keep unchanged Image IDs (paths included).
    Never run a global orphan purge or unlink a still-referenced datablock.
    """
    import bpy
    group, before = _textures(old)
    _, after = _textures(new)
    require(before.keys() == after.keys(), "unexpected image set")
    unused = []
    for key, node in after.items():
        original = before[key].image
        if change.get("image") == key:
            unused.append(original)
        else:
            unused.append(node.image)
            node.image = original
    texts = [old["surface_layers_edit"], old["surface_studio_edit"]]
    for collection, blocks in ((bpy.data.materials,[old]), (bpy.data.node_groups,[group]),
                               (bpy.data.texts,texts), (bpy.data.images,unused)):
        for block in blocks:
            require(block.users == 0 and not block.library and not block.asset_data,
                    "prior dependency still in use or protected")
            collection.remove(block, do_unlink=False)


def validate(rt, raw, record, observed):
    """Bind both saved records to the actual packed bytes, controls and routes."""
    require(record["grip"] is record["family"] is record["gate"] is record["weight"] is None
            and record["source_digest"] is None and record["map_hashes"] == {}
            and observed["face_gate"] is None and "local_origin" not in observed,
            "retouch requires ordinary layers without grip or restricted origin")
    require(observed["geometry_checked"] and record.get("geometry") and record["geometry"]["link"] == "DATA",
            "missing original DATA assignment or geometry")
    binding = rt.native("layers", body=raw)
    spec = binding["recipe"]["spec"]
    controls = {l["id"]: _f32(l["strength"]) for l in spec["layers"] if l["kind"] in ("over", "roughness")}
    require(binding["recipe"]["sha256"] == observed["recipe_sha256"]
            and controls == observed["controls"] and observed["unbound"] == spec["unbound"]
            and binding["files"] == {k:v["sha256"] for k,v in observed["images"].items()},
            "embedded recipe, controls or images differ from layer record")
    return binding


def prepare(rt, obj, index, old, previous, prior, request, raw, root):
    edit = request["edit"]
    require(not old.use_fake_user, "retouch requires an unpinned private material")
    require(prior["author_sha256"] == edit["expected_record"], "stale studio author record")
    require(prior["instance_id"] == edit["expected_instance"], "wrong prior layer instance")
    before = validate(rt, raw, previous, prior)
    snapshot = dict(material=old.name, instance_id=prior["instance_id"], author_sha256=prior["author_sha256"],
                    geometry=previous["geometry"], base=previous["base"], scene_sha256=scene_digest(obj, index))
    # Always edit a copy. The request supplies neither a new recipe nor any UV or routing fields.
    raw = deepcopy(raw)
    base = raw["recipe"]
    change = dict(edit["change"])
    op = change["op"]
    if op == "replace_image":
        key = change["image"]
        row = next((r for r in base["images"] if r["id"] == key), None)
        require(row is not None, "unknown image id")
        require(row["sha256"] == change["expected_sha256"] != change["sha256"], "wrong old image digest")
        path = Path(change.pop("path"))
        require(path.is_file() and not path.is_symlink() and path.stat().st_size <= 67108864
                and all(path.name.casefold() != r["file"].casefold() for r in base["unbound"]),
                "expected a local replacement PNG, not an unresolved resource")
        # Pin the replacement in this worker. Never pass external paths to Blender's image loader.
        private = root / "replacement.png"
        with path.open("rb") as stream, private.open("xb") as out:
            out.write(stream.read(67108865))
        require(private.stat().st_size <= 67108864 and sha(private) == change["sha256"],
                "replacement image changed")
        row["sha256"] = change["sha256"]
        raw["paths"][key] = str(private)
    else:
        row = next((r for r in base["layers"] if r["id"] == change["layer"]), None)
        require(row and row["kind"] in ("over", "roughness"), "expected ordinary adjustable layer")
        value = change["value"]
        if op == "strength":
            require(row["enabled"] and _f32(value) != _f32(row["strength"]), "ineffective strength change")
        else:
            require(op == "enabled" and row["enabled"] != value, "unchanged or invalid layer gate")
        row[op] = value
    base["revision"] += 1
    parent = dict(material=old.name, instance_id=prior["instance_id"], author_sha256=prior["author_sha256"],
                  source_sha256=request["expected_sha256"], change=change)
    binding = rt.native("layers", body=raw)
    if op == "replace_image":
        require(before["evidence"][key]["decoded_sha256"] != binding["evidence"][key]["decoded_sha256"],
                "replacement has unchanged pixel bytes")
    return raw, binding, snapshot, parent
