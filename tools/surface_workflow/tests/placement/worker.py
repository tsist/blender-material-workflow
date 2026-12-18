"""Single phase of run.py. Uses an unregistered native asset in an isolated sandbox."""
from contextlib import ExitStack
import hashlib
import json
import os
from pathlib import Path
import sys

sys.dont_write_bytecode = True
import bpy
import numpy as np

TOOLS = Path(__file__).resolve().parents[3]
DIR = Path.cwd().resolve()
assert DIR.parent == TOOLS.parent / "runtime/audit/material-b-placement-20261217"
assert bpy.app.background and not bpy.app.online_access and not bpy.app.autoexec_fail
assert bpy.app.version == (5, 3, 0) and bpy.app.build_hash == b"02f0899d78e3"
assert {"--factory-startup", "--disable-autoexec", "--offline-mode"} <= set(sys.argv)
sys.path[:0] = [str(TOOLS), str(TOOLS / "blenderctl")]
from asset_collection_place import cli, individual, native_find, native_ownership
from surface_workflow import host
from protocol import Failure

LIB = DIR / "library"
FILE = LIB / "MAT_Test_v001.blend"
BASE = DIR / "empty.blend"
PHASE = sys.argv[-1]
RESULT = dict(phase=PHASE, pid=os.getpid(), build=bpy.app.build_hash.decode())


def load(name):
    return json.loads((DIR / (name + ".json")).read_bytes())


def save(name, row):
    with (DIR / (name + ".json")).open("x", encoding="utf-8") as out:
        json.dump(row, out, ensure_ascii=False, allow_nan=False, indent=2)


def save_file(path):
    assert path.parent == DIR and not path.exists()
    assert bpy.ops.wm.save_as_mainfile(filepath=str(path), check_existing=True, copy=True) == {"FINISHED"}
    return cli.digest(path)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def state(mat, *, manual=False):
    report = host.inspect_material(mat)
    assert report["issues"] == (["structure_changed"] if manual else []), report["issues"]
    assert len(report["routes"]) == 14 and not report["strength_changed"]
    text = mat["surface_edit"]
    raw = text.as_string().encode()
    assert text.users == 1 and sha(raw) == report["edit_sha256"]
    assert not text.filepath and not text.use_module
    groups, images = set(), {}

    def visit(tree):
        assert tree not in groups and not tree.library
        groups.add(tree)
        for node in tree.nodes:
            if node.type == "GROUP":
                visit(node.node_tree)
            if node.type == "TEX_IMAGE":
                image = node.image
                images[image["surface_image"]] = image
    visit(mat.node_tree)
    assert len(groups) == 5 and len(images) == 10
    assert images["gM"] == mat["surface_mask"]
    paths, decoded = {}, {}
    for key, image in images.items():
        buf = np.empty(len(image.pixels), dtype=np.float32)
        image.pixels.foreach_get(buf)
        assert len(buf) > 0 and np.isfinite(buf).all()
        decoded[key] = sha(buf.tobytes())
        # Blender rebases external paths on Append and uses platform separators.
        # The packed entry must still identify the same unique unpack target.
        paths[key] = image.packed_files[0].filepath.replace(chr(92), "/")
        raw_path = image.filepath_raw.replace(chr(92), "/")
        assert image.packed_file and raw_path.endswith(paths[key][1:]), (raw_path, paths[key])
        assert paths[key].startswith("//surface/") and not image.library and not image.is_dirty
        if mat.name.startswith("Private.") and individual.ORIGIN not in mat:
            assert raw_path == paths[key], "private image still points to another library"
    distance = mat.node_tree.nodes["stack"].node_tree.nodes["paint"].node_tree.nodes["bump"].inputs["Distance"]
    claims = {x.as_pointer() for x in (mat, text, *groups, *images.values())}
    return dict(decoded=decoded, paths=paths, report=report, distance=distance.default_value,
                parent=json.loads(raw).get("parent_instance_id")), claims


