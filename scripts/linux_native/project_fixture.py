# SPDX-License-Identifier: GPL-3.0-or-later
"""Create disposable local geometry for the project ledger acceptance test."""
import sys
from pathlib import Path
import tempfile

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
if "--tiled" in sys.argv:
    sample=bpy.data.images.new("Outside supported image set", width=8, height=8, tiled=True)
    sample.use_fake_user=True
else:
    # Exercise the actual FILE form, not just a procedural in-memory image.
    with tempfile.TemporaryDirectory() as tmp:
        fname=Path(tmp)/"fixture.png"
        original=bpy.data.images.new("PNG generator",width=2,height=2)
        original.pixels=[.2,.4,.6,1.]*4
        original.file_format="PNG"; original.filepath_raw=str(fname); original.save()
        bpy.data.images.remove(original)
        sample=bpy.data.images.load(str(fname),check_existing=False); sample.name="Embedded fixture"
        sample.pack(); sample.use_fake_user=True
        assert sample.source=="FILE" and len(sample.packed_files)==1 and sample.packed_file.size > 0
if bpy.ops.wm.save_as_mainfile(filepath=sys.argv[-1], check_existing=True) != {"FINISHED"}:
    raise RuntimeError("Could not create the fixture")
