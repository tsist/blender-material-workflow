"""No installed add-on required. Each stage is an offline factory background process."""
from pathlib import Path
from functools import partial
from copy import deepcopy
import hashlib
import json
import sys
import os

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]/"tests"/"receiver"))
from isolated import check_host, launch, sha, write_json
from verify import dependencies

ROOT = HERE.parents[3]
AUDIT = ROOT/"runtime"/"audit"/"material-b2-lineage-20261217"
EXE = AUDIT/"target"/"release"/"lineage-probe.exe"


def check(ok, message):
    if not ok:
        raise AssertionError(message)


def reject(fn, reason):
    try:
        fn()
    except ValueError as e:
        check(reason in str(e), (reason,str(e)))
        return str(e)
    raise AssertionError("accepted "+reason)


def open_copy(path):
    check("FINISHED" in bpy.ops.wm.open_mainfile(filepath=str(path),load_ui=False,use_scripts=False),
          "open failed")
    check(not bpy.data.libraries, "external library")


def save(name):
    path = out/(name+".blend")
    check(not path.exists(), "would overwrite")
    check("FINISHED" in bpy.ops.wm.save_as_mainfile(filepath=str(path), relative_remap=False,
                                                   compress=True, copy=True), "save failed")
    return sha(path)


def render(name, engine="CYCLES"):
    scene = bpy.context.scene
    scene.render.engine = engine
    scene.render.resolution_percentage = 68
    scene.cycles.samples = 8
    scene.cycles.device = "CPU"
    scene.render.image_settings.file_format = "PNG"
    path = out/(name+".png")
    check(not path.exists(), "would overwrite image")
    scene.render.filepath = str(path)
    check("FINISHED" in bpy.ops.render.render(write_still=True), "render failed")
    return sha(path)


def substrate():
    # Strictly stock receiver: numeric edits and node insertion use bpy only.
    check("surface_workflow" not in sys.modules, "loaded extension in stock stage")
    open_copy(out/"fixture.blend")
    source = out/"transfer.blend"
    with bpy.data.libraries.load(str(source), link=False, relative=True) as (files, dest):
        check("B" in files.materials, files.materials)
        dest.materials = ["B"]
    obj = bpy.data.objects["Case_B"]
    mat = dest.materials[0]
    obj.material_slots[0].material = mat
    refs = dependencies(bpy,source,during_append=True)
    check(mat["surface_lineage"].users == 1 and mat["surface_mask"].packed_file, "not reachable")
    check(not mat["surface_lineage"].use_fake_user and not mat["surface_lineage"].use_module, "nonprivate")
    return dict(sha256=save("appended"), references=refs)


def native_edits():
    check("surface_workflow" not in sys.modules, "not stock")
    open_copy(out/"appended.blend")
    check(not (out/"transfer.blend").exists(), "source still present")
    mat = bpy.data.materials["B"]
    tree = mat.node_tree
    stack,shader = tree.nodes["stack"],tree.nodes["shader"]
    check(stack.inputs[0].default_value == 0 and not bpy.data.libraries, "wrong offline value")
    refs = dependencies(bpy,out/"transfer.blend")
    stack.inputs[0].default_value = 0.25
    results = {"plain":save("plain"),"references":refs}
    curve = tree.nodes.new("ShaderNodeFloatCurve")
    curve.mapping.initialize()
    curve.mapping.curves[0].points.new(0.5,0.22)
    curve.mapping.update()
    tree.links.new(stack.outputs["Roughness"],curve.inputs[1])
    tree.links.new(curve.outputs[0],shader.inputs["Roughness"])
    results["curve"] = save("curve")
    results["cycles"] = render("stock-cycles")
    results["eevee"] = render("stock-eevee", "BLENDER_EEVEE")
    return results


def obj(letter):
    return bpy.data.objects["Case_"+letter]


def candidate(key,rev):
    raw = (out/f"{key}-{rev}.json").read_bytes()
    receipt = json.loads((out/"receipts.json").read_bytes())[f"{key}-{rev}"]
    return ex.resolve_candidate(core,[raw],receipt)


def read_current(key="B"):
    return adapter.inspect(core,obj(key),0)


