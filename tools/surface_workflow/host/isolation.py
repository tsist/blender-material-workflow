"""Guard a v1 target before planning/writing and again on independent reopen.

This deliberately checks the *consumers* of the source object, not just ID user
counts. An instancer can draw another copy while the mesh still has one user.
The worker separately checks material and editable shader dependency ownership.
"""
from array import array
import bpy


def _check_consumers(obj, scene, *, plain=False):
    if tuple(obj.users_scene) != (scene,) or any(s.background_set == scene for s in bpy.data.scenes):
        raise ValueError("target belongs to another scene or is used as a background set")

    # Child objects can be repeated at a parent's vertices/faces without a
    # second Object or Mesh ID. A collection instance is a different path.
    parent = obj.parent
    while parent:
        if parent.instance_type in {"VERTS", "FACES"}:
            raise ValueError("target is instanced by parent: " + parent.name)
        parent = parent.parent

    # Walk upwards from the Object through *every* collection parent. Filtering
    # only direct members misses an instanced ancestor. user_map includes hidden
    # and excluded consumers that evaluating just the active view layer omits.
    users = bpy.data.user_map(subset={obj, *bpy.data.collections})
    pending, seen = [obj], set()
    while pending:
        block = pending.pop()
        if block in seen:
            continue
        seen.add(block)
        for owner in users.get(block, ()):
            if owner == scene:
                continue
            # A transform-only child does not inherit its parent's material.
            if (plain and block == obj and isinstance(owner, bpy.types.Object)
                    and owner.parent == obj and owner.parent_type == "OBJECT"
                    and owner.instance_type == "NONE" and not owner.constraints
                    and not owner.animation_data and all(m.type == 'SUBSURF' for m in owner.modifiers)
                    and owner.user_of_id(obj) == 1):
                continue
            if isinstance(owner, bpy.types.Collection):
                pending.append(owner)
                continue
            if isinstance(owner, bpy.types.Object) and owner.instance_collection == block:
                raise ValueError("instanced target collection: " + block.name)
            # Geometry Nodes can consume an Object or Collection directly, or
            # through a modifier socket on another object. In v1 we cannot
            # distinguish every such consumer from a benign external reference.
            raise ValueError(f"unverified target consumer: {owner.id_type} {owner.name}")


def _assigned_slots(mesh):
    indices = array("i", [0]) * len(mesh.polygons)
    if indices:
        mesh.polygons.foreach_get("material_index", indices)
    return frozenset(indices)


def check_target(obj, index: int, *, plain=False, face_cache=None) -> None:
    """Require an unambiguous local, single-scene mesh assignment.

    A used but empty slot is valid before build/clone. An OBJECT slot can
    override a DATA slot. Only the effective slot is selected for writing.
    Plain layered composition may also initialize slot zero or use a static
    single-slot modifier stack. The caller verifies evaluated geometry too.
    """
    scene = bpy.context.scene
    if (scene is None or obj is None or obj.type != 'MESH' or obj.mode != 'OBJECT'
            or scene.objects.get(obj.name) != obj or obj.is_evaluated):
        raise ValueError("target must be an original mesh object in the active scene")
    mesh = obj.data
    if (mesh is None or mesh.users != 1 or mesh.is_editmode
            or any(block.library or block.override_library or not block.is_editable
                   for block in (obj, mesh))):
        raise ValueError("shared, linked or non-editable target geometry")
    if obj.instance_type != "NONE":
        raise ValueError("target is itself an instancer")
    if obj.modifiers and obj.animation_data:
        raise ValueError("animated modifier visibility cannot be verified from one frame")
    first = plain and index == 0 and not obj.material_slots
    if (type(index) is not int or (not first and not 0 <= index < len(obj.material_slots))
            or len(obj.material_slots) != len(mesh.materials)):
        raise ValueError("invalid material slot on target")
    if not first:
        slot = obj.material_slots[index]
        if (slot.link not in {"OBJECT", "DATA"}
                or slot.link == "DATA" and slot.material != mesh.materials[index]):
            raise ValueError("ambiguous material assignment")
        if plain and slot.material and slot.material.users - int(slot.material.use_fake_user) != 1:
            raise ValueError("expected a private material on the target")
    # Batches share this read only within one validation pass, never across
    # assignment, evaluation, save or reopen. Other callers always read afresh.
    if face_cache is None:
        slots = _assigned_slots(mesh)
    else:
        key = mesh.as_pointer()
        if key not in face_cache:
            face_cache[key] = _assigned_slots(mesh)
        slots = face_cache[key]
    limit = max(1, len(mesh.materials))
    if any(slot < 0 or slot >= limit for slot in slots):
        raise ValueError("face references a missing material slot")
    if index not in slots:
        raise ValueError("target slot has no assigned faces")
    enabled = [m for m in obj.modifiers if m.show_viewport or m.show_render]
    if enabled:
        if (not plain or index != 0 or len(mesh.materials) > 1 or
                (not first and obj.material_slots[0].link != "DATA") or
                mesh.animation_data or mesh.shape_keys or
                scene.render.use_simplify or slots != {0}):
            raise ValueError("evaluated geometry and material assignments require separate verification")
        for mod in enabled:
            if not (mod.show_viewport and mod.show_render and (
                    mod.type == "SUBSURF" and mod.levels == mod.render_levels or
                    mod.type == "BEVEL" and mod.material == -1)):
                raise ValueError("unsupported modifier for plain layers: " + mod.name)
    if any(layer.material_override for layer in scene.view_layers if layer.use or layer == bpy.context.view_layer):
        raise ValueError("view layer overrides the target material")
    _check_consumers(obj, scene, plain=plain)
