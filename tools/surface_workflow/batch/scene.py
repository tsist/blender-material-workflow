"""Blender-only batch bridge. Read all coordinate layers. Assign only explicitly selected slots."""
from array import array
import hashlib

import bpy

from .. import api, layers, studio
from ..host.isolation import check_target
from ..jobs import Failure, digest, require
from ..rebind.host import _simple_material
from .protocol import identity, single


def _mesh(mesh):
    def field(items, name, code, width):
        values = array(code, [0]) * (len(items) * width)
        if values:
            items.foreach_get(name, values)
        return values.tobytes()

    h = hashlib.sha256()
    for args in ((mesh.vertices, "co", "f", 3), (mesh.loops, "vertex_index", "i", 1),
                 (mesh.polygons, "loop_start", "i", 1), (mesh.polygons, "material_index", "i", 1),
                 (mesh.edges, "use_seam", "b", 1)):
        h.update(field(*args))
    uv = [dict(name=u.name, active=u.active, render=u.active_render, clone=u.active_clone,
               sha256=hashlib.sha256(field(u.uv, "vector", "f", 2)).hexdigest()) for u in mesh.uv_layers]
    return dict(users=mesh.users, polygons=len(mesh.polygons), raw=h.hexdigest(),
                edges=hashlib.sha256(field(mesh.edges, "vertices", "i", 2)).hexdigest(),
                active=mesh.uv_layers.active_index, uv=uv)


def _texture_links(mat):
    """Bind image IDs to the actual nodes, including nested node groups."""
    stack = [mat.node_tree] if mat.node_tree else []
    links, seen = [], set()
    while stack:
        tree = stack.pop()
        if tree in seen:
            continue
        seen.add(tree)
        for node in tree.nodes:
            image = getattr(node, "image", None)
            child = getattr(node, "node_tree", None)
            if image:
                links.append((tree.name, node.name, "image", image.name))
            if child:
                links.append((tree.name, node.name, "group", child.name))
                stack.append(child)
    return sorted(links)


def inventory(targets, prior_images=None):
    selected = {(t["object"], t["slot"]) for t in targets}
    retouch = targets[0]["edit"]["op"] == "retouch"
    replaced, retained = set(), {}
    # Only the selected IDs *at this stage* are mutable. A retired material
    # left behind in the result is an unexpected addition, not an exemption.
    mutable = {t["expected_material"] if retouch and prior_images is None else t["edit"]["name"]
               for t in targets}
    if retouch:
        for t in targets:
            obj = bpy.context.scene.objects[t["object"]]
            mat = obj.material_slots[t["slot"]].material
            _, nodes = studio.retouch._textures(mat)
            change = t["edit"]["change"]
            key = change["image"] if change["op"] == "replace_image" else None
            if key is not None:
                replaced.add(nodes[key].image.name)
            retained[f'{obj.name}/{t["slot"]}'] = {k:n.image.name for k,n in nodes.items() if k != key}
    objects, slots, old = {}, {}, {}
    for obj in bpy.data.objects:
        objects[obj.name] = dict(type=obj.type, parent=obj.parent.name if obj.parent else None,
            data=obj.data.name if obj.data else None, world=[list(row) for row in obj.matrix_world],
            basis=[list(row) for row in obj.matrix_basis], active=obj.active_material_index,
            modifiers=[[m.name, m.type, m.show_viewport, m.show_render, getattr(m, "levels", None),
                        getattr(m, "render_levels", None), m.material if m.type == "BEVEL" else None]
                       for m in obj.modifiers])
        for i, s in enumerate(obj.material_slots):
            chosen = (obj.name, i) in selected
            # A new DATA first slot is allowed. Keep a hidden underlying DATA
            # reference for an OBJECT override, including on the chosen slot.
            if chosen and s.link == "DATA":
                continue
            behind = obj.data.materials[i]
            slots[f"{obj.name}/{i}"] = [s.link, behind.name if behind else None,
                                         None if chosen or not s.material else s.material.name]
    for mat in bpy.data.materials:
        if mat.name not in mutable:
            old[mat.name] = digest([_simple_material(mat), _texture_links(mat)])
    packed = {}
    for im in bpy.data.images:
        keep = im.name not in replaced if retouch else prior_images is None or im.name in prior_images
        if im.packed_files and keep:
            packed[im.name] = dict(users=im.users, role=im.colorspace_settings.name,
                files=[hashlib.sha256(p.packed_file.data).hexdigest() for p in im.packed_files])
            if retouch:
                packed[im.name].update(path=im.filepath_raw, paths=[p.filepath for p in im.packed_files])
    guard = dict(meshes={m.name: _mesh(m) for m in bpy.data.meshes}, objects=digest(objects),
                 materials=old, slots=slots, packed=packed)
    if retouch:
        guard.update(retained=retained, file_images=sum(im.source == "FILE" for im in bpy.data.images))
    return guard


def validate(targets, after):
    require(not bpy.data.libraries and bpy.context.scene.unit_settings.scale_length == 1
            and not any(im.source == "FILE" and not im.packed_file for im in bpy.data.images),
            "expected local packed metre project")
    bpy.context.view_layer.update()
    face_cache = {}
    for t in targets:
        obj, index = bpy.context.scene.objects.get(t["object"]), t["slot"]
        try:
            check_target(obj, index, plain=True, face_cache=face_cache)
            require(not obj.animation_data and not obj.data.animation_data and not obj.data.shape_keys,
                    "static targets required")
            name = t["edit"]["name"]
            old = obj.material_slots[index].material if obj.material_slots else None
            if t["edit"]["op"] == "retouch":
                expected = name if after else t["expected_material"]
                require(old and obj.material_slots[index].link == "DATA" and old.name == expected,
                        "retouch requires the named occupied DATA slot")
                if not after:
                    require(name not in bpy.data.materials, "occupied material name")
            elif after:
                require(old and old.name == name, "wrong batch assignment")
            else:
                require(old is None and name not in bpy.data.materials, "occupied target or name")
        except (ValueError, Failure) as exc:
            raise Failure(f'{t["object"]}/{index}: {exc}') from exc


