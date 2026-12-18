"""Four facets sample the same opaque texels. The gate alone restricts polish."""
import json
from pathlib import Path
import sys

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[2]), str(HERE.parents[2] / "surface_workflow/tests/receiver")]
import bpy
from isolated import check_host, write_json
from diagnostics import scene_setup, render

task, out = sys.argv[sys.argv.index("--")+1:]
out = Path(out)
context = check_host(bpy)
file = out / "gated.blend"
gate = dict(layer="grip", contact="B0.contact", guard="B0.guard")


def make():
    from surface_workflow import layers
    bpy.ops.wm.read_factory_settings(use_empty=True)
    binding = json.loads((out / "face-gate.compiled.json").read_bytes())
    for bad in [dict(gate, layer="base"), dict(gate, guard=gate["contact"])]:
        try:
            layers.build_material("bad", binding["recipe"], binding["paths"], "bad", face_gate=bad)
        except ValueError as exc:
            assert "face_gate" in str(exc)
        else:
            raise AssertionError("invalid gate accepted")
    m = layers.build_material("Paint", binding["recipe"], binding["paths"], "paint", face_gate=gate)
    m.use_fake_user = True
    n = layers.clone_independent(m, "Gated", "gated")
    info = layers.inspect_material(n)
    assert info["face_gate"] == gate and not info["issues"] and not info["changes"]
    assert not info["controls"]
    assert info["traces"]["grip.coverage"]["consumers"] == ["roughness"]
    nodes = m.node_tree.nodes["stack"].node_tree.nodes
    nodes["face:guard"].attribute_name = "other"
    bad = layers.inspect_material(m)
    assert "face_gate_changed:guard" in bad["issues"] and "structure_changed" in bad["issues"]
    try:
        layers.clone_independent(m, "WouldLoseGuard", "rejected")
    except ValueError:
        pass
    else:
        raise AssertionError("unreviewed gate change accepted")
    nodes["face:guard"].attribute_name = gate["guard"]
    graph = m.node_tree.nodes["stack"].node_tree
    graph.links.remove(nodes["face:weight"].inputs[1].links[0])
    assert "grip.coverage" not in layers.inspect_material(m)["routes"]
    # Save only the clean, independent clone, not the deliberately damaged original.
    m.use_fake_user = False
    s, board = scene_setup()
    mesh = bpy.data.meshes.new("Four facets")
    mesh.from_pydata([(x/2-1,y,0) for x in range(5) for y in (-1,1)], [],
                     [(i,i+2,i+3,i+1) for i in range(0,8,2)])
    mesh.update()
    board.data = mesh
    mesh.materials.append(n)
    uv = mesh.uv_layers.new(name="CoatingUV")
    for loop in mesh.loops:
        uv.data[loop.index].uv = ((.74,.12),(.93,.12),(.93,.34),(.74,.34))[loop.index%4]
    # All four UV islands deliberately overlap inside the same W=1 region.
    for role, flags in (("contact", (1,1,0,0)), ("guard", (0,1,0,1))):
        attr = mesh.attributes.new(name=gate[role], type="BOOLEAN", domain="FACE")
        for cell, value in zip(attr.data, flags, strict=True):
            cell.value = bool(value)
    assert layers.inspect_material(n) == info
    write_json(out/"gate-build.json", dict(host=context, report=info, guard_drift=bad["issues"]))
    assert not file.exists()
    assert "FINISHED" in bpy.ops.wm.save_as_mainfile(filepath=str(file), relative_remap=False, compress=True)


def measure():
    assert "surface_workflow" not in sys.modules and not (out/"frozen").exists()
    assert "FINISHED" in bpy.ops.wm.open_mainfile(filepath=str(file), load_ui=False, use_scripts=False)
    m = bpy.data.materials["Gated"]
    assert json.loads(m["surface_layers_edit"].as_string())["face_gate"] == gate
    tree = m.node_tree
    combine = tree.nodes.new("ShaderNodeCombineColor")
    for i, channel in enumerate(("Roughness", "W:grip", "Metallic")):
        tree.links.new(tree.nodes["stack"].outputs[channel], combine.inputs[i])
    emission = tree.nodes.new("ShaderNodeEmission")
    tree.links.new(combine.outputs[0], emission.inputs["Color"])
    tree.links.new(emission.outputs[0], tree.nodes["output"].inputs["Surface"])
    s = bpy.context.scene
    observations = {}
    for kind in ("BOOLEAN", "FLOAT"):
        if kind == "FLOAT":
            mesh = next(o.data for o in s.objects if o.type == 'MESH')
            for label in (gate["contact"], gate["guard"]):
                attr = mesh.attributes[label]
                values = [float(cell.value) for cell in attr.data]
                mesh.attributes.remove(attr)
                cells = mesh.attributes.new(name=label, type="FLOAT", domain="FACE").data
                for cell, value in zip(cells, values, strict=True):
                    cell.value = value
            mesh.update()
        target = out / ("gate-" + kind + ".exr")
        render(s, target)
        im = bpy.data.images.load(str(target), check_existing=False)
        im.colorspace_settings.name = "Non-Color"
        values = im.pixels[:]
        samples = []
        for face in range(4):
            ids = [4*(64*y+x) for y in range(64) for x in range(16*face, 16*(face+1))]
            weight = float(face == 0)
            roughness = .15 if face == 0 else .34
            peak = max(abs(values[i] - roughness) for i in ids)
            actual = {values[i+1] for i in ids}
            assert peak < 2e-6 and actual == {weight}, (kind, face, peak, actual)
            samples.append(dict(face=face, n=len(ids), weight=weight, roughness=values[ids[0]], max_error=peak))
        observations[kind] = samples
    write_json(out/"gate-read.json", dict(host=context, no_module="surface_workflow" not in sys.modules,
                                          samples=observations))


if task == "gate_build":
    make()
else:
    assert task == "gate_read"
    measure()
