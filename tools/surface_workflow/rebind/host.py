"""Work-copy only Blender adapter. The two authoring helpers are also used by the trial."""
import json
from pathlib import Path
from copy import deepcopy

import bpy

from .. import studio, lineage
from ..host.isolation import check_target
from ..jobs import digest, encode, require, read, write, sha, Runtime, Failure
from . import IDENTITY, LOG, PLANES, REBIND, INHERITED_MATERIAL, stages, project, compose


def save_new(path):
    require(not path.exists() and path.is_absolute() and bpy.app.background and not bpy.app.online_access,
            "require new destination and isolated offline host")
    bpy.context.preferences.filepaths.save_version = 0
    require("FINISHED" in bpy.ops.wm.save_as_mainfile(filepath=str(path), copy=True,
            compress=True, relative_remap=False, check_existing=True), "save failed")


def contract(obj, slot, spec):
    return dict(schema="surface.rebind.anchor.v1", slot=slot, object=obj.name,
                link=obj.material_slots[slot].link, mesh=obj.data.name, uv=spec["uv"],
                size=spec["size"], bindings=spec["bindings"], anchor=spec["anchor"],
                anchors=spec["anchors"], site=spec.get("site","grip.mask"))


def write_log(obj, body, events, provenance):
    require(LOG not in obj and LOG+"_sha256" not in obj, "target already has a correction record")
    text = bpy.data.texts.new(obj.name + " · Grip strokes")
    text.use_fake_user = False
    data = dict(schema="surface.rebind.events.v1", owner=body["target"],
                geometry=digest(body["geometry"]), fields=digest(body["fields"]),
                events=events, provenance=provenance)
    text.write(json.dumps(data, ensure_ascii=False, allow_nan=False, indent=1))
    obj[LOG] = text
    obj[LOG+"_sha256"] = digest(data)
    return digest(data)


def read_log(obj, body):
    text = obj[LOG]
    require(text.users == 1 and not text.library and not text.filepath and not text.use_module,
            "missing private event text")
    data = lineage.decode(text.as_string())
    require(data["schema"]=="surface.rebind.events.v1" and digest(data)==obj[LOG+"_sha256"]
            and data["owner"]==body["target"] and data["geometry"]==digest(body["geometry"])
            and data["fields"]==digest(body["fields"]), "stroke owner or content changed")
    return data

def _native(root):
    return Runtime(bpy.app.binary_path, root, 120)


def _object(path, expected, name, slot):
    require(Path(bpy.data.filepath).resolve()==Path(path).resolve() and
            sha(path)==expected, "different source file")
    bpy.context.view_layer.update()
    obj = bpy.context.scene.objects.get(name)
    check_target(obj,slot)
    require(not bpy.data.libraries and bpy.context.scene.unit_settings.scale_length==1 and
            not any(i.source=="FILE" and not i.packed_file for i in bpy.data.images),
            "require local packed metre project")
    return obj


def _profile(obj, slot, spec):
    require(set(spec) <= {"uv","size","bindings","anchor","anchors","parameters","site",
                          "mode","preset","probes"} and spec.get("preset","mask.grip@1")=="mask.grip@1",
            "unsupported grip profile")
    require(set(spec["bindings"])=={"add","erase","guard","contact","coverage"} and
            len(set(spec["bindings"].values()))==5 and len(spec["anchors"])==1,
            "need five distinct fields and one anchor")
    require(lineage.decode(obj[IDENTITY])==contract(obj,slot,spec), "unregistered target contract")
    require(set(spec.get("parameters",{})) <= {"strength","falloff","enabled"},
            "unsupported grip parameters")
    for k in PLANES:
        attr=obj.data.attributes[spec["bindings"][k]]
        require(attr.domain=="CORNER" and attr.data_type=="FLOAT", "require CORNER FLOAT corrections")
    require(all(p.loop_total==3 for p in obj.data.polygons if p.material_index==slot),
            "only frozen triangular polygons")
    return studio._extract(obj,slot,spec)


def _grip(rt, body, dest=None):
    args = deepcopy(body)
    if dest:
        dest.mkdir()
        args["exports"]={k:str(dest/(k+".png")) for k in
                         ("contact","guard","coverage","baseline","weight","add","erase")}
    result=rt.native("grip",body=args)
    require(result["state"]=="ready" and result["can_run"], str(result.get("issues")))
    return result


def _simple_material(m):
    if not m:
        return None
    def default(socket):
        val=getattr(socket,"default_value",None)
        if val is None or type(val) in (bool,float,str,int):
            return val
        return list(val)
    t = m.node_tree
    return dict(name=m.name, users=m.users, color=list(m.diffuse_color), metallic=m.metallic,
                roughness=m.roughness, nodes=sorted(
                    (n.name,n.type,[default(p) for p in n.inputs]) for n in t.nodes) if t else [],
                links=sorted((l.from_node.name,l.from_socket.identifier,l.to_node.name,
                              l.to_socket.identifier) for l in t.links) if t else [])


