"""Surface v2 host bridge. Only the existing ledger grants permission to write a candidate."""
from copy import deepcopy
import base64
import json
from pathlib import Path
import zlib

from .. import layers, grip
from ..jobs import Runtime, digest, lock, read, require, sha, write
from ..host.isolation import check_target
from . import family, retouch

EDIT = "surface_studio_edit"
HASH = "surface_studio_sha256"
LOCAL_COPY = "surface_portable_local_v1"


def _local_origin(mat, record, instance):
    """Keep the original restriction on derived instances, without claiming a fresh package."""
    if LOCAL_COPY not in mat and "local_origin" not in record:
        return None
    from ..portable.guard import POLICY, decode, encode, hashed, keys, trace_check
    first = LOCAL_COPY in mat
    require(first != ("local_origin" in record), "ambiguous local provenance")
    origin = decode(mat[LOCAL_COPY]) if first else record["local_origin"]
    keys(origin, "schema policy source_sha256 trace instance family upstream_family_sha256")
    family_id = record["family"]["record"]["instance_id"]
    require(origin["schema"] == "surface.portable.local.v1" and
            encode(origin["policy"]) == encode(POLICY) and
            origin["family"] == family_id and (not first or origin["instance"] == instance),
            "invalid restricted material origin")
    hashed(origin["source_sha256"])
    hashed(origin["upstream_family_sha256"])
    trace = origin["trace"]
    definition = trace["definition"]
    trace_check(trace, dict(object=record["geometry"]["object"], route=definition["route"],
                            definition_sha256=definition["sha256"], trace_sha256=digest(trace)))
    return origin


def _portable(record):
    """Keep ordinary metadata readable and never write an 8 MiB hex line into Blender Text."""
    data = deepcopy(record)
    if data["family"]:
        raster = data["family"]["record"]["raster"]
        pixels = bytes.fromhex(raster.pop("base_hex"))
        coded = base64.b64encode(zlib.compress(pixels, 3)).decode("ascii")
        raster["zlib_r8"] = [coded[i:i+512] for i in range(0, len(coded), 512)]
    return json.dumps(data, ensure_ascii=False, allow_nan=False, indent=1)


def _load(mat):
    text = mat[EDIT]
    require(text.users == 1 and not text.filepath and not text.use_module and not text.library,
            "shared or unsafe studio record")
    record = json.loads(text.as_string())
    if record["family"]:
        raster = record["family"]["record"]["raster"]
        if "zlib_r8" in raster:
            n = raster["width"] * raster["height"]
            require(0 < n <= 4194304 and "base_hex" not in raster, "invalid embedded raster")
            compressed = base64.b64decode("".join(raster.pop("zlib_r8")), validate=True)
            decoder = zlib.decompressobj()
            pixels = decoder.decompress(compressed, n+1)
            require(len(pixels)==n and decoder.eof and not decoder.unused_data, "invalid raster size")
            raster["base_hex"] = pixels.hex()
    require(record["schema"] == "surface.studio.v1" and mat[HASH] == digest(record),
            "author data changed")
    return record


def _summary(f):
    if not f:
        return None
    result = {k:v for k,v in f.items() if k != "record"}
    for site in ("material", "mask"):
        station = f["record"][site]
        result[site] = dict(mode=station["mode"], revision=station["base"]["definition"]["revision"],
                            pins=sorted(station["pins"]))
    return result


