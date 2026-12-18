"""One job per factory process. Never imported from a scene, preference or fixture."""
import sys
sys.dont_write_bytecode = True

from array import array
import hashlib
from pathlib import Path

import bpy
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import surface_workflow
from surface_workflow import worker
from surface_workflow.jobs import digest, read, require, sha, write
from surface_workflow.rebind import host, INHERITED_MATERIAL


def coordinates(name, uv):
    """The only UV operations here are reads. Include inactive layers and other meshes."""
    mesh = bpy.context.scene.objects[name].data
    require(uv in mesh.uv_layers, "missing requested UV layer")
    inventory = {}
    for m in bpy.data.meshes:
        layers = []
        for layer in m.uv_layers:
            values = array("f", [0]) * (len(layer.uv) * 2)
            layer.uv.foreach_get("vector", values)
            layers.append(dict(name=layer.name, loops=len(layer.uv), render=layer.active_render,
                               sha256=hashlib.sha256(values).hexdigest()))
        inventory[m.name] = dict(active=m.uv_layers.active_index, layers=layers)
    return dict(mesh=mesh.name, uv=uv, all_meshes_sha256=digest(inventory),
                meshes=len(inventory), **inventory[mesh.name])


def snapshot(root, job):
    ref = job["source"]
    before = coordinates(ref["object"], job["uv"])
    stamp = host.snapshot(root, ref)
    require(coordinates(ref["object"], job["uv"]) == before, "UV changed during snapshot")
    return dict(snapshot_sha256=stamp, uv=before)


def stage(root, job):
    plan = read(job["plan"], job["plan_sha256"])
    t = plan["target"]
    obj = host._object(t["source"], t["sha256"], t["object"], t["slot"])
    if job["material"] == INHERITED_MATERIAL or job["material"] in bpy.data.materials:
        return dict(blocked="restored material name reserved or already present: " + job["material"])
    uv = t["grip"]["uv"]
    if uv not in obj.data.uv_layers:
        return dict(blocked="missing requested UV layer: " + uv)
    before = coordinates(obj.name, uv)
    protected = host.other_slots(obj, t["slot"])
    require(("active_uv" not in t or obj.data.uv_layers.active.name == t["active_uv"]) and
            ("orientation" not in t or t["orientation"] == obj.matrix_world.to_3x3().determinant()) and
            ("protected_polygons" not in t or protected["faces"] == t["protected_polygons"]),
            "recipient inventory does not match plan")
    require(not set(t["grip"]["bindings"].values()).intersection(obj.data.uv_layers.keys()),
            "UV layer cannot be a correction field")
    check = host.preflight(root, plan)
    if check["state"] != "ready":
        write(root / "pending.json", check)
        return dict(blocked=check["reason"])
    staged = host.transfer(root, plan)
    require(staged["state"] == "staged" and check["expected"] == staged["expected"] and
            check["evidence"] == staged["evidence"] and check["copies"] == staged["next_edit"] and
            protected == staged["others"] and before == coordinates(obj.name, uv),
            "preflight/stage disagreement")
    return dict(staged_sha256=digest(staged), compose_sha256=sha(root/"compose.request.json"),
                fields={k:digest(v) for k,v in check["body"]["fields"].items()}, uv=before,
                geometry=digest(check["body"]["geometry"]), others=digest(protected))


def execute(root, job):
    token = job["token"]
    require(bpy.app.background and bpy.app.version == (5,3,0)
            and bpy.app.build_hash == b"02f0899d78e3" and not bpy.app.online_access
            and not bpy.context.preferences.filepaths.use_scripts_auto_execute,
            "unexpected Blender build or runtime")
    require(sha(token["source"]) == token["expected"], "wrong source")
    if token["mode"] in ("plan", "write", "verify"):
        # Same entry point and process-local working directory as surface run.
        worker.root = root
        surface_workflow.register()
        try:
            actual = worker.execute(job)
            uv = coordinates(job["plan"]["request"]["object"], job["uv"])
            return dict(observation=actual, uv=uv)
        finally:
            surface_workflow.unregister()
    require("FINISHED" in bpy.ops.wm.open_mainfile(filepath=token["source"], load_ui=False,
            use_scripts=False), "cannot open local source")
    if token["mode"] == "stage":
        return stage(root, job)
    require(token["mode"] in ("donor", "cold"), "unknown transfer step")
    return snapshot(root, job)


if __name__ == "__main__":
    key, = sys.argv[sys.argv.index("--") + 1:]
    dest = Path.cwd()
    spec = read(dest / "job.json", key)
    data = execute(dest, spec)
    stamp = write(dest / "result.json", dict(job_sha256=key, token=spec["token"], data=data))
    print("SURFACE_TRANSFER " + stamp, flush=True)
