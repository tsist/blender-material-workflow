"""In-memory adapter for surface-layers. Importing this module never registers Blender code."""
from __future__ import annotations

from copy import deepcopy
import hashlib
import json
from pathlib import Path
import uuid

from ._audit import NATIVE, check_plan, digest, dump, evidence, inspect_material, one, ratio
from ._graph import EDIT, IMAGE, STATE, make_graph, validate_gate

__all__ = ["build_material", "inspect_material", "with_final_weight", "clone_independent",
           "strength_socket", "adopt_current", "set_strength", "current_spec"]


def with_final_weight(request: dict, *, image_id: str, layer_id: str, path: str, sha256: str,
                      size_px, uv: str, registration: str, target, bits=8, landmarks=()) -> dict:
    """Return a NEW raw request. Never infer mask ownership, alignment or hash from a filename.

    target is a unit scalar or explicit source dict. W is already final, so no
    strength socket is introduced. Only roughness is writable by this layer.
    """
    result = deepcopy(request)
    spec = result["recipe"]
    if result["op"] != "layers.prepare" or spec["schema"] != "surface.layers.v1":
        raise ValueError("expected raw request")
    if image_id in result["paths"] or any(i["id"] == image_id for i in spec["images"]):
        raise ValueError("image id already in use")
    if any(l["id"] == layer_id for l in spec["layers"]):
        raise ValueError("layer id already in use")
    if (uv, registration) != (spec["uv"], spec["registration"]):
        raise ValueError("mask UV/registration mismatch")
    mask, rough = layer_id + ".coverage", layer_id + ".roughness"
    result["paths"][image_id] = str(path)
    spec["images"].append(dict(id=image_id, role="Non-Color", bits=bits, size_px=list(size_px),
                               sha256=sha256, uv=uv, registration=registration,
                               landmarks=deepcopy(list(landmarks)), bindings=[dict(port=mask, component="R")]))
    source = deepcopy(target) if isinstance(target, dict) else dict(kind="constant", value=ratio(target))
    spec["layers"].append(dict(id=layer_id, kind="final_weight", enabled=True, strength=1, inputs=[
        dict(channel="roughness", port=rough, source=source),
        dict(channel="coverage", port=mask, source=dict(kind="image", image=image_id, component="R"))]))
    return result


def _identity(name, instance):
    import bpy
    if (not all(isinstance(v, str) and v.strip() and "\0" not in v for v in (name, instance))
            or len(name.encode()) > 63 or len(instance.encode()) > 128 or name in bpy.data.materials):
        raise ValueError("expected unused material name and valid instance id")
    for m in bpy.data.materials:
        if STATE in m and json.loads(m[STATE])["instance_id"] == instance:
            raise ValueError("duplicate layer instance id")


def _portable(image):
    if len(image.packed_files) != 1:
        raise ValueError("expected one packed image")
    path = "//layers/" + uuid.uuid4().hex + "/source.png"
    image.filepath_raw = path
    image.packed_files[0].filepath = path


def _store(mat, data):
    raw = dump(data)
    editor = mat[EDIT]
    editor.clear()
    editor.write(raw)
    if raw != editor.as_string():
        raise ValueError("edit payload truncated")
    mat[STATE] = dump(dict(schema=NATIVE, instance_id=data["instance_id"], edit_sha256=digest(raw.encode())))


def _make(name, plan, images, instance, parent=None, face_gate=None):
    import bpy
    mat = bpy.data.materials.new(name)
    make_graph(mat, plan, images, face_gate)
    if parent:
        for lid, value in parent["controls"].items():
            strength_socket(mat, lid).default_value = value
    actual = evidence(mat, plan, face_gate)
    if actual["issues"]:
        raise ValueError(actual["issues"])
    mat[EDIT] = bpy.data.texts.new(name + " · Layers JSON")
    mat[EDIT].use_fake_user = False
    data = dict(schema=NATIVE, instance_id=instance, revision=1, recipe=plan, face_gate=face_gate,
                controls=actual["controls"],
                structure_sha256=actual["structure_sha256"], pixels_sha256=actual["pixels_sha256"],
                edits=parent["edits"] if parent else [])
    if parent:
        data.update(parent_instance_id=parent["instance_id"], parent_revision=parent["revision"])
    _store(mat, data)
    return mat