def write(current, edits=(), upgrades=None, key="B", **kwargs):
    command = ex.apply_request(current,edits=edits,upgrades=upgrades)
    return adapter.apply(core,obj(key),0,command,**kwargs)


def fingerprint(letter):
    mat = obj(letter).material_slots[0].material
    report = host.inspect_material(mat)
    check(not report["issues"],report["issues"])
    return hashlib.sha256(ex.encode([report,adapter.raster(mat),mat.get("surface_lineage_sha256")])).hexdigest()


def summary(current):
    record = current["record"]
    mask = bytes.fromhex(current["effective"]["paint"]["coverage_hex"])
    return dict(record=current["record_sha256"], identity=record["instance_id"],
                seen=current["native"]["strength"], before=current["native"]["recorded_strength"],
                mask_sha=current["rgba_sha256"], routes=len(current["native"]["routes"]),
                local_layers=[v["id"] for v in record["layers"]],
                event_ids=[v["id"] for v in record["events"]],
                active=current["effective"]["paint"]["active"],
                origins=[record[k]["base"]["sha256"] for k in ("material","mask")],
                revisions=[record[k]["local"]["revision"] for k in ("material","mask")],
                mask_values=[mask[y*64+x] for x,y in ((12,25),(52,34),(13,25),(55,30),(30,30),(16,25))],
                unresolved=current["unresolved"])


def build(flags):
    open_copy(out/"input.blend")
    a = fingerprint("A")
    target = obj("B")
    mat = host.clone_independent(obj("A").material_slots[0].material,"B","test-"+flags)
    target.material_slots[0].material = mat
    mapping = adapter.mapping_sha256(target,0)
    versions = {k:candidate(k,1) for k in ("material","mask")}
    req = ex.install(versions, [x=="1" for x in flags], "test-"+flags,mapping,adapter.raster(mat))
    missing = deepcopy(req)
    for k in ("contact","guard"):
        del missing["binding"]["inputs"][k]
    failure = core(missing)
    check({x["reason"] for x in failure["issues"]} == {"INPUT_MISSING","ANCHOR_MISSING"},failure)
    first = adapter.attach(core,target,0,req)
    reject(lambda: adapter.attach(core,target,0,req),"occupied")
    half = write(first,[ex.pin(0.5)])
    check(read_current()["native"]["strength"] == 0.5, "half strength")
    fixed = write(half,ex.repairs())
    fixed_cold = summary(read_current())
    check(fixed_cold["seen"] == 0 and fixed_cold["active"] == ["thumb","margin","next"],fixed_cold)
    eligible = [k for k in versions if fixed["record"][k]["mode"] == "linked"]
    v2 = {k:candidate(k,2) for k in versions}
    blocked = {}
    if flags == "11":
        bad = ex.definitions(2)["mask"]
        bad["items"]["strength"]["value"] = 0.8
        update = ex.changes(fixed,dict(v2,mask=ex.snapshot(core,bad)),eligible)
        blocked = write(fixed,upgrades=update)
        check(blocked["state"] == "blocked" and "record" not in blocked and
              summary(read_current()) == fixed_cold, blocked)
    # Distinct baselines and serialized upgrades (plus atomic failure above).
    current = fixed
    for key in ("mask","material"):
        if key in eligible:
            current = write(current,upgrades=ex.changes(current,v2,[key]))
            check(current["state"] == "ready", current.get("issues"))
    reject(lambda:write(first,[ex.pin(0.25)]),"stale native parent")
    check(fingerprint("A") == a, "A changed")
    final = summary(read_current())
    check(final["seen"] == 0 and final["mask_values"] == [240,0,180,128 if flags[1]=="1" else 255,
                                                           64 if flags[1]=="1" else 128,0],final)
    return dict(first=a, blocked=blocked, fixed=fixed_cold, final=final, blend=save("case-"+flags))


