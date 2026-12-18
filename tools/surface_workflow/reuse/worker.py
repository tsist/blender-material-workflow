"""Factory-process adapter. Donor is read-only; only the existing v2 ledger can write."""
import sys
sys.dont_write_bytecode = True

from pathlib import Path

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import surface_workflow
from surface_workflow import studio, worker
from surface_workflow.batch import scene
from surface_workflow.host.isolation import check_target
from surface_workflow.jobs import HERE, Runtime, digest, read, require, sha, write
from surface_workflow.portable.guard import AUTHOR, COPY, LAYERS, STATE, STUDIO, TRACE, decode, relative
from surface_workflow.studio import retouch


def _plain(block, *, users=1):
    require(not block.asset_data and not block.library and not block.override_library and not block.library_weak_reference
            and block.is_editable and not block.use_fake_user and (users is None or block.users == users),
            "asset, shared or non-private dependency: " + block.name)
    require(not {COPY, TRACE, "local_origin", "surface_grip_contract", "surface_corner_events"}.intersection(
            block.keys()), "restricted origin or grip marker: " + block.name)


def _stack(obj, slot, uv):
    """Block all non-ordinary authoring state before extraction, including adopted native edits."""
    ref = obj.material_slots[slot]
    mat = ref.material
    require(ref.link == "DATA" and mat, "occupied DATA slot required")
    for block in (obj, obj.data, mat):
        _plain(block, users=None if block == obj else 1)
    require(set(mat.keys()) == {LAYERS, STATE, STUDIO, AUTHOR}, "unexpected material metadata")
    for block in (mat[STUDIO], mat[LAYERS]):
        _plain(block)
        require(not block.keys() and not block.filepath and not block.use_module and not block.is_modified,
                "non-private author text")
    record = decode(mat[STUDIO].as_string())
    allowed = {"schema", "geometry", "base", "grip", "weight", "source_digest", "family", "gate",
               "map_hashes", "layer_sha256"}
    require("local_origin" not in record and record["map_hashes"] == {}
            and all(record[k] is None for k in ("grip", "weight", "source_digest", "family", "gate")),
            "restricted origin, grip or FACE weights")
    require(set(record) in (allowed, allowed | {"parent"}) and record == studio._load(mat),
            "unexpected studio metadata")
    if "parent" in record:
        parent = record["parent"]
        require(set(parent) == {"author_sha256", "instance_id", "material", "source_sha256", "change"}
                and parent["change"]["op"] in {"strength", "enabled", "replace_image"},
                "unknown author lineage")
    layer = decode(mat[LAYERS].as_string())
    state = decode(mat[STATE])
    require(set(state) == {"schema", "instance_id", "edit_sha256"} and
            set(layer) == {"schema", "instance_id", "revision", "recipe", "face_gate", "controls",
                           "structure_sha256", "pixels_sha256", "edits"}
            and layer["face_gate"] is None and layer["revision"] == 1 and layer["edits"] == [],
            "native edits or face gate")
    base = record["base"]
    require(base["uv"] == uv and uv in obj.data.uv_layers and record["geometry"]["uv"] == uv,
            "requested UV differs from recorded UV")
    # Constant and procedural stacks need no image bytes. Every declared
    # texture must still have exactly one validated packed PNG below.
    require(isinstance(base["images"], list) and len(base["images"]) <= 64 and all(row["kind"] in ("base", "over", "roughness")
            for row in base["layers"]), "expected ordinary packed layers, no final weights")
    tree, textures = retouch._textures(mat)
    _plain(tree)
    _plain(mat.node_tree, users=None)
    require(not tree.keys() and not mat.node_tree.keys()
            and all(set(n.keys()) == {"sl_key"} for t in (tree, mat.node_tree) for n in t.nodes) and
            set(textures) == {row["id"] for row in base["images"]}, "unexpected nodes or image set")
    for node in textures.values():
        image = node.image
        _plain(image)
        require(set(image.keys()) == {"sl_image"} and image.source == "FILE"
                and len(image.packed_files) == 1 and image.packed_file and image.packed_file.size <= 67108864,
                "expected one private packed PNG")
        require(relative(image.filepath_raw) == relative(image.packed_files[0].filepath)
                == relative(image.filepath), "unexpected image path")
    return record