def inspect(mat, obj=None, index=None):
    s = layers.inspect_material(mat)
    if EDIT in mat:
        try:
            record = _load(mat)
            require(record["layer_sha256"] == s["edit_sha256"], "layer record changed")
            s["family"] = _summary(record["family"])
            s["weight"] = record["weight"]
            if record["grip"] is None and record["family"] is None:
                s["author_sha256"] = mat[HASH]
                s["recipe_revision"] = record["base"]["revision"]
                if "parent" in record:
                    s["parent"] = record["parent"]
            origin = _local_origin(mat, record, s["instance_id"])
            if origin:
                s["local_origin"] = origin
            s["geometry_checked"] = False
            if obj is not None:
                geo = _geometry(obj,index,record["base"]["uv"],record.get("geometry"))
                if record.get("geometry") is not None:
                    require(geo == record["geometry"], "geometry or UV changed")
                if record["grip"] is not None:
                    require(digest(_extract(obj,index,record["grip"])) == record["source_digest"],
                            "grip source or face attributes changed")
                s["geometry_checked"] = "geometry" in record
        except Exception as error:
            s["issues"].append("studio:" + str(error))
    return s


def _geometry(obj, index, uv, reference=None):
    mesh = obj.data
    state = dict(object=obj.name, mesh=mesh.name, slot=index, uv=uv,
                 link=obj.material_slots[index].link if obj.material_slots else "DATA",
                 topology_uv_sha256=_mesh_hash(mesh, uv), world=[list(row) for row in obj.matrix_world])
    if any(m.show_viewport or m.show_render for m in obj.modifiers):
        import bpy
        deps = bpy.context.evaluated_depsgraph_get()
        evaluated = obj.evaluated_get(deps)
        actual = evaluated.data
        require(actual.polygons and all(p.material_index == index for p in actual.polygons),
                "target faces changed material after evaluation")
        require([s.material.original if s.material else None for s in evaluated.material_slots] ==
                [s.material for s in obj.material_slots],
                "evaluated material assignment differs")
        enabled = [m for m in obj.modifiers if m.show_viewport or m.show_render]
        bevel = (len(enabled) == 1 and enabled[0].type == "BEVEL" and enabled[0].material == -1
                 and enabled[0].show_render and enabled[0].show_viewport
                 and not obj.animation_data and not mesh.animation_data and not mesh.shape_keys
                 and not bpy.context.scene.render.use_simplify)
        # Legacy records without a reference still require byte-for-byte equality.
        if bevel and (reference is None or "bevel_uv_f32" in reference):
            from .evaluated import reference as verify_uv
            from array import array
            require(uv in actual.uv_layers, "missing evaluated UV")
            values = array("f", [0]) * (2 * len(actual.uv_layers[uv].uv))
            actual.uv_layers[uv].uv.foreach_get("vector", values)
            pinned, evidence = verify_uv(values, bevel, (reference or {}).get("bevel_uv_f32"))
            if evidence is not None:
                state["bevel_uv_f32"] = evidence
            state["evaluated_sha256"] = _mesh_hash(actual, uv, pinned)
        else:
            state["evaluated_sha256"] = _mesh_hash(actual, uv)
    if reference is not None:
        require(state == reference, "geometry or UV changed")
    return state


def _mesh_hash(mesh, uv, pinned=None):
    require(uv in mesh.uv_layers, "missing UV: " + uv)
    from array import array
    import hashlib
    h = hashlib.sha256()
    for collection, attr, n, code in ((mesh.vertices, "co", 3, "f"), (mesh.loops, "vertex_index", 1, "i"),
                (mesh.polygons,"loop_start",1,"i"),(mesh.polygons,"material_index",1,"i"),
                (mesh.uv_layers[uv].uv, "vector", 2, "f")):
        if attr == "vector" and pinned is not None:
            h.update(pinned)
            continue
        values = array(code, [0]) * (len(collection)*n)
        collection.foreach_get(attr, values)
        h.update(values.tobytes())
    return h.hexdigest()


def _others(obj,index):
    result = {}
    import bpy
    for item in bpy.data.objects:
        if item.type != "MESH":
            continue
        for i, s in enumerate(item.material_slots):
            if obj == item and i == index:
                continue
            mat=s.material
            if mat:
                value = dict(name=mat.name, users=mat.users)
                if "surface_layers_edit" in mat:
                    value["report"]=inspect(mat)
                elif "surface_edit" in mat:
                    from ..host import inspect_material
                    value["report"]=inspect_material(mat)
                result[f"{item.name}/{i}"]=digest(value)
    return result