def cold(flags):
    open_copy(out/("case-"+flags+".blend"))
    previous = json.loads((out/("build"+flags+".json")).read_bytes())["result"]
    check(previous["first"] == fingerprint("A"),"A changed after save")
    current = read_current()
    check(previous["final"] == summary(current),"cold mismatch")
    check(summary(current)["revisions"] == [1+int(v) for v in flags], "wrong revisions")
    check(abs(adapter._distance(obj("B").material_slots[0].material).default_value -
              (0.00021 if flags[0]=="1" else 0.0004)) < 1e-9, "bump mismatch")
    # After independent reopen, keep the zero-strength candidate immutable.
    # Rebind a private fork to an explicitly checked UV twin and keep editing B.
    twin = clone_to_twin()
    check(summary(twin)["mask_sha"] == summary(current)["mask_sha"], "fork changed coverage")
    write(current,[ex.pin(0.5),ex.stroke("after-open","add",16,25,151)])
    check(summary(read_current("C")) == summary(twin), "fork edited by sibling")
    report = summary(current)
    report.update(continued=summary(read_current()), twin=summary(twin),
                  working_copy=save("continued-"+flags))
    return report


def recold(flags):
    open_copy(out/("continued-"+flags+".blend"))
    prev = json.loads((out/("cold"+flags+".json")).read_bytes())["result"]
    a = json.loads((out/("build"+flags+".json")).read_bytes())["result"]["first"]
    b,c = summary(read_current()),summary(read_current("C"))
    check(b == prev["continued"] and c == prev["twin"] and fingerprint("A") == a, "second cold mismatch")
    check(b["seen"] == 0.5 and b["mask_values"][-1] == 151 and c["seen"] == 0
          and c["mask_values"][-1] == 0, "wrong continued owner")
    return dict(first=a,continued=b,twin=c)

def clone_to_twin():
    # Deliberately identical UV and geometry. No inference for a changed mesh.
    source, target = obj("B"),obj("C")
    target.data = source.data.copy()
    target.data.materials[0] = None
    target.matrix_world = source.matrix_world.copy()
    target.location.x = 2.16
    bpy.context.view_layer.update()
    def geometry(mesh):
        return dict(verts=[list(v.co) for v in mesh.vertices],
                    loops=[v.vertex_index for v in mesh.loops],
                    uv=[list(c.uv) for c in mesh.uv_layers["FinishUV"].data])
    a,b = geometry(source.data), geometry(target.data)
    check(a == b, "unverified twin")
    proof = hashlib.sha256(ex.encode(a)).hexdigest()
    binding = ex.binding(adapter.mapping_sha256(target,0),target.name)
    verified = {key:proof for key in ("raster","layer.local.touchup","stroke.thumb",
                                     "stroke.margin","stroke.next","payload.grip")}
    receipt = adapter.source_receipt(core,source,0)
    wrong = dict(receipt,content_sha256="0"*64)
    reject(lambda:adapter.clone(core,source,target,0,"C","twin",binding,verified,
                                expected_source=wrong),"source receipt changed")
    reject(lambda:adapter.clone(core,source,target,0,"C","twin",binding,{},expected_source=receipt),
           "REBIND_REQUIRED")
    check(not target.material_slots[0].material,"partial rebind")
    return adapter.clone(core,source,target,0,"C","twin",binding,verified,expected_source=receipt)


