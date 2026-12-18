"""Isolated host. Export one actually inspected material, never the donor scene."""
import os
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import bpy
from surface_workflow import layers, studio
from surface_workflow.jobs import HERE, Failure, read, require, sha, write
from surface_workflow.portable.guard import AUTHOR, STUDIO, LAYERS, relative
from surface_workflow.reuse.worker import extract


def inspect(mat):
    data = layers.inspect_material(mat)
    require(not data["issues"] and not data["changes"], "material changes: " + str(data["issues"]))
    record = studio._load(mat)
    require(record["base"] and not record["grip"] and not mat.library and not mat.asset_data,
            "expected ordinary native material")
    return dict(name=mat.name, instance=data["instance_id"], author=mat[AUTHOR],
                structure=data["structure_sha256"], pixels=data["pixels_sha256"],
                recipe_sha256=data["recipe_sha256"])


def work(job, root):
    require(bpy.app.background and bpy.app.version == (5,3,0) and bpy.app.build_hash == b"02f0899d78e3"
            and not bpy.app.online_access and not bpy.context.preferences.filepaths.use_scripts_auto_execute,
            "wrong host")
    path = Path(job["source"])
    require(sha(path)==job["sha256"], "input changed")
    if job["op"] == "save":
        require("FINISHED" in bpy.ops.wm.open_mainfile(filepath=str(path), load_ui=False, use_scripts=False),
                "donor open failed")
        bpy.context.view_layer.update()
        ref = job["donor"]
        data = extract(root, ref)
        mat = bpy.context.scene.objects[ref["object"]].material_slots[ref["slot"]].material
        proof = inspect(mat)
        dest = root/"material.blend"
        require(not dest.exists(), "occupied destination")
        bpy.data.libraries.write(str(dest), {mat}, path_remap="NONE", fake_user=True, compress=True)
        return dict(base=data["base"], proof=proof, sha256=sha(dest))
    require(job["op"] == "check", "unknown stage")
    require("FINISHED" in bpy.ops.wm.read_factory_settings(use_empty=True), "empty start failed")
    with bpy.data.libraries.load(str(path), link=False) as (src, dst):
        require(len(src.materials)==1 and not src.objects and not src.meshes and not src.scenes,
                "expected one material, no scene or geometry")
        dst.materials = list(src.materials)
    mat, = dst.materials
    # Append leaves a weak source record in the new scene. Reject any other
    # library and any linked ID, including dependencies beneath the material.
    require(mat and len(bpy.data.materials)==1
            and all(Path(lib.filepath)==path for lib in bpy.data.libraries)
            and not any(block.library for block in bpy.data.user_map()), "external dependencies")
    require(set(bpy.data.texts)=={mat[STUDIO],mat[LAYERS]} and
            all(not t.use_module and not t.filepath and not t.library for t in bpy.data.texts),
            "unexpected embedded text")
    appended = inspect(mat)
    # Loading a library expands relative paths only in the receiver. Also
    # inspect the stored file itself before declaring the package movable.
    require("FINISHED" in bpy.ops.wm.open_mainfile(filepath=str(path), load_ui=False, use_scripts=False)
            and not bpy.utils.blend_paths() and not bpy.data.libraries and not bpy.data.objects,
            "material depends on external files")
    mat, = bpy.data.materials
    require(inspect(mat)==appended, "append changed material")
    for im in bpy.data.images:
        if im.source != "VIEWER":
            require(im.packed_file and relative(im.filepath) == relative(im.packed_files[0].filepath),
                    "unpacked or external image")
    return dict(proof=appended, sha256=sha(path))


if __name__ == "__main__":
    root = Path.cwd()
    key, = sys.argv[sys.argv.index("--")+1:]
    result = dict(pid=os.getpid(), job_sha256=key, adapter=str(HERE))
    try:
        result["value"] = work(read(root/"job.json", key),root)
    except Failure as exc:
        result.update(error=str(exc), code=exc.code)
    print("SURFACE_RECIPE " + write(root/"result.json",result), flush=True)
