"""Fresh factory Blender for each stage. Do not import the adapter during receive."""
from pathlib import Path
import json
import sys

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[2]), str(HERE.parents[2] / "surface_workflow/tests/receiver")]
import bpy
from isolated import check_host, write_json

task, output = sys.argv[sys.argv.index("--")+1:]
out = Path(output)
context = check_host(bpy)
assert __debug__
names = ("ten","hybrid","sixteen","reorder","noGlaze","noHaze","noPolish","zero","minimal","zeroS","halfS","fullS","quarterW")


def read(name):
    return json.loads((out/name).read_bytes())


def save(name):
    p = out/name
    assert not p.exists()
    assert "FINISHED" in bpy.ops.wm.save_as_mainfile(filepath=str(p), relative_remap=False, compress=True)


def cold(name):
    assert "FINISHED" in bpy.ops.wm.open_mainfile(filepath=str(out/name), load_ui=False, use_scripts=False)
    assert not bpy.data.libraries and not (out/"frozen").exists()
    assert not (out/"source.blend").exists()


def stack(m):
    return next(n for n in m.node_tree.nodes if n.get("sl_key")=="stack")


def clean(mat):
    info=api.inspect_material(mat)
    assert not info["issues"], (mat.name, info["issues"])
    return info


def make():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    reports = {}
    for key in names:
        binding=read(key+".compiled.json")
        mat=api.build_material(key,binding["recipe"],binding["paths"],"job-"+key)
        mat.use_fake_user=True
        reports[key]=clean(mat)
        assert set(reports[key]["routes"])==set(binding["recipe"]["consumers"])
    assert len(reports["ten"]["routes"])==14 and reports["ten"]["unbound"][0]["label"]=="depth"
    assert reports["hybrid"]["order"]!=reports["reorder"]["order"]
    assert reports["zero"]["controls"]["glaze"]==0
    samples = reports["hybrid"]["observed"]["textures"]
    assert samples["sheet"]["filter"] == "Linear" and samples["reused"]["filter"] == "Closest"
    assert reports["ten"]["observed"]["textures"]["gM"]["filter"] == "Linear"
    binding=read("ten.compiled.json")
    def reject(label,recipe,paths):
        count=len(bpy.data.materials),len(bpy.data.images)
        try:
            api.build_material("failed",recipe,paths,"rejected")
        except ValueError as e:
            assert (len(bpy.data.materials),len(bpy.data.images))==count
            return str(e)
        raise AssertionError(label)
    bad={}
    bad["notCompiled"]=reject("raw",read("ten.input.json")["recipe"],binding["paths"])
    bad["replaced"]=reject("path",binding["recipe"],dict(binding["paths"],gR=binding["paths"]["gM"]))
    binding["recipe"]["steps"].reverse()
    bad["changed"]=reject("changed",binding["recipe"],binding["paths"])
    shared = read("mixed-filter.compiled.json")
    bad["mixedFilter"] = reject("shared image", shared["recipe"], shared["paths"])
    assert "mixed sampling" in bad["mixedFilter"]
    assert reports["hybrid"]["routes"]==reports["reorder"]["routes"]
    for k in ("hybrid","reorder"):
        group=stack(bpy.data.materials[k])
        ports={p.name:p.identifier for p in [*group.inputs,*group.outputs]}
        if k=="hybrid":
            original=ports
        else:
            assert ports==original
    write_json(out/"build.json",dict(host=context,reports=reports,negative=bad,stable_interface=ports))
    save("source.blend")


def receive():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    assert "surface_workflow" not in sys.modules and not (out/"frozen").exists()
    with bpy.data.libraries.load(str(out/"source.blend"),link=False) as (src,dst):
        assert set(names)<=set(src.materials)
        dst.materials=list(names)
    for k in names:
        m=bpy.data.materials[k]
        m.use_fake_user=True
        assert m["surface_layers_edit"].as_string() and not m["surface_layers_edit"].use_module
        for n in stack(m).node_tree.nodes:
            if n.type=="TEX_IMAGE":
                assert n.image.packed_file and n.image.size[0] and n.image.has_data
    # Completely stock, no surface_workflow import.
    stack(bpy.data.materials["zero"]).inputs["haze"].default_value=0
    write_json(out/"receive.json",dict(host=context,names=names,modules_loaded="surface_workflow" in sys.modules,
                files_missing=not (out/"frozen").exists(),images=len(bpy.data.images),texts=len(bpy.data.texts)))
    save("received.blend")


