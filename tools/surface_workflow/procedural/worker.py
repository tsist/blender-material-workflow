"""Offline subprocess only. Build in RAM for plan, save only after exact replay."""
import os
from pathlib import Path
import sys
import traceback
sys.dont_write_bytecode = True

import bpy
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
import surface_workflow
from surface_workflow.jobs import Runtime, digest, read, require, sha, write
from surface_workflow.procedural import contract, geometry, graph, record
from surface_workflow.rebind.host import save_new


def open_ref(ref):
    require(sha(ref["source"]) == ref["expected_sha256"], "input changed")
    require("FINISHED" in bpy.ops.wm.open_mainfile(filepath=ref["source"], load_ui=False, use_scripts=False),
            "open failed")
    return geometry.target(ref)


def summary(data, binding, changes):
    spec = data["recipe"]
    uv = spec["uv"]
    return dict(object=binding["local"]["object"], slot=binding["local"]["slot"],
                material=data["material"], instance_id=data["instance_id"], record_sha256=digest(data),
                recipe=spec, history=data["history"], binding=binding, changes=changes,
                refresh_required=binding != data["binding"], native=data["native"],
                channels=data["channels"], routes=data["routes"], compiled_sha256=data["compiled_sha256"],
                exchange=dict(bound_uv=uv, standard_maps=False, requires_assembly_validation=bool(uv),
                              native_only=uv is None))


def prior(ref, rt, expected, *, refresh=False, strength=False):
    obj, mat = open_ref(ref)
    data, binding, changes = record.observe(obj, ref["slot"], mat, expected,
                                           allow_transform=refresh, allow_strength=strength)
    paths = record.unpack(mat, data["recipe"], Path.cwd())
    compiled = rt.native("procedural", body=dict(recipe=data["recipe"], paths=paths))
    require(digest(compiled) == data["compiled_sha256"], "different program or compiler")
    return obj, mat, paths, data, binding, changes


def process(p, rt, intent):
    op = p["op"]
    index = p["slot"]
    if op in ("inspect","verify"):
        inspect = op == "inspect"
        obj, mat, _, data, binding, changes = prior(p, rt, p.get("expected_record"),
                                                    refresh=inspect, strength=inspect)
        return dict(target=summary(data,binding,changes), protected=geometry.inventory(obj,index))
    e = p["edit"]
    action, name = e["op"], e["name"]
    history = []
    if action == "create":
        obj, mat = open_ref(p)
        paths, recipe, event = e["paths"], e["recipe"], dict(op=action)
    else:
        donor = e.get("donor",p)
        obj, mat, paths, old, bound, changes = prior(donor,rt,e.get("expected_record",donor.get("expected_record")),
                                                     refresh=action=="refresh", strength=action=="adopt")
        if action == "refresh":
            require(bound != old["binding"], "nothing to refresh")
        recipe,event = contract.edit_recipe(old["recipe"], paths, e, changes)
        history = old["history"]
        event.update(parent_instance=old["instance_id"], parent_record=digest(old),
                     parent_source=donor["expected_sha256"], parent_binding=digest(old["binding"]))
        if action == "reuse":
            obj, mat = open_ref(p)
    require(name not in bpy.data.materials, "material name in use")
    protected = geometry.inventory(obj,index)
    compiled = rt.native("procedural",body=dict(recipe=recipe, paths=paths))
    binding = geometry.binding(obj,index,recipe)
    event.update(intent=intent, input_sha256=p["expected_sha256"],
                 binding_sha256=digest(binding), recipe_sha256=digest(recipe))
    require(len(history) < 512, "history limit")
    new = graph.make(name, recipe, paths, compiled, binding)
    observed = record.native(new,recipe)
    require(observed["uv_nodes"] == ([recipe["uv"]] if recipe["uv"] else []), "UV route changed")
    data = dict(schema=record.SCHEMA, material=name, recipe=recipe, history=history+[event],
                instance_id=intent[:32], binding=binding, native=observed, compiled_sha256=digest(compiled),
                channels=sorted(compiled["graph"]["outputs"]),routes=compiled["graph"]["steps"])
    record.store(new,data)
    report = dict(target=summary(data,binding,{}), protected=protected)
    if op == "run":
        require(digest(report) == p["plan_sha256"], "plan changed before assignment")
        if not obj.material_slots:
            obj.data.materials.append(new)
        else:
            obj.data.materials[index] = new
        require(obj.material_slots[index].material == new and new.users == 1, "assignment failed")
        if mat:
            record.retire(mat,new,e.get("change",{}))
        record.observe(obj,index,new,digest(data))
        require(geometry.inventory(obj,index) == protected, "non-target change before save")
        save_new(Path.cwd()/"candidate.blend")
    return report


def run(job):
    require(bpy.app.background and bpy.app.version == (5,3,0) and bpy.app.build_hash == b"02f0899d78e3"
            and not bpy.app.online_access and not bpy.context.preferences.filepaths.use_scripts_auto_execute
            and Path(surface_workflow.__file__).resolve().parent == HERE.parent
            and Path(record.__file__).resolve() == HERE/"record.py", "unexpected host or module")
    rt = Runtime(bpy.app.binary_path,Path.cwd(),job["timeout"])
    surface_workflow.register()
    try:
        result = process(job["request"],rt,job["intent"])
    finally:
        surface_workflow.unregister()
    return dict(result=result, native=rt.timings, pid=os.getpid(), module=str(HERE))


if __name__ == "__main__":
    key, = sys.argv[sys.argv.index("--")+1:]
    folder = Path.cwd()
    try:
        result = dict(ok=True, **run(read(folder/"job.json",key)))
    except Exception as exc:
        traceback.print_exc()
        result = dict(ok=False, error=f"{type(exc).__name__}: {exc}")
    stamp = write(folder/"result.json",dict(job_sha256=key,**result))
    print("SURFACE_PROCEDURAL "+stamp,flush=True)