def _extract(obj, index, spec):
    body=grip.extract(obj,index,spec)
    # Material assignment is the output, not part of the physical correspondence.
    body["target"]["material"]=None
    invalid=[]
    for role in ("contact","guard"):
        name=spec["bindings"].get(role)
        attr=obj.data.attributes.get(name) if name else None
        if not attr or attr.domain!="FACE" or attr.data_type not in ("BOOLEAN","INT","FLOAT") or any(
                p.value not in (0,1) for p in attr.data):
            invalid.append(role)
    require(not invalid, "missing or invalid binary FACE attributes: "+", ".join(invalid))
    return body


def _old_sources(mat, record, root):
    """Unpack into private staging by digest. Never follow paths carried by the source project."""
    stack, = [n for n in mat.node_tree.nodes if n.get("sl_key")=="stack"]
    images={n.image["sl_image"]:n.image for n in stack.node_tree.nodes if n.type=="TEX_IMAGE"}
    paths={}
    for row in record["base"]["images"]:
        key=row["id"]
        p=root / ("input-"+str(len(paths))+".png")
        with p.open("xb") as f:
            f.write(images[key].packed_file.data)
        require(sha(p)==row["sha256"], "embedded image changed")
        paths[key]=str(p)
    return dict(op="layers.prepare",recipe=record["base"],paths=paths)


def _family_call(rt):
    return lambda body:rt.native("lineage",body=body)


def _validate_prior(rt, obj, index, raw, previous, prior, root):
    """Require the actual old graph and mask to be derivable from their saved inputs."""
    spec = previous["grip"]
    f = previous["family"]
    params = spec.get("parameters", {})
    require(params.get("strength", 1) == f["strength"] and params.get("falloff", 3) == f["falloff"],
            "stored grip parameters differ from family")
    body = _extract(obj, index, spec)
    require(digest(body) == previous["source_digest"], "geometry or local fields changed, rebind required")
    body["exports"] = {k:str(root/("previous-"+k+".png")) for k in ("weight","coverage")}
    result = rt.native("grip",body=body)
    require(result["state"] == "ready" and result["can_run"], "old grip cannot be reconstructed")
    maps = result["maps"]
    gate = dict(layer="grip",contact=spec["bindings"]["contact"],guard=spec["bindings"]["guard"])
    require(previous["gate"] == prior["face_gate"] == gate
            and previous["weight"] == maps["weight"]["sha256"] == prior["images"]["gripWeight"]["sha256"]
            and previous["map_hashes"] == {k:v["raw_sha256"] for k,v in maps.items()}
            and f["record"]["raster"] == rt.native("raster", image=maps["coverage"]),
            "old gate, coverage or weight differs from actual graph")
    request = layers.with_final_weight(raw, image_id="gripWeight", layer_id="grip",
                path=maps["weight"]["path"], sha256=previous["weight"], size_px=spec["size"],
                uv=spec["uv"], registration=raw["recipe"]["registration"], target=f["roughness"])
    require(rt.native("layers",body=request)["recipe"]["sha256"] == prior["recipe_sha256"],
            "old layer graph differs from stored source recipe")