def setup():
    cfg = load("input")
    assert cli.digest(cfg["source"]) == cfg["sha256"]
    cli.open_saved(cfg["source"])
    mat = bpy.data.materials[cfg["material"]]
    assert mat and individual.ORIGIN not in mat and "asset_id" not in mat and not mat.asset_data
    RESULT["source"], _ = state(mat)
    uv = json.loads(mat["surface_edit"].as_string())["uv"]
    mat.asset_mark()
    LIB.mkdir()
    bpy.data.libraries.write(str(FILE), {mat})
    RESULT["library_sha256"] = cli.digest(FILE)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.name = "Receiver"
    # A appends to a mesh shared with D. B overrides an existing material. C starts with no slot.
    mesh = bpy.data.meshes.new("A-D")
    for key in "ABCD":
        data = mesh if key in "AD" else bpy.data.meshes.new(key)
        if not data.vertices:
            data.from_pydata([(0, 0, 0), (1, 0, 0), (0, 1, 0)], [], [(0, 1, 2)])
            data.uv_layers.new(name=uv)
        ob = bpy.data.objects.new(key, data)
        ob.location.x = "ABCD".index(key) * 1.5
        scene.collection.objects.link(ob)
        if key == "B":
            data.materials.append(bpy.data.materials.new("Protected"))
    RESULT["base_sha256"] = save_file(BASE)


def lookup():
    spec = dict(files=[str(FILE)], root=str(LIB), kind="Material", catalog_paths={}, wanted=None, query="")
    save(PHASE + "-scan", spec)
    scan = DIR / (PHASE + "-scan.jsonl")
    native_find.worker_scan(DIR / (PHASE + "-scan.json"), scan)
    with ExitStack() as stack:
        ownership, active, _ = native_ownership.read_ownership(LIB, stack, "Material")
        items, issues, count = native_find.native_rows(
            LIB, [FILE], {FILE: json.loads(scan.read_bytes())}, None, {}, ownership,
            {"name": "UnregisteredTest", "path": str(LIB)}, "Material", active=active)
    assert not issues and count == 1 and len(items) == 1, (issues, items)
    result = items[0]["placement"]
    assert result["asset"]["expected_sha256"] == load("setup")["library_sha256"]
    return result


def anchors():
    return [m for m in bpy.data.materials if individual.ORIGIN in m]


def source_anchor(req):
    marked = anchors()
    assert len(marked) == 1, "source count"
    mat, = marked
    individual.check_placed_identity(mat, req["asset"])
    assert mat[individual.ORIGIN] == cli.asset_origin(req, req["asset"]), "wrong revision"
    assert state(mat)[0] == load("setup")["source"], "source has local edits"
    return mat


def consumer(route, key):
    return DIR / f"{route}-{key}.blend"


def prior(route, key):
    if key == "A":
        return BASE, load("setup")["base_sha256"]
    prev = chr(ord(key) - 1)
    return consumer(route, prev), load(f"{route}-{prev}-clone")["sha256"]


def place(route, key):
    req = lookup()
    path, frozen = prior(route, key) if route == "anchor" else (BASE, load("setup")["base_sha256"])
    assert cli.digest(path) == frozen
    spec = dict(scene="Receiver", object=key, slot=0, expected_material="Protected" if key == "B" else None)
    req.update(file=str(path), expected_sha256=frozen, target=spec)
    cli.normalize(req, "use-asset")
    with ExitStack() as stack:
        asset, _, ids = cli.native_asset(LIB, req, stack)
        individual.check_source(asset, ids)
        cli.open_saved(path)
        reuse = route == "anchor" and key != "A"
        if reuse:
            source_anchor(req)
        else:
            assert not anchors()
        before = cli.contents()
        reused, changed = individual.material_change(spec, asset, cli.asset_origin(req, asset), ids)
        assert reused is reuse and not cli.resource_hashes()
        assert individual.placement_data(req, asset)["material"] == source_anchor(req).name
        after = cli.contents()
        assert all(after.get(k) == v for k, v in before.items() if k not in changed)
        RESULT.update(request=req, placement=individual.placement_data(req, asset), content=after,
                      reuse=reused, sha256=save_file(DIR/(PHASE + ".blend")))


