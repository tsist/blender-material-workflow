"""Blender-only checks. Each process sees one side and a public target specification."""
from pathlib import Path
import sys

import bpy

from ..jobs import digest, require
from .contract import HERE

# The receiver is a standalone package with local absolute imports. Resolve
# those only in the isolated worker. Never import the receiver's main script.
READER = HERE.parent/"exchange"/"assembly_receive"
sys.path.insert(0, str(READER))
try:
    import contract
    import geometry
    import shader
finally:
    sys.path.pop(0)
for module in (contract, geometry, shader):
    require(Path(module.__file__).resolve() == READER/(module.__name__+".py"),
            "foreign assembly reader")


def _snapshot(origin, after):
    state, coverage, bevel = geometry.snapshot(origin["targets"], after)
    require(digest(state) == origin["geometry_sha256"] and digest(coverage) == origin["coverage_sha256"],
            "white, coverage, geometry or assignments differ from receive proof")
    return dict(geometry_sha256=digest(state), coverage=coverage,
                bevel_ulp=contract.compare_bevel(origin["bevel"], bevel))


def white(origin, asset):
    return dict(**_snapshot(origin, False), scene=asset["scene"], frame=asset["frame"],
                layer=asset["layer"], subjects=asset["subjects"])


def _meshes(scene, origin):
    """Re-run the receiver's raw/evaluated geometry checks on BOTH derivatives.

    Author slots outside a partial delivery may contain extra finishes. A
    slotless white has an implicit first DATA slot. Neither affects face IDs.
    """
    deps = bpy.context.evaluated_depsgraph_get()
    groups = {}
    for t in origin["targets"]:
        groups.setdefault(t["object"], []).append(t)
    expected = origin["meshes"]
    require(set(expected) == {o.name for o in scene.objects if o.type == "MESH"}, "mesh set changed")
    witnesses = {}
    for name, row in expected.items():
        obj = scene.objects[name]
        bindings = groups.get(name, [])
        old = [s["link"] for s in row["slots"]] or ["DATA"]
        current = [s.link for s in obj.material_slots] or ["DATA"]
        require(old == current and obj.data.name == row["data"]
                and [list(r) for r in obj.matrix_world] == row["world"]
                and [list(r) for r in obj.matrix_basis] == row["basis"]
                and (obj.parent.name if obj.parent else None) == row["parent"]
                and obj.active_material_index == row["active_slot"]
                and sorted(c.name for c in obj.users_collection) == row["collections"]
                and not obj.hide_render and row["render"]
                and [[m.name, m.type, m.show_render, m.show_viewport, getattr(m,"levels",None),
                      getattr(m,"render_levels",None)] for m in obj.modifiers] == row["modifiers"],
                "mesh transform, modifiers or slots changed: " + name)
        witness = None
        if name in origin["bevel"]:
            witness = witnesses[name] = {}
        evaluated = obj.evaluated_get(deps)
        require(geometry.shape(obj.data, bindings) == row["raw"]
                and geometry.shape(evaluated.data, bindings, witness) == row["evaluated"],
                "mesh, UV, tangent, normal or face drift: " + name)
        require([s.material.original if s.material else None for s in evaluated.material_slots]
                == [s.material for s in obj.material_slots], "evaluated slot drift: " + name)
    return contract.compare_bevel(origin["bevel"], witnesses)


def inspect(scene, origin, stage):
    cs = bpy.data.colorspace
    require(cs.ocio_config_source == "BLENDER" and cs.working_space == "Linear Rec.709"
            and not cs.is_failed_opencolorio_config and not cs.is_missing_opencolorio_config
            and not scene.render.use_simplify and not scene.animation_data
            and not any(m.camera for m in scene.timeline_markers)
            and not bpy.utils.blend_paths(), "unsupported scene, external resource or color management")
    targets = origin["targets"]
    if origin["side"] == "receiver":
        if stage == "prepare":
            _snapshot(origin, True)
        actual = shader.inspect(targets)
        require(digest(actual) == origin["receiver_targets_sha256"],
                "received packed pixels, channels, color spaces, nodes or defaults changed")
    else:
        require(origin["side"] == "author", "unknown pair side")
        from ..exchange.assembly_export import signals
        require(Path(signals.__file__).resolve() == HERE.parent/"exchange/assembly_export/signals.py",
                "foreign author inspector")
        actual = []
        for t in targets:
            obj = geometry.target(t)
            info = signals.inspect(t)
            require(set(info["channels"]) == set(t["maps"]), "author and manifest channels differ")
            require(obj.material_slots[t["slot"]].link == "DATA", "expected DATA binding")
            actual.append(info)
    return dict(shaders=actual, geometry_sha256=origin["geometry_sha256"]), _meshes(scene, origin)