def _compile(rt, obj, index, request, root, intent, *, reference=None):
    import bpy
    old=obj.material_slots[index].material if obj.material_slots else None
    edit=request["edit"]
    require((old.name if old else None)==request["expected_material"], "target material differs")
    require(edit["name"] not in bpy.data.materials, "new candidate material name already exists")
    current=None
    previous=None
    binding=None
    if edit["op"]=="compose":
        raw=edit["layers"]
        spec=deepcopy(edit.get("grip"))
        if spec is not None:
            spec.setdefault("mode",edit.get("modes",{}).get("mask","independent"))
    else:
        require(old and old.is_editable and not old.library and not old.asset_data and
                old.users-int(old.use_fake_user)==1, "expected a private material")
        prior=inspect(old,obj,index)
        require(not prior["issues"] and not prior["changes"], "unresolved native edits")
        previous=_load(old)
        spec=deepcopy(previous["grip"])
        if edit["op"]=="retouch":
            require(spec is None and previous["family"] is None, "use revise for grip instances")
            raw,binding,snapshot,parent=retouch.prepare(rt,obj,index,old,previous,prior,request,
                                                       _old_sources(old,previous,root),root)
        else:
            f=previous["family"]
            require(f and f["record_sha256"]==edit["expected_record"], "stale or missing family")
            raw=_old_sources(old,previous,root)
            _validate_prior(rt,obj,index,raw,previous,prior,root)
            current=family.revise(_family_call(rt),f,edit.get("edits",[]),edit.get("upgrades",{}))
    base=deepcopy(raw["recipe"])
    geo=_geometry(obj,index,base["uv"],reference if reference is not None
                  else (previous or {}).get("geometry"))
    gate=weight=source_digest=None
    map_hashes={}
    if spec is not None:
        require(isinstance(spec,dict) and not any(k in spec for k in
                ("exports","coverage_png","instance","prior","rebind")), "untrusted grip input")
        if current:
            spec.setdefault("parameters",{}).update(strength=current["strength"],falloff=current["falloff"])
        body=_extract(obj,index,spec)
        source_digest=digest(body)
        body["exports"]={k:str(root/(k+".png")) for k in
                         ("coverage","weight","baseline","contact","guard","add","erase")}
        result=rt.native("grip",body=body)
        require(result["state"]=="ready" and result["can_run"], str(result["issues"]))
        mapping=result["local"]["mapping"]
        maps=result["maps"]
        if current is None:
            raster=rt.native("raster",image=maps["coverage"])
            current=family.bind(_family_call(rt),instance=intent,target=obj.name,mapping=mapping,
                                spec=spec,roughness=edit["target_roughness"],modes=edit.get("modes",{}),
                                raster=raster)
        require(current["record"]["binding"]["mapping_sha256"]==mapping and
                current["record"]["raster"]["source_sha256"]==maps["coverage"]["sha256"],
                "mapping or coverage changed")
        gate=dict(layer="grip",contact=spec["bindings"]["contact"],guard=spec["bindings"]["guard"])
        weight=maps["weight"]["sha256"]
        raw=layers.with_final_weight(raw,image_id="gripWeight",layer_id="grip",path=maps["weight"]["path"],
                  sha256=weight,size_px=spec["size"],uv=spec["uv"],registration=base["registration"],
                  target=current["roughness"])
        map_hashes={k:v["raw_sha256"] for k,v in maps.items()}
    if binding is None:
        binding=rt.native("layers",body=raw)
    recipe=binding["recipe"]
    require("roughness" in recipe["outputs"] and "base_color" in recipe["outputs"],
            "composed diagnostic requires base_color and roughness")
    summary=dict(geometry=geo,others=_others(obj,index),files=binding["files"],weight=weight,
                 gate=gate,recipe_sha256=recipe["sha256"],routes=sorted(recipe["consumers"]),
                 family=_summary(current),map_hashes=map_hashes,source_digest=source_digest,
                 unbound=base["unbound"])
    record=dict(schema="surface.studio.v1",geometry=geo,base=base,grip=spec,weight=weight,source_digest=source_digest,
                family=current,gate=gate,map_hashes=map_hashes)
    if previous and "local_origin" in prior:
        summary["local_origin"] = record["local_origin"] = prior["local_origin"]
    if edit["op"]=="retouch":
        summary["prior"]=snapshot
        record["parent"]=parent
    return summary,record,binding