def check_slots(route, key, request, *, before_edit=False):
    assert not bpy.data.libraries and not cli.resource_hashes()
    claims, files, instance_ids = set(), set(), set()
    source = load("setup")["source"]
    assert len(anchors()) == int(route == "anchor")
    RESULT["anchor_count"] = len(anchors())
    if anchors():
        anchor = source_anchor(request)
        assert anchor.use_fake_user and anchor.users == 1
        claims.update(state(anchor)[1])
        files.update(source["paths"].values())
    assert not any(individual.ORIGIN in ob or "asset_id" in ob for ob in bpy.data.objects)
    assert not bpy.data.objects["D"].material_slots
    private = {}
    for letter in "ABC"[:"ABC".index(key)+1]:
        obj = bpy.data.objects[letter]
        slot, = obj.material_slots
        mat = slot.material
        assert obj.data.users == 1 and obj.data.polygons[0].material_index == 0
        if letter == "B":
            assert slot.link == "OBJECT" and obj.data.materials[0].name == "Protected"
        else:
            assert slot.link == "DATA" and obj.data.materials[0] == mat
        assert not mat.asset_data and individual.ORIGIN not in mat and "asset_id" not in mat
        a_changed = key == "C" or (key == "B" and not before_edit)
        value, ids = state(mat, manual=letter == "A" and a_changed)
        assert not claims.intersection(ids) and not files.intersection(value["paths"].values())
        assert len(set(value["paths"].values())) == 10
        claims.update(ids)
        files.update(value["paths"].values())
        assert value["parent"] == source["report"]["instance_id"]
        ident = value["report"]["instance_id"]
        assert ident == f"{route}-{letter}" and ident not in instance_ids
        instance_ids.add(ident)
        private[letter] = value
    return private


def clone(route, key):
    placement = f"{route}-{key}-place"
    stage, info = DIR / (placement + ".blend"), load(placement)
    req = info["request"]
    assert cli.digest(stage) == info["sha256"]
    cli.open_saved(stage)
    assert cli.contents() == info["content"] and not cli.resource_hashes()
    assert individual.placement_data(req, req["asset"]) == info["placement"]
    s = source_anchor(req)
    assert bpy.data.objects[key].material_slots[0].material == s
    s.use_fake_user = True
    mat = host.clone_independent(s, f"Private.{key}", f"{route}-{key}")
    if route == "transfer":
        portable = DIR / f"private-{key}.blend"
        bpy.data.libraries.write(str(portable), {mat})
        path, frozen = prior(route, key)
        assert cli.digest(path) == frozen
        cli.open_saved(path)
        assert not bpy.data.libraries
        with bpy.data.libraries.load(str(portable), link=False, reuse_local_id=False) as (available, out):
            assert available.materials == [f"Private.{key}"]
            out.materials = [f"Private.{key}"]
        mat, = out.materials
        # As in individual.append, drop only the new, unreferenced staging handle.
        # Its presence otherwise creates a false external resource in cli.resource_hashes.
        import inspection
        for lib in tuple(bpy.data.libraries):
            assert Path(bpy.path.abspath(lib.filepath)).resolve() == portable and lib.users <= 1
            assert not any(block.library == lib for block in inspection.all_ids())
            assert not any(other.parent == lib for other in bpy.data.libraries)
            bpy.data.libraries.remove(lib)
        obj = bpy.data.objects[key]
        if key == "B":
            obj.material_slots[0].link = "OBJECT"
        else:
            if obj.data.users > 1:
                obj.data = obj.data.copy()
            obj.data.materials.append(mat)
    bpy.data.objects[key].material_slots[0].material = mat
    original = load("setup")["source"]
    first = check_slots(route, key, req, before_edit=True)
    fresh = first.pop(key)
    for field in ("decoded", "distance"):
        assert fresh[field] == original[field]
    for field in ("pixels_sha256", "structure_sha256", "strength", "images"):
        assert fresh["report"][field] == original["report"][field]
    if key != "A":
        assert first == load(f"{route}-{chr(ord(key)-1)}-cold")["private"]
        edit = "A" if key == "B" else "B"
        target = bpy.data.objects[edit].material_slots[0].material
        strength = original["report"]["strength"]
        if edit == "A":
            host.set_strength(target, 0 if strength else 1)
            x = y = 0
        else:
            host.set_strength(target, 0.25 if strength != 0.25 else 0.5)
            w, h = target["surface_mask"].size
            x, y = w - 1, h - 1
        pixel = float(target["surface_mask"].pixels[0 if edit == "A" else -4])
        host.patch_mask(target, [dict(x=x, y=y, value=int(pixel < 0.5))])
        if edit == "A":
            # A real native edit inside the nested paint group. Never rewrite its recipe to hide drift.
            stack = target.node_tree.nodes["stack"].node_tree
            stack.nodes["paint"].node_tree.nodes["bump"].inputs["Distance"].default_value *= 2
        second = check_slots(route, key, req)
        assert second[key] == fresh
        if key == "C":
            assert second["A"] == first["A"]
        old, new = first[edit], second[edit]
        assert new["report"]["edit_sha256"] != old["report"]["edit_sha256"]
        assert new["report"]["strength"] != old["report"]["strength"]
        assert [k for k in new["decoded"] if old["decoded"][k] != new["decoded"][k]] == ["gM"]
        assert (new["distance"] != old["distance"]) == (edit == "A")
    RESULT.update(private=check_slots(route, key, req), sha256=save_file(consumer(route, key)))