def reopen():
    cold("received.blend")
    expected=read("build.json")["reports"]
    reports={}
    for key in names:
        info=reports[key]=clean(bpy.data.materials[key])
        if key=="zero":
            assert info["changes"]=={"haze":0.0}
        else:
            assert info==expected[key], [k for k in info if info[k]!=expected[key][k]]
    zero=bpy.data.materials["zero"]
    try:
        api.adopt_current(zero,"haze",.25)
    except ValueError:
        pass
    else:
        raise AssertionError("wrong adoption accepted")
    api.adopt_current(zero,"haze",0)
    assert not clean(zero)["changes"] and api.current_spec(zero)["layers"][2]["strength"]==0
    clone=api.clone_independent(zero,"independent","job-independent")
    clone.use_fake_user=True
    assert stack(clone).node_tree!=stack(zero).node_tree and clone["surface_layers_edit"]!=zero["surface_layers_edit"]
    api.set_strength(clone,"glaze",.25)
    assert clean(clone)["controls"]=={"glaze":.25,"haze":0} and clean(zero)["controls"]=={"glaze":0,"haze":0}
    write_json(out/"cold.json",dict(host=context,reports=reports,clone=clean(clone),adopted=clean(zero)))
    save("adopted.blend")
    # Only after saving the valid candidate, create deliberate native deviations.
    m=bpy.data.materials["ten"]
    t=stack(m).node_tree
    t.nodes["bump:paint"].inputs["Distance"].default_value=.004
    t.links.remove(t.nodes["port:steel.roughness"].inputs[0].links[0])
    stack(m).inputs["grip"].default_value=.25
    stack(bpy.data.materials["hybrid"]).node_tree.nodes["src:glaze.coverage"].inputs["Scale"].default_value=2
    stack(bpy.data.materials["noGlaze"]).node_tree.nodes["tex:sheet"].image.colorspace_settings.name="sRGB"
    stack(bpy.data.materials["noHaze"]).node_tree.nodes["src:haze.roughness"].outputs[0].default_value=.123
    stack(bpy.data.materials["noPolish"]).node_tree.nodes.new("ShaderNodeRGB")
    bpy.data.materials["sixteen"]["surface_layers_edit"].write("x")
    image=stack(clone).node_tree.nodes["tex:reused"].image
    image.pixels[0:4]=[1.,1.,1.,1.]
    image.update()
    image.pack()
    assert "image_changed:reused" in api.inspect_material(clone)["issues"]
    assert not clean(zero)["changes"]
    save("drift.blend")


def verify():
    cold("adopted.blend")
    saved=read("cold.json")
    assert clean(bpy.data.materials["zero"])==saved["adopted"]
    assert clean(bpy.data.materials["independent"])==saved["clone"]
    for k in set(names)-{"zero"}:
        assert clean(bpy.data.materials[k])==saved["reports"][k]
    # Check one mutation at a time in memory. Keep the failure file and other
    # tests independent, and ensure cloning cannot silently drop an edit.
    m = bpy.data.materials["hybrid"]
    nodes = stack(m).node_tree.nodes
    original = clean(m)
    guards = {}
    def probe(owner, key, value, reason):
        prior = getattr(owner, key)
        if hasattr(prior, "copy"):
            prior = prior.copy()
        setattr(owner, key, value)
        info = api.inspect_material(m)
        assert reason in info["issues"] and "structure_changed" in info["issues"], info
        assert info["structure_sha256"] != original["structure_sha256"]
        count = len(bpy.data.materials), len(bpy.data.images)
        try:
            api.clone_independent(m, "Drift Copy", "unacknowledged")
        except ValueError as exc:
            assert reason in str(exc)
            assert count == (len(bpy.data.materials), len(bpy.data.images))
        else:
            raise AssertionError("lost native edit: " + key)
        guards[reason + "." + key] = info["issues"]
        setattr(owner, key, prior)
        assert clean(m) == original
    probe(nodes["tex:reused"], "interpolation", "Linear", "sampling_changed:reused")
    probe(nodes["tex:sheet"], "interpolation", "Closest", "sampling_changed:sheet")
    probe(nodes["tex:reused"].texture_mapping, "translation", (.3,0,0), "texture_mapping_changed:tex:reused")
    probe(nodes["src:glaze.coverage"].texture_mapping, "scale", (1,2,1),
          "texture_mapping_changed:src:glaze.coverage")
    for prop in ("use_backface_culling", "use_backface_culling_shadow", "use_backface_culling_lightprobe_volume"):
        probe(m, prop, not getattr(m, prop), "backface_culling_changed")
    write_json(out/"guard-review.json", guards)
    cold("drift.blend")
    bad={k:api.inspect_material(bpy.data.materials[k]) for k in (*names,"independent")}
    assert {k for k,i in bad.items() if i["issues"]}=={
        "ten","hybrid","sixteen","noGlaze","noHaze","noPolish","independent"}
    assert bad["independent"]["issues"] and not bad["zero"]["issues"] and not bad["reorder"]["issues"]
    assert "steel.roughness" not in bad["ten"]["routes"] and "structure_changed" in bad["ten"]["issues"]
    try:
        api.adopt_current(bpy.data.materials["ten"],"grip",.25)
    except ValueError:
        pass
    else:
        raise AssertionError("adopted over unknown graph")
    write_json(out/"drift.json",dict(host=context,issues={k:v["issues"] for k,v in bad.items()},
                broken_routes=bad["ten"]["routes"],blocked_adoption=True))


if task=="receive":
    receive()
elif task=="measure":
    cold("adopted.blend")
    assert "surface_workflow" not in sys.modules
    from diagnostics import measure
    measure(out,context)
else:
    from surface_workflow import layers as api
    {"build":make,"cold":reopen,"verify":verify}[task]()
