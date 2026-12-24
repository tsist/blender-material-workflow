# SPDX-License-Identifier: GPL-3.0-or-later
"""Fixed Blender 5.3 worker; only its generated high mesh may be opened."""
import json
from pathlib import Path
import sys
import bpy

sys.dont_write_bytecode=True
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/"tools"))
sys.path.insert(0,str(Path(__file__).resolve().parent))
from surface_workflow.jobs import require,sha,encode
from surface_workflow.tiling.contract import validate
from surface_workflow.tiling import worker
from periodic_bake_new import validated,CHANNELS

require(bpy.app.version==(5,3,0) and bpy.app.build_hash==b"02f0899d78e3","Expected fixed Blender build")
mode,work=sys.argv[sys.argv.index("--")+1:]
d=Path(work)
if mode=="produce":
    p=validated((d/"input.json").read_bytes())
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.context.scene.unit_settings.scale_length=1.
    height=p["heights_um"]; ny,nx=len(height),len(height[0])
    sx,sy=(v*.001 for v in p["size_mm"])
    minimum=min(v for row in height for v in row)
    maximum=max(v for row in height for v in row)
    gap=min(sx,sy)*.04
    top=(maximum-minimum)*1e-6+gap
    cage=top+gap
    # 3x3 periodic padding eliminates the outer boundary at the single central
    # UV tile. Zero-based samples repeat by construction, including both seams.
    pitch=3*nx+1
    vertices=[(((i/nx)-1.5)*sx,((j/ny)-1.5)*sy,(height[j%ny][i%nx]-minimum)*1e-6+gap)
              for j in range(3*ny+1) for i in range(pitch)]
    faces=[]
    for j in range(3*ny):
        for i in range(3*nx):
            k=j*pitch+i
            faces.append((k,k+1,k+pitch+1,k+pitch))
    mesh=bpy.data.meshes.new("Periodic input high")
    mesh.from_pydata(vertices,[],faces); mesh.update()
    require(not mesh.validate(verbose=False) and len(mesh.polygons)==9*nx*ny and
            all(len(f.vertices)==4 and f.area>0 for f in mesh.polygons),"Invalid generated high mesh")
    for f in mesh.polygons: f.use_smooth=True
    mat=bpy.data.materials.new("Grid source PBR")
    mat.use_nodes=True
    s=next(n for n in mat.node_tree.nodes if n.type=="BSDF_PRINCIPLED")
    s.inputs["Base Color"].default_value=(*p["base_color_linear"],1.)
    s.inputs["Roughness"].default_value=p["roughness"]
    s.inputs["Metallic"].default_value=p["metallic"]
    mesh.materials.append(mat)
    high=bpy.data.objects.new("Periodic high",mesh)
    bpy.context.scene.collection.objects.link(high)
    bpy.context.view_layer.update()
    source=d/"created-high.blend"
    require("FINISHED" in bpy.ops.wm.save_as_mainfile(filepath=str(source),compress=True),"Save high failed")
    req=dict(schema="surface.tile.v1",mode="projection",name=p["name"],high=[high.name],
             resolution=p["resolution"],size_m=[sx,sy],uv="UVMap",samples=p["samples"],margin=0,
             preview=0,engines=["CYCLES"],params={},channels=list(CHANNELS),
             cage_extrusion=cage,ray_distance=2*cage,height=dict(zero=0.,scale_m=top+gap))
    recipe=validate(req)
    package=d/"package"; package.mkdir()
    result=worker.run(dict(token=dict(mode="tile-produce",source=str(source),expected=sha(source)),
                request=recipe,package=str(package),strict_inputs=True))
    (d/"geometry.json").write_bytes(encode(dict(grid=[nx,ny],size_m=[sx,sy],
         vertices=len(vertices),high_quads=len(faces),receiver_quads=1,periods=[3,3],
         periodic_height_um=[minimum,maximum],
         source_translation_m=gap-minimum*1e-6,source_geometry_sha256=sha(source),
         receiver_z_m=0.,decoded_height_m=[gap,top],height_scale_m=top+gap)))
    (d/"produced.json").write_bytes(encode(result))
elif mode=="reopen":
    p=json.loads((d/"expected.json").read_bytes())
    proof=d/"diagnostics"; proof.mkdir()
    mat=d/"isolated"/"material.blend"
    result=worker.run(dict(token=dict(mode="tile-reopen",source=str(mat),expected=p["library_sha"]),
                           recipe=p["recipe"],evidence=str(proof),preview=0,engines=["CYCLES"]))
    (d/"verified.json").write_bytes(encode(result))
else:
    raise RuntimeError("Unknown fixed worker mode")