def _private(root, index):
    # _old_sources uses fixed filenames, including input-0.png.
    folder = root / f"slot-{index:02d}"
    folder.mkdir()
    return folder


def _scope(row, targets, target, guard):
    # A single-slot snapshot includes all *other* selected slots. Only remove
    # exact peers with their own full row. Unselected slots stay in both checks.
    peers = {f'{t["object"]}/{t["slot"]}' for t in targets} - {f'{target["object"]}/{target["slot"]}'}
    require(peers <= row["others"].keys(), "missing batch peer")
    row["others"] = {k:v for k,v in row["others"].items() if k not in peers}
    if peers and target["edit"]["op"] == "retouch":
        # Keep the raw, peer-name-sensitive digest for replay. For v2 compare,
        # hash this stage's independent scene inventory with all selected DATA
        # assignments scoped out. It covers the original geometry, file count,
        # transforms and remaining slots plus untouched material and image IDs.
        state = row.get("prior", row)
        state["single_scene_sha256"] = state["scene_sha256"]
        state["scene_sha256"] = digest(guard)


def compile_all(rt, request, root, plan=None):
    targets = request["targets"]
    validate(targets, False)
    retouch = targets[0]["edit"]["op"] == "retouch"
    if not retouch:
        guard = inventory(targets)
    rows, builds = [], []
    for i, t in enumerate(targets):
        obj = bpy.context.scene.objects[t["object"]]
        try:
            r = single(request, t)
            prepared = api.prepare(rt, r)
            reference = plan["rows"][i]["geometry"] if plan is not None else None
            folder = _private(root, i) if retouch else root
            summary, record, binding = studio._compile(rt, obj, t["slot"], r, folder, prepared["id"],
                                                       reference=reference)
            layers.check_plan(binding["recipe"])
            if retouch:
                mat = obj.material_slots[t["slot"]].material
                group, nodes = studio.retouch._textures(mat)
                retiring = [group, mat[layers.EDIT], mat[studio.EDIT]]
                if t["edit"]["change"]["op"] == "replace_image":
                    retiring.append(nodes[t["edit"]["change"]["image"]].image)
                require(all(not b.library and not b.asset_data and not b.use_fake_user and b.users == 1
                            for b in retiring), "protected or shared prior dependency")
            rows.append(summary)
            builds.append((record, binding))
        except (ValueError, Failure, KeyError, TypeError) as exc:
            raise Failure(f'{obj.name}/{t["slot"]}: {exc}') from exc
    if retouch:
        # Trust the selected image owners only after the old graphs and their
        # author records have been verified. No assignment has taken place yet.
        guard = inventory(targets)
        for row, t in zip(rows, targets, strict=True):
            _scope(row, targets, t, guard)
    return dict(guard=guard, rows=rows), builds


def assign(targets, builds, permit):
    # Same author record and retirement as studio.process, with a single scene
    # update and save after every target has passed both rounds of compilation.
    for i, (t, (record, binding)) in enumerate(zip(targets, builds, strict=True)):
        obj = bpy.context.scene.objects[t["object"]]
        mat = layers.build_material(t["edit"]["name"], binding["recipe"], binding["paths"],
                                    identity(permit, i))
        record["layer_sha256"] = layers.inspect_material(mat)["edit_sha256"]
        text = bpy.data.texts.new(mat.name + " · Surface")
        text.use_fake_user = False
        text.write(studio._portable(record))
        mat[studio.EDIT] = text
        mat[studio.HASH] = digest(record)
        if obj.material_slots:
            old = obj.material_slots[t["slot"]].material
            obj.material_slots[t["slot"]].material = mat
            if t["edit"]["op"] == "retouch":
                studio.retouch.retire(old, mat, t["edit"]["change"])
        else:
            obj.data.materials.append(mat)


def observe(rt, targets, plan, permit, cold_root=None):
    validate(targets, True)
    guard = inventory(targets, plan["guard"]["packed"])
    require(guard == plan["guard"], "geometry, UV, transform, old material or other slot changed")
    prior_ids = {t["edit"].get("expected_instance") for t in targets}
    rows = []
    for i, (t, expected) in enumerate(zip(targets, plan["rows"], strict=True)):
        obj = bpy.context.scene.objects[t["object"]]
        retouched = t["edit"]["op"] == "retouch"
        folder = _private(cold_root, i) if retouched and cold_root is not None else None
        actual = studio._actual(rt, obj, t["slot"], retouched=retouched, cold_root=folder)
        _scope(actual, targets, t, guard)
        s = actual["surface"]
        require(actual["others"] == expected["others"] and actual["geometry"] == expected["geometry"]
                and s["geometry_checked"] and s["instance_id"] == identity(permit, i)
                and s["instance_id"] not in prior_ids
                and s["recipe_sha256"] == expected["recipe_sha256"] and s["routes"] == expected["routes"]
                and {k:v["sha256"] for k,v in s["images"].items()} == expected["files"],
                f'{obj.name}/{t["slot"]}: actual material differs from plan')
        rows.append(actual)
    return dict(guard=guard, rows=rows)
