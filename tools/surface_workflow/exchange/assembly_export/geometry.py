"""Blender-side evidence. Only the used slot domain participates in a UV chart."""
from hashlib import sha256
from itertools import combinations
from pathlib import Path
from tempfile import TemporaryDirectory

import bpy
import numpy as np

from ..common import check, native, save, sha
from ...batch.scene import _mesh
from ...host.isolation import check_target, _check_consumers


def field(items, prop, width=1, dtype=np.int32):
    buf = np.empty(len(items)*width, dtype)
    if buf.size:
        items.foreach_get(prop, buf)
    if dtype == np.float32:
        check(np.isfinite(buf).all(), "NONFINITE " + prop)
    return buf.reshape(-1, width) if width > 1 else buf


def digest(buf):
    return sha256(buf.tobytes()).hexdigest()


def geometry(mesh):
    mesh.calc_loop_triangles()
    field(mesh.vertices, "co", 3, np.float32)
    for layer in mesh.uv_layers:
        field(layer.uv, "vector", 2, np.float32)
    result = _mesh(mesh)
    result.pop("users")  # dependency graph runtime IDs have different reference counts
    smooth = field(mesh.polygons, "use_smooth", dtype=np.bool_)
    ids, counts = np.unique(field(mesh.polygons, "material_index"), return_counts=True)
    result.update(vertices=len(mesh.vertices), corners=len(mesh.loops),
                  loop_edges=digest(field(mesh.loops, "edge_index")),
                  triangles=len(mesh.loop_triangles),
                  triangle_loops=digest(field(mesh.loop_triangles, "loops", 3)),
                  triangle_faces=digest(field(mesh.loop_triangles, "polygon_index")),
                  face_slots=digest(field(mesh.polygons, "material_index")),
                  assigned={str(i):int(c) for i,c in zip(ids, counts)},
                  smooth_faces=int(smooth.sum()), smooth=digest(smooth),
                  sharp=digest(field(mesh.edges, "use_edge_sharp", dtype=np.bool_)),
                  custom=mesh.has_custom_normals,
                  normals=digest(field(mesh.corner_normals, "vector", 3, np.float32)))
    return result