def build_material(name: str, recipe: dict, paths: dict, instance_id: str, *, face_gate=None) -> bpy.types.Material:
    """Only pass the frozen output of Rust layers.prepare. No assignment, save or registration."""
    import bpy
    _identity(name, instance_id)
    check_plan(recipe)
    validate_gate(recipe["spec"], face_gate)
    rows = recipe["spec"]["images"]
    if set(paths) != {row["id"] for row in rows}:
        raise ValueError("frozen path set changed")
    for row in rows:
        k = row["id"]
        p = Path(paths[k])
        if (not p.is_absolute() or str(p).startswith("\\\\") or p.suffix.lower() != ".png"
                or not p.is_file() or p.is_symlink() or p.stat().st_size > 64 * 1024 * 1024):
            raise ValueError("local frozen PNG required: " + k)
        with p.open("rb") as f:
            if hashlib.file_digest(f, "sha256").hexdigest() != row["sha256"]:
                raise ValueError("frozen image changed: " + k)
    images = {}
    for row in rows:
        k = row["id"]
        im = bpy.data.images.load(str(paths[k]), check_existing=False)
        im[IMAGE] = k
        im.name = "Layer · " + k
        im.alpha_mode, im.colorspace_settings.name = "CHANNEL_PACKED", row["role"]
        if list(im.size) != row["size_px"] or not im.has_data:
            raise ValueError("host decode failed: " + k)
        im.pack()
        _portable(im)
        if digest(im.packed_file.data) != row["sha256"]:
            raise ValueError("packed bytes changed: " + k)
        images[k] = im
    return _make(name, recipe, images, instance_id, face_gate=face_gate)


def _read(mat, *, allow_change=False, writing=False):
    state = inspect_material(mat)
    if state["issues"] or (state["changes"] and not allow_change):
        raise ValueError(f"review native edits first: {state['issues']} {state['changes']}")
    if writing and (not mat.is_editable or mat.asset_data or mat.users - int(mat.use_fake_user) > 1):
        raise ValueError("public edit requires a private local material")
    return state, json.loads(mat[EDIT].as_string())


def strength_socket(mat, layer_id):
    return one(mat.node_tree, "stack").inputs[layer_id]


def _commit(mat, data, layer_id, before, after, action):
    if after != before:
        data["edits"].append(dict(layer=layer_id, before=before, after=after, action=action))
        data["revision"] += 1
        data["controls"][layer_id] = after
        _store(mat, data)


def adopt_current(mat, layer_id: str, expected: float):
    """Accept exactly one observed native public change, preserving explicit zero."""
    state, data = _read(mat, allow_change=True, writing=True)
    actual = state["controls"][layer_id]
    if set(state["changes"]) != {layer_id} or actual != ratio(expected):
        raise ValueError("expected one exact inspected change")
    _commit(mat, data, layer_id, data["controls"][layer_id], actual, "adopt")


def set_strength(mat, layer_id: str, value: float):
    state, data = _read(mat, writing=True)
    socket = strength_socket(mat, layer_id)
    socket.default_value = ratio(value)
    _commit(mat, data, layer_id, state["controls"][layer_id], socket.default_value, "set")


def current_spec(mat) -> dict:
    """Raw effective spec for an explicitly requested new plan. Caller supplies frozen paths."""
    state, data = _read(mat)
    spec = data["recipe"]["spec"]
    for layer in spec["layers"]:
        if layer["id"] in state["controls"]:
            layer["strength"] = state["controls"][layer["id"]]
    return spec


def clone_independent(mat, name: str, instance_id: str):
    """Rebuild this exact known graph from embedded data, without copying external metadata."""
    _identity(name, instance_id)
    before, data = _read(mat)
    tree = one(mat.node_tree, "stack").node_tree
    images = {}
    for k in before["images"]:
        image = one(tree, "tex:" + k).image.copy()
        _portable(image)
        images[k] = image
    clone = _make(name, data["recipe"], images, instance_id, parent=data, face_gate=data.get("face_gate"))
    after, _ = _read(clone)
    if any(after[k] != before[k] for k in ("structure_sha256", "pixels_sha256", "controls")):
        raise ValueError("copy changed native content")
    return clone
