"""Fresh offline Blender only. Native read, edit, append and render modes never import Surface."""
import array
import hashlib
import json
import os
from pathlib import Path
import sys
import uuid

sys.dont_write_bytecode = True
import bpy

HERE = Path(__file__).resolve().parent
AUDIT = HERE.parents[2] / "runtime/audit/material-b3-catalog-20261217"
ORIGIN = "blender_ai_individual_asset_origin_v1"
TRACE = "surface_catalog_instance_v1"
MASTER = "surface_catalog_master_v1"
LAYER = "surface_layers_edit"
STUDIO = "surface_studio_edit"


def need(value, message):
    if not value:
        raise ValueError(message)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def file_sha(file):
    with Path(file).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def stringify(data):
    return json.dumps(data, allow_nan=False, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def new_file(name):
    path = Path(name)
    need(path.is_absolute() and path.resolve().is_relative_to(AUDIT) and not os.path.lexists(path)
         and path.parent.is_dir(), "expected new audit file")
    return str(path)


def save(path):
    bpy.context.preferences.filepaths.save_version = 0
    need("FINISHED" in bpy.ops.wm.save_as_mainfile(filepath=new_file(path), relative_remap=False,
         compress=True, copy=True, check_existing=True), "save failed")
    return dict(file=path, sha256=file_sha(path))


def open_source(job):
    path = job["source"]
    need(file_sha(path) == job["sha256"], "unexpected input digest")
    need("FINISHED" in bpy.ops.wm.open_mainfile(filepath=path, load_ui=False, use_scripts=False),
         "open failed")
    need(Path(bpy.data.filepath) == Path(path) and not bpy.data.libraries, "linked or different source")


def clean():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.context.scene.unit_settings.system = "METRIC"
    bpy.context.scene.unit_settings.scale_length = 1


def fixture(job):
    clean()
    need(file_sha(job["geometry"]) == job["geometry_sha256"], "fixture changed")
    with bpy.data.libraries.load(job["geometry"], link=False, reuse_local_id=False) as (src, dst):
        dst.objects = ["Case_B", "Shield", "Reference"]
    case, shield, reference = dst.objects
    scene = bpy.context.scene
    for obj in (case, shield, reference):
        scene.collection.objects.link(obj)
        need(obj.type == "MESH" and not obj.library and obj.data.users == 1, "not a clean mesh")
    need(len(case.material_slots) == 1 and case.material_slots[0].material is None and
         case.material_slots[0].link == "DATA" and not bpy.data.materials, "expected empty slot")
    case.name = "A"
    for key in "BC":
        other = case.copy()
        other.name, other.data = key, case.data.copy()
        scene.collection.objects.link(other)
    for obj in scene.objects:
        obj.hide_render = obj.name != "C"
        obj.hide_set(obj.name != "C")
    bpy.context.view_layer.update()
    return dict(candidate=save(job["out"]), scene=scene.name, names=sorted(scene.objects.keys()))


def resources(mat):
    tree = mat.node_tree
    group, = [n.node_tree for n in tree.nodes if n.type == "GROUP"]
    image, = [n.image for n in group.nodes if n.type == "TEX_IMAGE"]
    need(not any(n.type == "GROUP" for n in group.nodes) and not any(
         n.type == "TEX_IMAGE" for n in tree.nodes), "unsupported nested graph")
    texts = (mat[LAYER], mat[STUDIO])
    for block in (mat, tree, group, image, *texts):
        need(block and block.is_editable and not block.library and not block.override_library and
             not getattr(block, "animation_data", None), "nonlocal, animated or missing dependency")
        if block not in (mat, tree):
            need(block.users == 1 and not block.asset_data and ORIGIN not in block and "asset_id" not in block,
                 "shared or marked dependency: " + block.name)
    need(not any(t.use_module or t.filepath for t in texts), "unsafe Text dependency")
    need(image.packed_file and len(image.packed_files) == 1 and image.size[:] == (512,512)
         and image.colorspace_settings.name == "Non-Color", "unpacked or wrong weight")
    return group, image, texts


def snapshot(mat):
    group, im, texts = resources(mat)
    pix = array.array("f", [0]) * len(im.pixels)
    im.pixels.foreach_get(pix)
    data = json.loads(texts[0].as_string())
    studio = json.loads(texts[1].as_string())
    family = studio["family"]["record"]
    need(data["instance_id"] == json.loads(mat["surface_layers_state"])["instance_id"], "instance mismatch")
    def val(s):
        v = getattr(s, "default_value", None)
        return v if v is None or isinstance(v,(int,float,str)) else list(v)

    def graph(tree):
        nodes = sorted((n.name,n.bl_idname,n.get("sl_key"),n.mute,
                        [val(s) for s in n.inputs if not s.is_linked],
                        [val(s) for s in n.outputs if n.type in {"VALUE","RGB"}],
                        [getattr(n,k,None) for k in ("uv_map","attribute_name","operation","interpolation",
                                                       "extension","projection","use_clamp","blend_type")])
                       for n in tree.nodes)
        links = sorted((l.from_node.name,l.from_socket.identifier,l.to_node.name,l.to_socket.identifier)
                       for l in tree.links)
        return [nodes,links]
    return dict(instance=data["instance_id"], family=family["instance_id"],
                mode=[family[k]["mode"] for k in ("material","mask")],
                owner=family["payload"]["grip"]["target"], name=mat.name,
                layer=sha(texts[0].as_string().encode()), studio=sha(texts[1].as_string().encode()),
                author=mat["surface_studio_sha256"], layer_state=mat["surface_layers_state"],
                recipe=data["recipe"]["sha256"],
                roughness=group.nodes["src:base.roughness"].outputs[0].default_value,
                target=group.nodes["src:grip.roughness"].outputs[0].default_value,
                graph=sha(stringify([graph(mat.node_tree),graph(group)]).encode()),
                pixels=sha(pix.tobytes()), packed=sha(im.packed_file.data), first=list(pix[:4]),
                path=im.filepath, packed_path=im.packed_files[0].filepath,
                trace=json.loads(mat[TRACE]) if TRACE in mat else None)


def audit(job):
    all_materials = list(bpy.data.materials)
    anchors = [m for m in all_materials if ORIGIN in m]
    need(len(anchors) == int(bool(job.get("origin"))), "missing or duplicate source anchor")
    need(len(all_materials) == len(anchors)+len(job["objects"]), "unexpected material")
    rows = {}
    if anchors:
        s, = anchors
        need(json.loads(s[ORIGIN]) == job["origin"] and s.asset_data and s.use_fake_user and
             s.users == 1 and MASTER in s and TRACE not in s, "changed or occupied anchor")
        rows["S"] = snapshot(s)
        need(rows["S"] == job["anchor"] and json.loads(s[MASTER]) == job["master"], "anchor changed")
    for name in job["objects"]:
        obj = bpy.context.scene.objects[name]
        slot, = obj.material_slots
        m = slot.material
        need(obj.data.users == 1 and slot.link == "DATA" and obj.data.materials[0] == m and
             m and m.users == 1 and not m.asset_data and not m.use_fake_user and
             not any(k in m for k in (ORIGIN,MASTER,"asset_id")), "invalid private assignment")
        rows[name] = r = snapshot(m)
        path = r["path"].replace(chr(92), "/")
        need(path.startswith("//layers/") and path == r["packed_path"].replace(chr(92), "/") and
             ".." not in r["path"] and r["owner"] == name and r["mode"] == ["independent"]*2,
             "foreign path, ownership or modes: " + str([path,r["packed_path"],r["owner"],r["mode"]]))
        tr = r["trace"]
        need(tr and tr["instance"] == r["instance"] and tr["target"] == name and
             tr["definition"] == job["definition"], "foreign instance or definition")
    for field in ("instance","family","path","packed_path"):
        need(len({r[field].replace(chr(92),"/").casefold() for r in rows.values()}) == len(rows),
             "duplicate "+field)
    deps = [*bpy.data.texts,*bpy.data.node_groups,*(i for i in bpy.data.images if i.source=="FILE")]
    need(len(bpy.data.texts) == 2*len(rows) and len(bpy.data.node_groups) == len(rows) and
         len(deps) == 4*len(rows), "unexpected resources: " + str([(i.name,i.users) for i in deps]))
    return rows


def edit(job):
    before = audit(job)
    name = job["modify"]
    mat = bpy.data.objects[name].material_slots[0].material
    group, image, texts = resources(mat)
    group.nodes["src:base.roughness"].outputs[0].default_value = job["roughness"]
    for t in texts:
        payload = json.loads(t.as_string())
        payload["native_note"] = job["note"]
        t.clear()
        t.write(stringify(payload))
    image.pixels[0:4] = [1.,1.,1.,1.] if name == "A" else [.6,.6,.6,1.]
    image.update()
    image.pack()
    # 5.3 drops PackedFile.filepath when repacking a painted image buffer.
    image.packed_files[0].filepath = image.filepath_raw
    after = audit(job)
    need(all(before[k] == after[k] for k in before if k != name), "edit leaked")
    for key in ("roughness","graph","layer","studio","pixels","packed"):
        need(before[name][key] != after[name][key], "edit did not change "+key)
    return dict(before=before, rows=after, candidate=save(job["out"]))


def append_only(job):
    appended = job["source"]
    clean()
    need(file_sha(appended) == job["sha256"], "wrong append source")
    with bpy.data.libraries.load(appended, link=False, reuse_local_id=False) as (src, dst):
        dst.materials = [job["material"]]
    mat, = dst.materials
    # A library handle may survive append. No linked dependencies are accepted.
    for library in tuple(bpy.data.libraries):
        need(Path(bpy.path.abspath(library.filepath)).resolve() == Path(appended) and
             library.users <= 1 and not any(i.library == library for i in bpy.data.user_map()),
             "unexpected linked library")
        bpy.data.libraries.remove(library)
    need(mat and not bpy.data.objects and not bpy.data.libraries and not mat.asset_data and
         len(bpy.data.materials) == 1 and ORIGIN not in mat and MASTER not in mat, "nonlocal append")
    mat.use_fake_user = True
    group, im, texts = resources(mat)
    # Blender may remap relative paths on append. The decoded and packed bytes are authoritative.
    im.filepath_raw = im.packed_files[0].filepath = "//layers/"+uuid.uuid4().hex+"/source.png"
    return dict(candidate=save(job["out"]), row=snapshot(mat))


def render(job):
    """Render the actual C assignment in a disposable offline process, never save scene changes."""
    from mathutils import Vector
    rows = audit(job)
    scene = bpy.context.scene
    obj = scene.objects["C"]
    need(obj.material_slots[0].material.name == "Revised.C", "unexpected render assignment")
    for ob in scene.objects:
        ob.hide_render = ob != obj
    points = [obj.matrix_world @ Vector(p) for p in obj.bound_box]
    center = sum(points,Vector())/8
    span = 2*max((p-center).length for p in points)

    def place(data,where):
        ob = bpy.data.objects.new(data.name,data)
        scene.collection.objects.link(ob)
        direction = Vector(where)*span
        ob.location = center+direction
        ob.rotation_euler = (-direction).to_track_quat("-Z","Y").to_euler()
        return ob

    scene.camera = cam = place(bpy.data.cameras.new("Readback"),(-1.2,-2,.65))
    cam.data.type = "ORTHO"
    view = cam.rotation_euler.to_matrix().inverted()
    cam.data.ortho_scale = 2.24*max(abs((view@(p-center))[d]) for p in points for d in (0,1))
    scene.world = bpy.data.worlds.new("Backdrop")
    bg, = [n for n in scene.world.node_tree.nodes if n.type=="BACKGROUND"]
    bg.inputs["Color"].default_value = (.06,.06,.06,1)
    for name,coord,size,power in (("Soft",(-.67,-1.05,.62),1.13,41),
                                  ("Vertical",(.62,-.90,.06),.21,14),
                                  ("Shoulder",(.50,.22,.86),.80,43)):
        lamp=place(bpy.data.lights.new(name,"AREA"),coord).data
        lamp.shape="RECTANGLE"
        lamp.size,lamp.size_y=size*span,.85*span
        lamp.energy=power*span*span
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 16
    scene.cycles.max_bounces = 3
    scene.cycles.use_denoising = True
    scene.cycles.denoiser = "OPENIMAGEDENOISE"
    scene.cycles.denoising_use_gpu = False
    scene.render.threads_mode = "FIXED"
    scene.render.threads = 2
    scene.render.resolution_x=scene.render.resolution_y=320
    scene.render.resolution_percentage=100
    scene.render.image_settings.file_format="PNG"
    scene.render.image_settings.color_mode="RGB"
    scene.render.filepath=new_file(job["image"])
    need("FINISHED" in bpy.ops.render.render(write_still=True),"render failed")
    rendered=bpy.data.images.load(job["image"],check_existing=False)
    buffer=array.array("f",[0])*len(rendered.pixels)
    rendered.pixels.foreach_get(buffer)
    need(max(buffer[2::4])-min(buffer[2::4])>.1,"blank result")
    return dict(row=rows["C"],render=dict(file=job["image"],sha256=file_sha(job["image"]),
                                         pixels=sha(buffer.tobytes()),threads=2,engine="Cycles CPU"))

def main(job):
    mode = job["mode"]
    if mode == "fixture":
        return fixture(job)
    if mode == "append":
        return append_only(job)
    open_source(job)
    if mode == "edit":
        return edit(job)
    if mode == "read":
        return dict(rows=audit(job))
    if mode == "fault":
        rows = audit(job)
        anchor, = [m for m in bpy.data.materials if ORIGIN in m]
        if job["fault"] == "duplicate":
            extra = anchor.copy()
            extra.use_fake_user = True
        elif job["fault"] == "changed":
            group, _, _ = resources(anchor)
            group.nodes["src:base.roughness"].outputs[0].default_value = .901
        else:
            raise ValueError("unknown fault")
        return dict(before=rows,candidate=save(job["out"]))
    if mode == "render":
        return render(job)
    if mode == "single":
        mat, = bpy.data.materials
        need(not bpy.data.objects and not bpy.data.libraries and not mat.asset_data and ORIGIN not in mat,
             "not a single material")
        return dict(row=snapshot(mat))
    sys.path.insert(0, str(HERE.parents[1]))
    from surface_workflow.catalog import bridge
    return bridge.perform(job, sys.modules[__name__])


if __name__ == "__main__":
    task = Path(sys.argv[sys.argv.index("--")+1])
    need(task.resolve().is_relative_to(AUDIT) and bpy.app.background and not bpy.app.online_access
         and bpy.app.version == (5,3,0) and bpy.app.build_hash == b"02f0899d78e3", "wrong host")
    job = json.loads(task.read_bytes())
    config = Path(bpy.utils.user_resource("CONFIG")).resolve()
    need(config == task.parent/"config" and config.is_relative_to(AUDIT), "profile is not isolated")
    absent = job.get("absent",[])
    need(not any(os.path.lexists(f) for f in absent),"catalog still present")
    result = main(job)
    result.update(absent=absent)
    if "source" in job:
        need(file_sha(job["source"]) == job["sha256"], "source changed during execution")
    with (task.parent/"result.json").open("x",encoding="utf-8") as f:
        f.write(stringify(dict(pid=os.getpid(), version=bpy.app.version_string,
                               build=bpy.app.build_hash.decode(), config=str(config),
                               surface_imported="surface_workflow" in sys.modules, **result)))
