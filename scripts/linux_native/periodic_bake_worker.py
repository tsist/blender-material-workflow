# SPDX-License-Identifier: GPL-3.0-or-later
"""Fixed Blender 5.3 worker; only its generated high mesh may be opened."""
import json
from pathlib import Path
import sys
import shutil
import bpy
import numpy as np
from mathutils.bvhtree import BVHTree

sys.dont_write_bytecode=True
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/"tools"))
sys.path.insert(0,str(Path(__file__).resolve().parent))
from surface_workflow.jobs import require,sha,encode
from surface_workflow.tiling.contract import validate
from surface_workflow.tiling import worker
from surface_workflow.tiling.cycles_png import write_png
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
    # The source control mesh stays all quads. Freeze one consistent diagonal
    # through the evaluated mesh; do not allow adaptive tessellation to pick
    # a different diagonal for physically identical repeated cells.
    triangulate=high.modifiers.new("Fixed source triangles","TRIANGULATE")
    triangulate.quad_method="FIXED"
    triangulate.ngon_method="BEAUTY"
    bpy.context.view_layer.update()
    graph=bpy.context.evaluated_depsgraph_get()
    frozen=high.evaluated_get(graph).data
    require(len(frozen.vertices)==len(vertices) and len(frozen.polygons)==2*len(faces),
            "Unexpected frozen high mesh")
    triangles={tuple(sorted(f.vertices[:])) for f in frozen.polygons}
    across_ac={tuple(sorted(t)) for a,b,c,e in faces for t in ((a,b,c),(a,c,e))}
    if triangles==across_ac:
        diagonal="AC"
    else:
        across_bd={tuple(sorted(t)) for a,b,c,e in faces for t in ((a,b,e),(b,c,e))}
        require(triangles==across_bd,"High mesh triangulation is not consistent")
        diagonal="BD"
        del across_bd
    evaluated_triangles=len(triangles)
    del triangles,across_ac
    # A scalar height map is a distance measurement, not a radiance sample.
    # Ray cast every texel centre against the *evaluated real high mesh* in
    # world-aligned object coordinates. Do not synthesize or duplicate pixels
    # from the input periodic formula. Cycles still independently projects
    # height below for comparison; stochastic sub-pixel AO/normal is unchanged.
    require(all(abs(high.matrix_world[r][c]-(1. if r==c else 0.))<1.e-8
                for r in range(4) for c in range(4)),"High is not in the receiver coordinate frame")
    bvh=BVHTree.FromPolygons([v.co.copy() for v in frozen.vertices],
                             [tuple(f.vertices[:]) for f in frozen.polygons],all_triangles=True)
    n=p["resolution"]
    scale=top+gap
    rays=np.ones((n,n,4),dtype=np.float32)
    lowest=float("inf"); highest=-float("inf"); covered=0
    for j in range(n):
        y=((j+.5)/n-.5)*sy
        for i in range(n):
            x=((i+.5)/n-.5)*sx
            hit,normal,face,dist=bvh.ray_cast((x,y,cage),(0.,0.,-1.),2*cage)
            require(hit is not None and face is not None and normal.z>0 and
                    abs(hit.x-x)<1.e-6 and abs(hit.y-y)<1.e-6 and
                    gap-1.e-6<=hit.z<=top+1.e-6,"Missing or invalid actual centre ray")
            z=float(hit.z)
            lowest=min(lowest,z); highest=max(highest,z)
            rays[j,i,:3]=z/scale
            covered+=1
    require(covered==n*n,"Incomplete centre ray coverage")
    deterministic=d/"centre-height.png"
    exact=write_png(deterministic,"height",rays)
    del bvh
    source=d/"created-high.blend"
    require("FINISHED" in bpy.ops.wm.save_as_mainfile(filepath=str(source),compress=True),"Save high failed")
    req=dict(schema="surface.tile.v1",mode="projection",name=p["name"],high=[high.name],
             resolution=p["resolution"],size_m=[sx,sy],uv="UVMap",samples=p["samples"],margin=0,
             preview=0,engines=["CYCLES"],params={},channels=list(CHANNELS),
             cage_extrusion=cage,ray_distance=2*cage,height=dict(zero=0.,scale_m=top+gap))
    recipe=validate(req)
    raw_package=d/"cycles-projection"; raw_package.mkdir()
    cyc=worker.run(dict(token=dict(mode="tile-produce",source=str(source),expected=sha(source)),
                request=recipe,package=str(raw_package),strict_inputs=True))
    # Compare the actual noisy selected-to-active height EMIT pass to the
    # deterministic ray measurements, in the same physical metre scale.
    original=bpy.data.images.load(str(raw_package/"height.png"),check_existing=False)
    original.colorspace_settings.name="Non-Color"
    emitted=np.empty((n,n,4),dtype=np.float32)
    original.pixels.foreach_get(emitted.reshape(-1))
    require(np.isfinite(emitted).all(),"Nonfinite Cycles height")
    deviation=np.abs(emitted[...,0]-rays[...,0])*scale
    comparison=dict(samples=n*n,mean_error_m=float(np.mean(deviation)),
        p95_error_m=float(np.quantile(deviation,.95)),max_error_m=float(np.max(deviation)),
        cycles_height_sha256=sha(raw_package/"height.png"),centre_height_sha256=sha(deterministic))
    del emitted,rays,deviation
    bpy.data.images.remove(original)
    # Preserve every other actual Cycles output byte and rebuild the canonical
    # map package using Surface's ordinary upstream standalone material path.
    initial=json.loads((raw_package/"manifest.json").read_bytes())["recipe"]
    initial["maps"]={k:dict(path=str(deterministic if k=="height" else raw_package/(k+".png")),
                               sha256=sha(deterministic) if k=="height" else v["sha256"])
                      for k,v in initial["maps"].items()}
    initial.update(preview=0,engines=["CYCLES"])
    package=d/"package"; package.mkdir()
    result=worker.run(dict(token=dict(mode="tile-produce"),request=validate(initial),package=str(package)))
    result["bake"]=cyc["bake"]
    cycles_height=result["bake"]["channels"]["height"]
    result["bake"]["channels"]["height"]=dict(**exact,pass_type="BVH_CENTER_RAY",
           projection="evaluated high mesh centre rays",coverage=covered,
           world_z_range_m=[lowest,highest],cycles_comparison=comparison,cycles_reference=cycles_height)
    # Original source PNGs and the legacy stochastic-height candidate aren't
    # available to the final receiver at the paths used for their production.
    shutil.copyfile(raw_package/"height.png",d/"cycles-height-reference.png")
    shutil.rmtree(raw_package)
    deterministic.unlink()
    (d/"geometry.json").write_bytes(encode(dict(grid=[nx,ny],size_m=[sx,sy],
         vertices=len(vertices),high_quads=len(faces),evaluated_triangles=evaluated_triangles,triangulation=diagonal,receiver_quads=1,periods=[3,3],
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
