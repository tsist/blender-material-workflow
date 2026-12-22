# SPDX-License-Identifier: GPL-3.0-or-later
"""Trusted, fixed Blender adapter for creating a NEW layered-material sample."""
import json
from pathlib import Path
import sys
import uuid

import bpy

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
from surface_workflow import layers
from surface_workflow.host.isolation import check_target

if bpy.app.version != (5, 3, 0) or bpy.app.build_hash != b"02f0899d78e3":
    raise RuntimeError("Expected Blender 5.3.0 build 02f0899d78e3")
mode, work = sys.argv[sys.argv.index("--") + 1:]
root = Path(work)
spec = json.loads((root / "binding.json").read_bytes())
candidate = root / "candidate.blend"
if mode == "make":
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.mesh.primitive_uv_sphere_add(segments=64, ring_count=32)
    obj = bpy.context.object
    obj.name = "Surface Sample"
    for poly in obj.data.polygons:
        poly.use_smooth = True
    obj.data.uv_layers.active.name = spec["recipe"]["sampling"]["uv"]
    check_target(obj, 0, plain=True)
    mat = layers.build_material("Surface Layers", spec["recipe"], spec["paths"], uuid.uuid4().hex)
    obj.data.materials.append(mat)
    if bpy.ops.wm.save_as_mainfile(filepath=str(candidate), compress=True, relative_remap=False) != {"FINISHED"}:
        raise RuntimeError("Save failed")
elif mode == "cold":
    bpy.ops.wm.open_mainfile(filepath=str(candidate), load_ui=False, use_scripts=False)
    obj = bpy.data.objects["Surface Sample"]
    check_target(obj, 0, plain=True)
    mat = obj.material_slots[0].material
    row = layers.inspect_material(mat)
    if (row["issues"] or row["changes"] or row["recipe_sha256"] != spec["recipe"]["sha256"]
            or set(row["routes"]) != set(spec["recipe"]["consumers"])
            or obj.data.uv_layers.active.name != spec["recipe"]["sampling"]["uv"]):
        raise RuntimeError(f"Independent reopen failed: {row}")
    info = dict(recipe_sha256=row["recipe_sha256"], layers=row["order"], maps=len(row["images"]),
                channels=sorted(spec["recipe"]["outputs"]), cold_reopen=True)
    (root / "verified.json").write_text(json.dumps(info), encoding="utf-8")
else:
    raise ValueError("Unknown action")
