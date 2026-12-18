"""Embedded edit record and live geometry verification."""
from pathlib import Path
import bpy

from ..jobs import Failure, digest, encode, require
from ..layers._audit import one
from ..host._program import EDIT, HASH, SCHEMA, native, read, control_changes
from .geometry import binding


def store(mat, data):
    raw = encode(data)
    require(len(raw) <= 2_000_000, "embedded program exceeds budget")
    text = bpy.data.texts.new(mat.name + " · Surface JSON")
    text.use_fake_user = False
    text.write(raw.decode())
    require(text.as_string().encode() == raw, "truncated program")
    mat[EDIT], mat[HASH] = text, digest(data)


def observe(obj, index, mat, expected=None, *, allow_transform=False, allow_strength=False):
    data = read(mat, expected)
    recipe = data["recipe"]
    require(recipe["schema"] == "surface.procedural.recipe.v1", "old recipe")
    geo = binding(obj, index, recipe)
    require(geo["local"] == data["binding"]["local"], "changed mesh, UV or anchor binding")
    moved = geo != data["binding"]
    require(not moved or allow_transform, "changed transform, refresh required")
    changes = control_changes(mat, data)
    require(not changes or allow_strength, "unadopted strength edit")
    return data, geo, changes


def unpack(mat, recipe, folder):
    paths = {}
    group = one(mat.node_tree, "stack").node_tree
    for i, row in enumerate(recipe["images"]):
        k = row["id"]
        path = Path(folder) / f"embedded-{i}.png"
        with path.open("xb") as f:
            f.write(one(group, "tex:"+k).image.packed_file.data)
        paths[k] = str(path)
    return paths


def retire(old, new, change):
    """Only retire a replaced private graph in the disposable writer."""
    from ..studio.retouch import _textures
    group, previous = _textures(old)
    _, current = _textures(new)
    require(previous.keys() == current.keys(), "unexpected image change")
    unused = []
    for k, node in current.items():
        if change.get("image") == k:
            unused.append(previous[k].image)
        else:
            unused.append(node.image)
            node.image = previous[k].image
    for collection, blocks in ((bpy.data.materials,[old]), (bpy.data.node_groups,[group]),
                               (bpy.data.texts,[old[EDIT]]), (bpy.data.images,unused)):
        for item in blocks:
            require(item.users == 0 and not item.library and not item.asset_data, "private ID still used")
            collection.remove(item,do_unlink=False)


def assembly_info(obj, index, uv):
    """Call from signals.inspect before stock fallback, then apply normal export checks."""
    mat = obj.material_slots[index].material
    try:
        data, _, _ = observe(obj, index, mat)
        recipe = data["recipe"]
        require(uv and recipe["uv"] == uv, "procedural assembly requires the bound UV")
        require(not {"alpha","transmission"} & set(data["channels"]), "opaque assembly only")
    except Failure as exc:
        raise ValueError(str(exc)) from exc
    return dict(mode="procedural", instance=data["instance_id"], group_users=1,
                structure=data["native"]["structure_sha256"], pixels=digest(data["native"]["images"]),
                height=recipe.get("height"), local_origin=False,
                warnings=["WORLD_ORIENTATION_FROZEN_AT_EXPORT"] +
                (["FACE_GATE_FLATTENED_LINEAR_FILTER"] if data["binding"]["local"]["anchors"] else []))