def _batches(triangles, size=3072):
    # Spatial broad phase only. A positive-area intersection on either side
    # of a cut always puts BOTH complete triangles in at least one child.
    low, high = triangles.min(1), triangles.max(1)
    stack = [np.arange(len(low))]
    while stack:
        ids = stack.pop()
        if len(ids) <= size:
            yield ids
            continue
        centers = (low[ids]+high[ids])*0.5
        for axis in np.argsort(np.ptp(centers, axis=0))[::-1]:
            cut = np.median(centers[:, axis])
            left, right = ids[low[ids,axis] < cut], ids[high[ids,axis] > cut]
            if max(len(left),len(right)) <= 0.85*len(ids) and len(left)+len(right) < 1.3*len(ids):
                stack.extend([left, right])
                break
        else:
            # Long, nearly coincident bounding boxes: never skip a cross-block pair.
            blocks = np.array_split(ids, (len(ids)+size-1)//size)
            for a,b in combinations(blocks, 2):
                yield np.concatenate((a,b))


def _subdivision(tri, vertex):
    # A subdivided vertex on an uncut edge can have slightly different f32
    # UVs at adjacent corners. Measure penetration on the ORIGINAL coordinates.
    # Never apply this test to control UVs, non-neighbors or distinct islands.
    eps = 4*np.finfo(np.float32).eps
    low, high = tri.min(1), tri.max(1)
    hits, peak, count = set(), 0., 0
    for count, ids in enumerate(_batches(tri,256),1):
        lo, hi = low[ids], high[ids]
        cross = (lo[:,None,0]<hi[:,0]) & (lo[:,None,1]<hi[:,1])
        i,j = np.nonzero(np.triu(cross & cross.T,1))
        if not len(i):
            continue
        left, right = ids[i], ids[j]
        a,b = tri[left], tri[right]
        def depth(p,q):
            d = np.roll(p,-1,axis=1)-p
            r = q[:,None,:,:]-p[:,:,None,:]
            det = d[:,:,None,0]*r[:,:,:,1]-d[:,:,None,1]*r[:,:,:,0]
            far = det.max(2)
            return (far<=1e-12).any(1), (far/np.linalg.norm(d,axis=2)).min(1)
        sa,da = depth(a,b)
        sb,db = depth(b,a)
        bad = ~(sa | sb)
        if not bad.any():
            continue
        x,y = left[bad],right[bad]
        distance = np.minimum(da[bad],db[bad])
        same = vertex[x,:,None]==vertex[y,None,:]
        gap = abs(tri[x,:,None,:]-tri[y,None,:,:]).max(3)
        # Roundoff must be visible on a shared vertex. An absolute tolerance
        # alone would also admit a fully covered, extremely thin triangle.
        pair = tri[np.stack((x,y),axis=1)]
        edges = np.roll(pair,-1,axis=2)-pair
        u,v = edges[:,:,0],edges[:,:,1]
        height = (u[:,:,0]*v[:,:,1]-u[:,:,1]*v[:,:,0])/np.linalg.norm(edges,axis=3).max(2)
        ok = ((distance<=eps) & (distance < height.min(1)*.01)
              & (same & (gap>0) & (gap<=eps)).any((1,2)))
        if not ok.all():
            k = np.flatnonzero(~ok)[0]
            raise ValueError(f"EVALUATED_OVERLAP triangles={x[k]},{y[k]}")
        peak = max(peak,float(distance.max()))
        hits.update(zip(x,y))
    return dict(batches=count,subsurf_roundoff_pairs=len(hits),max_penetration_uv=peak)


def chart(core, triangles, subdiv_vertices=None):
    area = triangles.astype(np.float64)
    ab, ac = area[:,1]-area[:,0], area[:,2]-area[:,0]
    signed = ab[:,0]*ac[:,1]-ab[:,1]*ac[:,0]
    if subdiv_vertices is not None:
        check(area.min()>=0 and area.max()<=1, "EVALUATED_OUTSIDE_1001")
        check(signed.min()>1e-12, "EVALUATED_MIRROR_OR_DEGENERATE")
        return dict(triangles=len(triangles),area_1001=float(signed.sum()/2),
                    min_area=float(signed.min()/2),**_subdivision(area,subdiv_vertices))
    # A zero-width primitive exactly at a spatial partition is in neither child.
    # Validate every primitive before the broad phase, even when the Rust
    # narrow phase is split across many batches.
    check(area.min()>=0 and area.max()<=1, "OUTSIDE_1001")
    check(signed.min()>=0, "MIRRORED")
    check(signed.min()>1e-12, "DEGENERATE")
    count = 0
    with TemporaryDirectory(dir=Path.cwd()) as temp:
        for count, ids in enumerate(_batches(triangles), 1):
            # Rust v1 SAT is exact over the original UVs up to its 1e-12 threshold.
            path = Path(temp) / f"uv-{count}.json"
            save(path, dict(uv=triangles[ids].reshape(-1,2).tolist(),
                            triangles=np.arange(len(ids)*3).reshape(-1,3).tolist()))
            info = native(core, "chart", path)
            check(info["positive"] == len(ids), "INCOMPLETE_CHART")
    return dict(triangles=len(triangles), area_1001=float(signed.sum()/2),
                batches=count, min_area=float(signed.min()/2))


def basis(mesh, target, tag, core, reference, subdiv=False):
    uv, index = target["uv"], target["slot"]
    check(uv in mesh.uv_layers, "MISSING_UV " + uv)
    loop_ids = field(mesh.loop_triangles, "loops", 3)
    owners = field(mesh.polygons, "material_index")[field(mesh.loop_triangles, "polygon_index")]
    loops = loop_ids[owners == index]
    check(len(loops), "EMPTY_SLOT " + tag)
    ids = np.unique(loops)
    coords = field(mesh.uv_layers[uv].uv, "vector", 2, np.float32)[loops]
    vertices = field(mesh.vertices, "co", 3, np.float32)[field(mesh.loops, "vertex_index")[loops]]
    a,b,c = vertices.astype(np.float64).transpose(1,0,2)
    check((np.linalg.norm(np.cross(b-a,c-a),axis=1) > 0).all(), "ZERO_AREA " + tag)
    mesh.calc_tangents(uvmap=uv)
    tan = field(mesh.loops, "tangent", 3, np.float32)[ids]
    sign = field(mesh.loops, "bitangent_sign", dtype=np.float32)[ids]
    normals = field(mesh.corner_normals, "vector", 3, np.float32)[ids]
    check(np.max(abs(np.linalg.norm(normals, axis=1)-1)) < 1e-4
          and np.max(abs(np.linalg.norm(tan, axis=1)-1)) < 1e-4
          and np.max(abs((tan*normals).sum(1))) < 1e-4 and (sign==1).all(),
          "INVALID_TANGENT_FRAME " + tag)
    match = dict(loops=digest(loops), uv=digest(coords), signs=digest(sign),
                 triangles=len(loops), corners=len(ids), normals=digest(normals))
    path = Path(tag+".f32")
    evidence = dict(match=match, tangent_sha256=digest(tan))
    if reference is None:
        with path.open("xb") as f:
            tan.tofile(f)
    else:
        check(reference["match"] == match, "CORNER_OR_UV_DRIFT " + tag)
        path = Path.cwd().parent/"white"/path
        check(sha(path)==reference["tangent_sha256"], "TANGENT_WITNESS_CHANGED")
        delta = np.max(abs(tan-np.fromfile(path, np.float32).reshape(tan.shape)))
        # MikkTSpace parallel reductions can differ in the last float32 bits.
        check(delta <= 2e-5, f"TANGENT_DRIFT {tag} {delta}")
        vertices = field(mesh.loops,"vertex_index")[loops] if subdiv else None
        evidence.update(max_tangent_delta=float(delta), chart=chart(core, coords, vertices))
    return evidence


def inventory(targets, author):
    scene = bpy.context.scene
    cs = bpy.data.colorspace
    check(cs.ocio_config_source == "BLENDER" and not cs.is_failed_opencolorio_config
          and not cs.is_missing_opencolorio_config and cs.working_space == "Linear Rec.709"
          and cs.working_space_interop_id == "lin_rec709_scene", "WORKING_COLORSPACE")
    check(not bpy.data.libraries and len(bpy.data.scenes)==1 and scene.unit_settings.scale_length==1
          and not scene.render.use_simplify and not scene.animation_data, "LOCAL_STATIC_METRE_SCENE")
    check(not any(layer.material_override for layer in scene.view_layers), "MATERIAL_OVERRIDE")
    check(all(im.packed_file for im in bpy.data.images if im.source=="FILE"), "UNPACKED_IMAGE")
    bpy.context.view_layer.update()
    deps = bpy.context.evaluated_depsgraph_get()
    selected = {t["object"] for t in targets}
    rows, used = {}, []
    for obj in scene.objects:
        if obj.type != "MESH":
            continue
        m = obj.data
        slots = [s.link for s in obj.material_slots]
        check(all(link=="DATA" for link in slots), "DATA_SLOTS_REQUIRED " + obj.name)
        base = geometry(m)
        check(all(0 <= int(i) < max(1,len(slots)) for i in base["assigned"]), "DANGLING_FACE_SLOT")
        used.extend(dict(object=obj.name, slot=int(i), faces=n) for i,n in base["assigned"].items())
        mods = [dict(name=mod.name, type=mod.type, viewport=mod.show_viewport, render=mod.show_render,
                     levels=getattr(mod,"levels",None), render_levels=getattr(mod,"render_levels",None))
                for mod in obj.modifiers]
        row = dict(mesh=m.name, parent=obj.parent.name if obj.parent else None, modifiers=mods,
                   slots=slots or ["DATA"], control=base, hidden=obj.hide_render,
                   world=[list(v) for v in obj.matrix_world], basis=[list(v) for v in obj.matrix_basis])
        if obj.name in selected:
            check(not obj.animation_data and not m.animation_data and not m.shape_keys
                  and not obj.constraints and obj.matrix_world.to_3x3().determinant()>0
                  and not obj.hide_render, "STATIC_TARGET " + obj.name)
            if author:
                check(slots, "NO_AUTHOR_SLOT " + obj.name)
            if obj.modifiers:
                evaluated = obj.evaluated_get(deps)
                check([s.material.original if s.material else None for s in evaluated.material_slots]
                      == [s.material for s in obj.material_slots], "EVALUATED_SLOTS " + obj.name)
                row["evaluated"] = geometry(evaluated.data)
                check(row["evaluated"]["assigned"].keys()==base["assigned"].keys(), "EVALUATED_FACE_SLOTS")
        rows[obj.name] = row
    cache = {}
    for t in targets:
        obj = scene.objects.get(t["object"])
        # v1 plain composition disallows a modifier on a multi-slot mesh.
        # Here control and evaluated face owners, UVs and bases are compared
        # explicitly across two files, before any material can be baked.
        if obj and obj.type=="MESH" and len(obj.material_slots)>1 and obj.modifiers:
            index = t["slot"]
            check(obj.mode=="OBJECT" and not obj.data.is_editmode and obj.instance_type=="NONE"
                  and not obj.is_evaluated and obj.data.users==1 and not obj.override_library
                  and not obj.data.override_library and len(obj.material_slots)==len(obj.data.materials),
                  "PRIVATE_SUBSURF_MESH_REQUIRED")
            check(index<len(obj.material_slots) and str(index) in rows[obj.name]["control"]["assigned"],
                  "INVALID_OR_UNUSED_SLOT")
            slot = obj.material_slots[index]
            check(slot.material==obj.data.materials[index] and
                  (not slot.material or slot.material.users-int(slot.material.use_fake_user)==1),
                  "PRIVATE_DATA_SLOT_REQUIRED")
            check(all(m.type=="SUBSURF" and m.show_viewport and m.show_render
                      and m.levels==m.render_levels for m in obj.modifiers), "MULTI_STATIC_SUBSURF_ONLY")
            _check_consumers(obj,scene,plain=True)
        else:
            check_target(obj,t["slot"],plain=True,face_cache=cache)
        check(t["uv"] in obj.data.uv_layers, "MISSING_UV " + t["uv"])
        if author:
            check(obj.material_slots[t["slot"]].material, "EMPTY_AUTHOR_MATERIAL")
    return dict(meshes=rows, used=sorted(used,key=lambda r:(r["object"],r["slot"])),
                scene=scene.name, units=scene.unit_settings.system)


def compare(white, candidate):
    check(white["meshes"].keys()==candidate["meshes"].keys(), "OBJECT_SET_DRIFT")
    for name, row in white["meshes"].items():
        actual = candidate["meshes"][name]
        for key, value in row.items():
            if actual.get(key)!=value:
                fields = [k for k in value if value[k]!=actual.get(key,{}).get(k)] if isinstance(value,dict) else []
                raise ValueError(f"WHITE_DRIFT {name} {key} {fields}")
    check(white==candidate, "WHITE_SCENE_DRIFT")


def frames(targets, core, reference):
    deps = bpy.context.evaluated_depsgraph_get()
    results = []
    for i,t in enumerate(targets):
        obj = bpy.context.scene.objects[t["object"]]
        meshes = {"control":obj.data}
        if obj.modifiers:
            meshes["evaluated"] = obj.evaluated_get(deps).data
        results.append({key:basis(mesh,t,f"t{i:03}_{key}",core,
                                  reference[i][key] if reference is not None else None,
                                  key=="evaluated" and all(m.type=="SUBSURF" for m in obj.modifiers))
                        for key,mesh in meshes.items()})
    return results