def channel_probe(kind, current):
    """Only transient emission nodes. Sample the shader consumer and both branch inputs."""
    import math
    from mathutils import Vector
    from bpy_extras.object_utils import world_to_camera_view
    scene = bpy.context.scene
    target = obj("B")
    tree = target.material_slots[0].material.node_tree
    stack = tree.nodes["stack"]
    actual = tree.nodes["shader"].inputs["Roughness"].links[0].from_socket
    comb = tree.nodes.new("ShaderNodeCombineColor")
    comb.mode = "RGB"
    for i,source in enumerate((stack.outputs["Grip Weight"],stack.outputs["Roughness"],actual)):
        tree.links.new(source,comb.inputs[i])
    em = tree.nodes.new("ShaderNodeEmission")
    tree.links.new(comb.outputs[0],em.inputs[0])
    tree.links.new(em.outputs[0],tree.get_output_node("CYCLES").inputs["Surface"])
    scene.camera.data.ortho_scale = 1.82
    scene.render.engine = "CYCLES"
    scene.cycles.samples = 2
    scene.cycles.use_denoising = False
    scene.cycles.pixel_filter_type = "BOX"
    scene.render.resolution_percentage = 100
    scene.render.resolution_x = scene.render.resolution_y = 768
    scene.render.image_settings.file_format = "OPEN_EXR"
    scene.render.image_settings.color_depth = "32"
    scene.render.image_settings.color_mode = "RGB"
    path = out/(kind+"-channels.exr")
    scene.render.filepath = str(path)
    check(not path.exists() and "FINISHED" in bpy.ops.render.render(write_still=True),"channel render")
    image = bpy.data.images.load(str(path),check_existing=False)
    w,h = image.size
    check((w,h)==(768,768),"resolution")
    samples = []
    # Positions are independently specified by the clean fixture's front-face mapping.
    for col,row,code in [(12,25,240),(52,34,0),(13,25,180),(55,30,128),(30,30,64),
                         (16,25,222 if kind=="plain" else 0)]:
        u,v = (col+0.5)/64,(row+0.5)/64
        p = Vector(((u-0.5)*0.91/0.5,-0.155,(v-0.57)*0.91/0.46))
        coord = world_to_camera_view(scene,scene.camera,target.matrix_world @ p)
        i = (int(coord.y*h)*w+int(coord.x*w))*image.channels
        weight,rough,consumed = list(image.pixels[i:i+3])
        expect = current["native"]["strength"]*code/255
        # Finite pixel area and bilinear sampling. The central texel is less than
        # one output pixel away, with twelve output pixels per texel horizontally.
        check(all(math.isfinite(x) for x in (weight,rough,consumed)), "invalid shader data")
        check(abs(weight-expect) < 0.15*current["native"]["strength"]+0.001,(col,weight,expect))
        check(abs(rough-((1-weight)*(160+row//2)+weight*25)/255) < 0.006,"roughness consumer")
        check((abs(rough-consumed)<0.00001) if kind=="plain" else (consumed < rough-0.05),
              (kind,rough,consumed))
        samples.append(dict(texel=[col,row],expected_center=expect,weight=weight,
                            raw_roughness=rough,consumer=consumed))
    return dict(exr=sha(path),samples=samples)


def follow(task):
    if task == "reject":
        errors = {}
        for kind, reason in [("uv","REBIND_REQUIRED"),("disconnect","native drift"),
                             ("pixels","native drift"),("text","changed lineage"),
                             ("shared","shared or linked"),("duplicate","duplicate instance")]:
            open_copy(out/"plain.blend")
            mat = obj("B").material_slots[0].material
            if kind == "uv":
                obj("B").data.uv_layers["FinishUV"].data[0].uv.x += 0.01
            if kind == "disconnect":
                tree = mat.node_tree
                tree.links.remove(tree.nodes["shader"].inputs["Roughness"].links[0])
            if kind == "pixels":
                im = mat["surface_mask"]
                pixels = adapter._pixels(im)
                pixels[25,12,:3] = 0.1
                im.pixels.foreach_set(pixels.ravel())
                im.update()
                im.pack()
                host._portable(im)
            if kind == "text":
                mat[adapter.TEXT].write(" ")
            if kind == "shared":
                obj("C")["shared"] = mat[adapter.TEXT]
            if kind == "duplicate":
                other = bpy.data.materials.new("different display name")
                other["surface_edit"] = bpy.data.texts.new("same ID")
                other["surface_edit"].write(mat["surface_edit"].as_string())
            errors[kind] = reject(read_current,reason)
        open_copy(out/"case-11.blend")
        baseline = adapter.source_receipt(core,obj("B"),0)
        write(read_current(), [ex.pin(0.5)])
        errors["modified_source"] = reject(
            lambda:adapter.verify_source(core,obj("B"),0,baseline),"source receipt changed")
        check(obj("B").material_slots[0].material.name == "B","source renamed")
        return errors
    if task.endswith("check"):
        kind = task[:-5]
        open_copy(out/(kind+"-continued.blend"))
        expected = json.loads((out/(kind+".json")).read_bytes())["result"]
        current = read_current()
        check(summary(current) == expected["final"], "continued cold mismatch")
        if kind == "plain":
            twin = read_current("C")
            check(fingerprint("C") == expected["twin"] and summary(twin)["seen"] == 0.5,
                  "twin mismatch after reopen")
            check(summary(twin)["mask_values"][-1] == 93 and summary(current)["mask_values"][-1] == 222,
                  "mask isolation failed")
            check(all(twin["record"][k]["mode"]=="independent" for k in ("material","mask")),
                  "reuse inherited a link")
        else:
            check(current["unresolved"] == expected["initial"]["unresolved"]
                  and current["unresolved"]["branch"]=="roughness", "curve lost")
        return dict(final=summary(current),render=render(kind+"-continued"),
                    channels=channel_probe(kind,current))

    open_copy(out/(task+".blend"))
    current = read_current()
    initial = summary(current)
    check(initial["before"] == 0 and initial["seen"] == 0.25, initial)
    reject(lambda:write(current,[ex.pin(0.25)]),"explicit adoption")
    action = dict(op="pin",site="mask",id="strength",value=0.25,origin="observed_native")
    reject(lambda:write(current,[action],adopt=0.5),"adoption must match")
    write(current,[action],adopt=0.25)
    adopted = read_current()
    check(summary(adopted)["before"] == 0.25 and adopted["record"]["mask"]["pins"]["strength"]
          == "observed_native","adoption failed")
    result = dict(initial=initial,adopted=summary(adopted))
    if task == "plain":
        twin = clone_to_twin()
        check(fingerprint("B") != fingerprint("C"), "identity collision")
        write(twin,[ex.pin(0.5),ex.stroke("C-next","add",16,25,93)],key="C")
        check(summary(read_current()) == summary(adopted), "B changed through C")
        result["twin"] = fingerprint("C")
        write(adopted,[ex.pin(1),ex.stroke("B-next","add",16,25,222)])
        check(fingerprint("C") == result["twin"], "C changed through B")
    else:
        check(adopted["unresolved"] is not None, "hidden curve")
        material = ex.definitions(3)["material"]
        material["items"]["bump"]["value"] = 0.33
        mask = ex.definitions(3)["mask"]
        mask["items"]["coverage_scale"]["value"] = 0.3
        third = {"material":ex.snapshot(core,material),"mask":ex.snapshot(core,mask)}
        result["blocked"] = reject(lambda:write(adopted,upgrades=ex.changes(adopted,third,third)),
                                   "unresolved roughness")
        check(summary(read_current()) == summary(adopted), "partial write")
        write(adopted,upgrades=ex.changes(adopted,third,["material"]))
        check(summary(read_current())["revisions"] == [3,2], "disjoint upgrade failed")
    result["final"] = summary(read_current())
    result["blend"] = save(task+"-continued")
    return result


def reuse(task):
    """Three fresh instances from one fixed local substrate, no asset origin marker."""
    def take(letter):
        templates = {key:candidate(key,1) for key in ("material","mask")}
        target = obj(letter)
        mapping = adapter.mapping_sha256(target,0)
        req = ex.install(templates,(False,False),"fresh-"+letter,mapping,
                         adapter.raster(obj("S").material_slots[0].material))
        req["binding"] = ex.binding(mapping,target.name)
        return adapter.install(core,obj("S"),target,0,"private-"+letter,req,expected_source=receipt)

    if task == "reuseAB":
        open_copy(out/"input.blend")
        a = obj("A")
        src = a.copy()
        src.data = a.data.copy()
        src.name = "Case_S"
        src.hide_render = True
        bpy.context.scene.collection.objects.link(src)
        a.material_slots[0].material = None
        bpy.context.view_layer.update()
        receipt = adapter.source_receipt(core,src,0)
        first = take("A")
        second = take("B")
        check(summary(first)["mask_sha"] == summary(second)["mask_sha"],"fresh mask mismatch")
        # Edit A's nested bump control, Text, private paint and gM, save and exit.
        write(first,ex.repairs()+[dict(op="pin",site="material",id="bump",value=0.3,origin="user")],
              key="A")
        check(summary(read_current("B")) == summary(second),"B aliased A")
        letters = "AB"
    else:
        parent = "reuseAB" if task=="reuseC" else "reuseC"
        open_copy(out/(parent+".blend"))
        previous = json.loads((out/(parent+".json")).read_bytes())["result"]
        receipt = previous["receipt"]
        adapter.verify_source(core,obj("S"),0,receipt)
        for letter, expected in previous["instances"].items():
            check(summary(read_current(letter)) == expected, "earlier instance changed: "+letter)
        if task == "reuseC":
            third = take("C")
            check(summary(third)["seen"] == 0.75 and not third["record"]["events"] and
                  summary(third)["mask_values"] == [0,255,0,255,128,0], "C picked up local data")
            write(read_current("B"),[ex.pin(0.25),ex.stroke("B-edit","add",16,25,143)])
            check(summary(read_current("C")) == summary(third),"C changed via B")
            check(summary(read_current("A")) == previous["instances"]["A"], "A reverted")
        letters = "ABC"
    adapter.verify_source(core,obj("S"),0,receipt)
    states = {key:summary(read_current(key)) for key in letters}
    if task == "reuseCheck":
        check([r["seen"] for r in states.values()] == [0,0.25,0.75],"unexpected strengths")
        check(len({r["mask_sha"] for r in states.values()}) == 3, "shared mask")
        check(abs(adapter._distance(obj("A").material_slots[0].material).default_value-0.0003)<1e-9,
              "A nested edit reverted")
        return dict(receipt=receipt,instances=states,render=render("three-uses","BLENDER_EEVEE"))
    return dict(receipt=receipt,instances=states,blend=save(task))


def boot():
    global ex,core,adapter,host
    sys.path.insert(0,str(HERE))
    import examples as ex
    from surface_workflow.lineage import adapter
    from surface_workflow import host
    core = partial(ex.run,EXE)


def worker(task):
    context = check_host(bpy)
    if task == "append":
        result = substrate()
    elif task == "native":
        result = native_edits()
    else:
        boot()
        if task.startswith("build"):
            result = build(task[-2:])
        elif task.startswith("cold"):
            result = cold(task[-2:])
        elif task.startswith("recold"):
            result = recold(task[-2:])
        elif task.startswith("reuse"):
            result = reuse(task)
        else:
            result = follow(task)
    write_json(out/(task+".json"),dict(context=context,result=result))


def prepare():
    import shutil
    import subprocess
    import examples as ex
    check(out.parent == AUDIT and not out.exists(), "use fresh audit directory")
    out.mkdir()
    source = ROOT/"runtime/audit/material-b-native-20261217/run02/surface/requests/id-a/41ef962f4b424a5996e9d4e6885b5984/candidate.blend"
    check(sha(source) == "600b7c2418a5bbab9c39f1df75b68c413739756f82a86572de374732b6b121bc",sha(source))
    shutil.copyfile(source,out/"input.blend")
    fixture = HERE.parents[1]/"tests"/"receiver"/"fixture.py"
    subprocess.run([sys.executable,"-B",str(fixture),"--size","64","--out",str(out/"clean")],check=True)
    shutil.copyfile(out/"clean"/"fixture.blend",out/"fixture.blend")
    receipts = {}
    for revision in (1,2):
        for k,d in ex.definitions(revision).items():
            key = f"{k}-{revision}"
            data,receipts[key] = ex.candidate_bytes(partial(ex.run,EXE),d)
            (out/(key+".json")).write_bytes(data)
    write_json(out/"receipts.json",receipts)
    return source


def suite(tasks):
    import shutil
    source = prepare()
    blender = Path(json.loads((AUDIT/"discover.json").read_bytes())["data"]["selected_blender"]["file"])
    for task in tasks:
        if task == "append":
            shutil.copyfile(out/"case-11.blend",out/"transfer.blend")
        if task == "native":
            (out/"transfer.blend").rename(out/"unavailable.blend")
        print(task, flush=True)
        launch(blender,out,__file__,task)
    check(sha(source) == sha(out/"input.blend"),"source changed")
    for key,receipt in json.loads((out/"receipts.json").read_bytes()).items():
        check(sha(out/(key+".json")) == receipt["file_sha256"],"candidate changed")
    write_json(out/"passed.json",dict(stages=tasks, source=sha(source),
               files={p.name:sha(p) for p in out.iterdir() if p.is_file()}))


if __name__ == "__main__":
    if "bpy" in sys.modules:
        import bpy
        task, path = sys.argv[sys.argv.index("--")+1:]
        out = Path(path)
        worker(task)
    else:
        out = AUDIT/sys.argv[1]
        suite(sys.argv[2:] or [name+flags for flags in ("00","01","10","11") for name in ("build","cold","recold")]
              + ["append","native","plain","plaincheck","curve","curvecheck","reject",
                 "reuseAB","reuseC","reuseCheck"])