def _shape(mesh):
    return digest([retouch._buffer(mesh.vertices, "co", "f", 3),
                   retouch._buffer(mesh.loops, "vertex_index", "i"),
                   retouch._buffer(mesh.polygons, "loop_start", "i")])


def extract(root, ref):
    obj, slot = bpy.context.scene.objects.get(ref["object"]), ref["slot"]
    check_target(obj, slot, plain=True)
    require(not bpy.data.libraries and bpy.context.scene.unit_settings.scale_length == 1
            and all(im.source != "FILE" or im.packed_file for im in bpy.data.images),
            "expected local packed metre donor")
    require(obj.material_slots and obj.material_slots[slot].material, "empty donor")
    mat = obj.material_slots[slot].material
    record = _stack(obj, slot, ref["uv"])
    require(mat.name == ref["expected_material"] and mat[AUTHOR] == ref["expected_record"],
            "stale material or author record")
    observed = studio.inspect(mat, obj, slot)
    require(not observed["issues"] and not observed["changes"] and observed["geometry_checked"],
            "unresolved native edits or stale geometry: " + str(observed["issues"] or observed["changes"]))
    require(observed["instance_id"] == ref["expected_instance"], "wrong donor instance")
    retouch.scene_digest(obj, slot)  # includes duplicate instance detection
    raw = studio._old_sources(mat, record, root)
    rt = Runtime(bpy.app.binary_path, root, 120)
    binding = retouch.validate(rt, raw, record, observed)
    require(binding["recipe"] == decode(mat[LAYERS].as_string())["recipe"], "wrong compiled layer recipe")
    return dict(base=record["base"], shape=_shape(obj.data), geometry_sha256=digest(record["geometry"]),
                surface=observed)


def execute(root, job):
    token = job["token"]
    mode, path = token["mode"], Path(token["source"])
    require(bpy.app.background and bpy.app.version == (5, 3, 0) and bpy.app.build_hash == b"02f0899d78e3"
            and not bpy.app.online_access and not bpy.context.preferences.filepaths.use_scripts_auto_execute
            and HERE == Path(__file__).resolve().parents[1], "wrong runtime or worker origin")
    if mode == "donor":
        require(sha(path) == token["expected"], "changed donor")
        require("FINISHED" in bpy.ops.wm.open_mainfile(filepath=str(path), load_ui=False, use_scripts=False),
                "donor open failed")
        bpy.context.view_layer.update()
        return extract(root, job["donor"])
    require(mode in ("plan", "write", "verify"), "unsupported reuse step")
    req = job["plan"]["request"]
    require(req["schema"] == "surface.request.v2" and req["edit"]["op"] == "compose"
            and set(req["edit"]) == {"op", "name", "layers"} and req["expected_material"] is None,
            "private plain compose only")
    worker.root = root
    observation = worker.execute(job)
    after = mode != "plan"
    scene.validate([req], after)
    obj, slot = bpy.context.scene.objects[req["object"]], req["slot"]
    require(not obj.material_slots or obj.material_slots[slot].link == "DATA", "expected DATA slot")
    for block in (obj, obj.data):
        _plain(block, users=None if block == obj else 1)
    require(_shape(obj.data) != job["shape"], "recipient must be a different mesh")
    inventory = scene.inventory([req], job["prior_images"])
    if after:
        base = req["edit"]["layers"]["recipe"]
        record = _stack(obj, slot, base["uv"])
        require("parent" not in record and digest(record["base"]) == digest(base)
                and record["geometry"] == observation["geometry"], "unexpected author data")
        retouch.scene_digest(obj, slot)
        require(len([i for i in bpy.data.images if i.packed_files])
                == len(inventory["packed"]) + len(base["images"]), "unexpected image sharing")
    return dict(observation=observation, guard=digest(inventory), packed=sorted(inventory["packed"]))


if __name__ == "__main__":
    root = Path.cwd()
    key, = sys.argv[sys.argv.index("--")+1:]
    job = read(root/"job.json", key)
    surface_workflow.register()
    try:
        data = execute(root, job)
        result = dict(data=data, job_sha256=key, adapter=str(HERE))
    except Exception as exc:
        result = dict(error=str(exc)[:1024], job_sha256=key, adapter=str(HERE))
    finally:
        surface_workflow.unregister()
    stamp = write(root/"result.json", result)
    print("SURFACE_REUSE " + stamp, flush=True)