def other_slots(obj, slot):
    """Trial-level evidence including DATA hidden by OBJECT assignment and other consumers."""
    out={}
    mats={}
    for ob in bpy.context.scene.objects:
        if ob.type!="MESH":
            continue
        for i,s in enumerate(ob.material_slots):
            if ob==obj and i==slot:
                continue
            if s.material:
                mats[s.material.name]=_simple_material(s.material)
            out[f"{ob.name}/{i}"]=dict(link=s.link, material=s.name, data=ob.data.materials[i].name
                  if ob.data.materials[i] else None, faces=[p.index for p in ob.data.polygons
                                                          if p.material_index==i])
    behind=obj.data.materials[slot] if obj.material_slots[slot].link=="OBJECT" else None
    return dict(slots=len(out), assignments_sha256=digest(out), materials=mats,
                faces=sum(p.material_index!=slot for p in obj.data.polygons),
                underlying=_simple_material(behind))


def snapshot(root, source):
    """Cold source verification. A complete immutable recovery set precedes any new binding."""
    receipt = source["receipt"]
    slot = source["slot"]
    obj = _object(receipt["candidate"], receipt["candidate_sha256"], source["object"], slot)
    rt = _native(root)
    current = studio._actual(rt,obj,slot)
    mat = obj.material_slots[slot].material
    report = receipt["report"]
    require(report["independent_reopen"] and report["family"]==current["family"] and
            report["instance"]==current["surface"]["instance_id"] and
            report["weight"]==current["weight"] and
            report["pixels_sha256"]==current["surface"]["pixels_sha256"],
            "receipt does not match opened source")
    author = studio._load(mat)
    recipe = author["base"]
    require(not recipe["images"] and not recipe["unbound"] and len(recipe["layers"])==1
            and all(x["source"]["kind"]=="constant" for x in recipe["layers"][0]["inputs"]),
            "only constant base plus grip")
    spec = author["grip"]
    body = _profile(obj,slot,spec)
    journal = read_log(obj,body)
    raw = studio._old_sources(mat,author,root)
    studio._validate_prior(rt,obj,slot,raw,author,current["surface"],root)
    grip = _grip(rt,body,root/"maps")
    require(author["family"]["record"]["binding"]["mapping_sha256"]==grip["local"]["mapping"],
            "old family mapping drifted")
    require(sha(receipt["candidate"])==receipt["candidate_sha256"], "source changed during inspection")
    saved = dict(source=source,author=author,journal=journal,body=body,grip=grip,
                 others=other_slots(obj,slot),active=obj.data.uv_layers.active.name,
                 render=next(l.name for l in obj.data.uv_layers if l.active_render))
    return write(root/"snapshot.json",saved)


def _retained(path, expected):
    old=read(path,expected)
    for row in old["grip"]["maps"].values():
        if "path" in row:
            require(Path(row["path"]).parent==path.parent/"maps" and sha(row["path"])==row["sha256"],
                    "retained source plane changed")
    receipt=old["source"]["receipt"]
    require(sha(receipt["candidate"])==receipt["candidate_sha256"], "retained project changed")
    return old


def _correspond(rt, executable, old, obj, slot, target, chart):
    spec=target["grip"]
    require(not obj.material_slots[slot].material and LOG not in obj and LOG+"_sha256" not in obj,
            "occupied recipient")
    body=_profile(obj,slot,spec)
    require(digest(body["geometry"])==target["geometry"] and digest(body["fields"])==target["fields"],
            "recipient geometry, assignment or fields changed")
    require(all(v.value==0 for k in PLANES for v in
                obj.data.attributes[spec["bindings"][k]].data), "recipient corrections exist")
    original=old["author"]["grip"]
    require(spec["anchor"]==original["anchor"] and spec["bindings"]==original["bindings"] and
            spec.get("site","grip.mask")==original.get("site","grip.mask") and
            spec.get("parameters",{}).get("enabled",True)==
            original.get("parameters",{}).get("enabled",True), "changed anchor, binding or site")
    f=studio.family.check(studio._family_call(rt),old["author"]["family"])
    copies=stages(f["record"])
    require(spec.get("mode","independent")==copies["modes"]["mask"],"mask mode changed")
    mapped=project(executable,old["body"],body,old["journal"]["events"],chart)
    for k in PLANES:
        body["fields"][k]["values"]=mapped["fields"][k]
    body.setdefault("parameters",{}).update(strength=f["strength"],falloff=f["falloff"])
    result=_grip(rt,body)
    prior=old["grip"]["local"]
    new=result["local"]
    checked={k:[prior["strokes"][k]["raw_sha256"],new["strokes"][k]["raw_sha256"]] for k in PLANES}
    evidence={"from":prior["mapping"],"to":new["mapping"],"checked":checked}
    # A transfer checks the donor stroke identity, the resulting fresh v2 instance
    # subsequently receives its own ID. Neither process edits the donor.
    validated=_grip(rt,dict(body,instance=prior["instance"],prior=prior,rebind=evidence))
    require(result["maps"]==validated["maps"],"grip validation drift")
    binding=deepcopy(f["record"]["binding"])
    binding.update(target=studio.family._id(obj.name),mapping_sha256=new["mapping"])
    proof=dict(raster=digest([old["author"]["map_hashes"]["coverage"],
                             result["maps"]["coverage"]["raw_sha256"],digest(chart)]),
               **{"payload.grip":digest([contract(obj,slot,spec),evidence,mapped["proofs"]])})
    action=dict(op="rebind",binding=binding,verified=proof)
    lineage_check=rt.native("lineage",body=lineage.apply_request(f,edits=[action]))
    require(lineage_check["state"]=="ready" and lineage_check["record"]["binding"]==binding,
            "lineage correspondence blocked")
    # The generic rebind result still has the OLD raster. Discard it. The target
    # is composed from its own coverage and current geometry. Compare again cold.
    evidence.update(chart_sha256=digest(chart),events=mapped["proofs"],lineage=action,
                    lineage_parent=lineage_check["parent_sha256"],source_instance=prior["instance"],
                    new_instance=new["instance"],parents=mapped["parents"],children=mapped["children"])
    return body, mapped, result, evidence, copies