def _actual(rt,obj,index,*,retouched=False,cold_root=None):
    mat=obj.material_slots[index].material
    require(mat and mat.users-int(mat.use_fake_user)==1 and not mat.library, "assignment not private")
    s=inspect(mat,obj,index)
    require(not s["changes"] and not s["issues"], str(s["issues"] or s["changes"]))
    data=_load(mat)
    if data["family"]:
        family.check(_family_call(rt), data["family"])
        require(data["weight"]==s["images"]["gripWeight"]["sha256"] and s["face_gate"]==data["gate"],
                "mask not bound")
    result=dict(geometry=_geometry(obj,index,data["base"]["uv"],data.get("geometry")),others=_others(obj,index),
                material=mat.name,surface=s,weight=data["weight"],source_digest=data["source_digest"],
                family=_summary(data["family"]),author_sha256=mat[HASH])
    if retouched:
        result.update(retouch_base=data["base"],scene_sha256=retouch.scene_digest(obj,index))
        if cold_root is not None:
            retouch.validate(rt,_old_sources(mat,data,cold_root),data,s)
    return result


def process(job, root):
    import bpy
    request=job["plan"]["request"]
    obj=bpy.context.scene.objects.get(request["object"])
    index=request["slot"]
    edit=request["edit"]
    retouched=edit["op"]=="retouch"
    check_target(obj,index,plain=retouched or (edit["op"]=="compose" and edit.get("grip") is None))
    if retouched:
        require(obj.material_slots and obj.material_slots[index].link=="DATA"
                and obj.material_slots[index].material, "retouch requires an occupied DATA slot")
    require(not bpy.data.libraries and bpy.context.scene.unit_settings.scale_length==1 and
            not any(i.source=="FILE" and not i.packed_file for i in bpy.data.images),
            "expected local packed metre project")
    rt=Runtime(bpy.app.binary_path, root, 120)
    mode=job["token"]["mode"]
    bpy.context.view_layer.update()
    if mode=="verify":
        return _actual(rt,obj,index,retouched=retouched,cold_root=root)
    if mode=="observe":
        from ..observation import render
        _actual(rt,obj,index)
        return render(obj,index,Path(job["directory"]))
    summary, record, binding=_compile(rt,obj,index,request,root,job["plan"]["id"],
            reference=job["plan"]["observation"]["geometry"] if mode=="write" else None)
    if mode=="plan":
        return summary
    require(mode=="write" and summary==job["plan"]["observation"],"input drift after planning")
    dest=Path(job["attempt"])
    path=dest/"candidate.blend"
    with lock(dest/"worker.lock"):
        require(read(dest/"permit.json")==job["permit"] and not path.exists(),"stale or occupied attempt")
        mat=layers.build_material(request["edit"]["name"],binding["recipe"],binding["paths"],
                                  job["permit"]["instance_id"],face_gate=summary["gate"])
        record["layer_sha256"]=layers.inspect_material(mat)["edit_sha256"]
        text=bpy.data.texts.new(mat.name+" · Surface")
        text.use_fake_user=False
        text.write(_portable(record))
        mat[EDIT]=text
        mat[HASH]=digest(record)
        if obj.material_slots:
            old=obj.material_slots[index].material
            obj.material_slots[index].material=mat
            if retouched:
                retouch.retire(old,mat,edit["change"])
        else:
            obj.data.materials.append(mat)
        bpy.context.view_layer.update()
        actual=_actual(rt,obj,index,retouched=retouched)
        require(actual["others"]==summary["others"],"unrelated object changed")
        if retouched:
            require(actual["scene_sha256"]==summary["prior"]["scene_sha256"]
                    and actual["geometry"]==summary["geometry"], "geometry, UV or slot changed")
        bpy.context.preferences.filepaths.save_version=0
        require("FINISHED" in bpy.ops.wm.save_as_mainfile(filepath=str(path),compress=True,
                relative_remap=False,copy=True,check_existing=True),"save failed")
        write(dest/"written.json",dict(permit=job["permit"], candidate_sha256=sha(path),observation=actual))
        return actual
