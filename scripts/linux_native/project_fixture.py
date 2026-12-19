# SPDX-License-Identifier: GPL-3.0-or-later
"""Create disposable local geometry for the project ledger acceptance test."""
import sys

import bpy

bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.mesh.primitive_uv_sphere_add(segments=32, ring_count=16, radius=0.5)
subject = bpy.context.object
subject.name = "Review Sphere"
subject.data.uv_layers.active.name = "CoatingUV"
for poly in subject.data.polygons:
    poly.use_smooth = True
bpy.ops.mesh.primitive_cube_add(size=0.25, location=(2, 0, 0))
cube = bpy.context.object
if "--sequence" in sys.argv:
    cube.name = "Unrelated Cube"
    cube.data.uv_layers.active.name = "CoatingUV"
    bpy.ops.mesh.primitive_cube_add(size=0.25, location=(3, 0, 0))
    cube = bpy.context.object
    cube.name = "Protected Cube"
else:
    cube.name = "Unrelated Cube"
cube.data.materials.append(bpy.data.materials.new("Untouched Material"))
if bpy.ops.wm.save_as_mainfile(filepath=sys.argv[-1], check_existing=True) != {"FINISHED"}:
    raise RuntimeError("Could not create the fixture")