def reopen(route, key, phase):
    expected = load(f"{route}-{key}-clone")
    req = load(f"{route}-{key}-place")["request"]
    path = consumer(route, key)
    assert cli.digest(path) == expected["sha256"]
    if phase == "offline":
        assert not FILE.exists() and not list(DIR.glob("private-*.blend"))
    cli.open_saved(path)
    RESULT["private"] = check_slots(route, key, req)
    assert RESULT["private"] == expected["private"]
    if phase != "negative":
        return
    # Memory-only negative controls. Never save any deliberately ambiguous candidate.
    origin = cli.asset_origin(req, req["asset"])
    s = source_anchor(req)
    host.set_strength(s, 0 if host.strength_socket(s).default_value else 1)
    assert individual.material_for_asset(req["asset"], origin, ()) == (s, True)
    try:
        source_anchor(req)
    except AssertionError as exc:
        assert str(exc) == "source has local edits"
    else:
        raise AssertionError("modified anchor was trusted")
    bpy.ops.wm.read_factory_settings(use_empty=True)
    try:
        source_anchor(req)
    except AssertionError as exc:
        assert str(exc) == "source count"
    else:
        raise AssertionError("missing origin was trusted")
    cli.open_saved(path)
    s = source_anchor(req)
    changed = {**req["asset"], "expected_sha256": "0" * 64}
    try:
        individual.material_for_asset(changed, cli.asset_origin(req, changed), ())
    except Failure as exc:
        assert exc.code == "CONFLICT"
    else:
        raise AssertionError("changed source version was trusted")
    s.copy()
    try:
        individual.material_for_asset(req["asset"], origin, ())
    except Failure as exc:
        assert exc.code == "CONFLICT"
    else:
        raise AssertionError("duplicate origin was trusted")
    RESULT["controls"] = ["modified source reused by asset tool, stopped by content check",
                          "missing stopped by content check", "changed revision rejected", "duplicate rejected"]


if PHASE == "setup":
    setup()
else:
    route, key, phase = PHASE.split("-")
    assert route in ("anchor", "transfer") and key in ("A", "B", "C")
    if phase == "place":
        place(route, key)
    elif phase == "clone":
        clone(route, key)
    else:
        assert phase in ("cold", "negative", "offline")
        reopen(route, key, phase)
save(PHASE, RESULT)