def preflight(root, plan):
    """Read-only preflight. The caller freezes the snapshot, chart and binary digests."""
    source=Path(plan["snapshot"])
    old=_retained(source,plan["snapshot_sha256"])
    require(REBIND.resolve()==REBIND and sha(REBIND)==plan["engine_sha256"],"unrecognized rebind engine")
    # Input is already frozen by the caller. Never take a chart from the donor's Text.
    chart=plan.get("chart")
    try:
        target=plan["target"]
        slot=target["slot"]
        obj=_object(target["source"],target["sha256"],target["object"],slot)
        require(INHERITED_MATERIAL not in bpy.data.materials, "inherited material already exists")
        require(chart and digest(chart)==plan["chart_sha256"], "missing or stale correspondence")
        body, mapped, expected, evidence, copies=_correspond(_native(root),REBIND,old,obj,slot,target,chart)
        return dict(state="ready",body=body,mapped=mapped,expected=expected,evidence=evidence,copies=copies)
    except (KeyError,ValueError,RuntimeError,IndexError,TypeError,Failure) as e:
        return dict(state="blocked",reason=str(e),writes=0,
                     retain=dict(path=str(source),sha256=plan["snapshot_sha256"],
                                 strokes=old["grip"]["local"]["strokes"],
                                 receipt=old["source"]["receipt"]["candidate_sha256"]),
                     pending=[dict(id=data["id"],op=data["op"],faces=len(data["faces"]))
                              for data in old["journal"]["events"]])


def transfer(root, plan):
    """Recheck before writing. Use a fresh directory and disposable Blender process."""
    require(not any((root/n).exists() for n in
            ("pending.json","staged.json","maps","prepared.blend","compose.request.json")),
            "staging directory already used")
    checked=preflight(root,plan)
    if checked["state"]!="ready":
        write(root/"pending.json",checked)
        return checked
    body, mapped, expected, evidence, copies=(checked[k] for k in
            ("body","mapped","expected","evidence","copies"))
    source=Path(plan["snapshot"])
    old=_retained(source,plan["snapshot_sha256"])
    target=plan["target"]
    slot=target["slot"]
    obj=_object(target["source"],target["sha256"],target["object"],slot)
    rt=_native(root)
    before=other_slots(obj,slot)
    spec=deepcopy(target["grip"])
    spec["parameters"]=body["parameters"]
    for k in PLANES:
        attr=obj.data.attributes[spec["bindings"][k]]
        for face,values in zip(body["geometry"]["triangles"],mapped["fields"][k],strict=True):
            for j,value in zip(obj.data.polygons[face["face"]].loop_indices,values,strict=True):
                attr.data[j].value=value
    obj.data.update()
    actual=_profile(obj,slot,spec)
    require(actual==body,"stored corner projection differs from validated surface")
    result=_grip(rt,actual,root/"maps")
    require(all(row["raw_sha256"]==result["maps"][key]["raw_sha256"]
                for key,row in expected["maps"].items()),"projected raster differs")
    stamp=write_log(obj,actual,mapped["events"],evidence)
    require(before==other_slots(obj,slot),"unrelated slot changed")
    _retained(source,plan["snapshot_sha256"])
    require(sha(target["source"])==target["sha256"],"target changed during planning")
    path=root/"prepared.blend"
    save_new(path)
    recipe=deepcopy(old["author"]["base"])
    recipe["uv"]=spec["uv"]
    values=copies["values"]
    spec["parameters"].update(strength=values["strength"],falloff=values["falloff"])
    draft=compose(path,obj.name,slot,INHERITED_MATERIAL,recipe,spec,copies["modes"],
                  values["roughness"],"private-base")
    write(root/"compose.request.json",draft)
    staged=dict(state="staged",expected=expected,stamp=stamp,others=before,evidence=evidence,
                snapshot_sha256=plan["snapshot_sha256"],next_edit=copies,prepared_sha256=sha(path))
    write(root/"staged.json",staged)
    return staged
