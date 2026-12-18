"""Stock Cycles audit. Sample the real shader on a front-facing XY plane (UV +Y upwards)."""
from pathlib import Path
import bpy
from mathutils import Vector
from isolated import write_json

POINTS = [(3,23),(8,46),(13,9),(22,9),(27,40),(37,6),(45,23),(55,40),(59,59),(7,55)]
CHANNELS = ("Base Color","Roughness","Metallic","AO")


def scene_setup():
    s=bpy.context.scene
    assert not s.objects
    s.unit_settings.system="METRIC"
    s.unit_settings.scale_length=1
    s.world=bpy.data.worlds.new("Test")
    s.world.color=(.12,.12,.12)
    bpy.ops.mesh.primitive_plane_add(size=2)
    board=bpy.context.object
    board.data.materials.append(None)
    bpy.ops.object.camera_add(location=(0,0,4))
    s.camera=bpy.context.object
    s.camera.data.type="ORTHO"
    s.camera.data.ortho_scale=2
    for pos,energy,size in [((1,-1,2.5),165,2.1),((-1,1.1,1.8),80,.65)]:
        bpy.ops.object.light_add(type="AREA",location=pos)
        lamp=bpy.context.object
        lamp.data.energy=energy
        lamp.data.size=size
        lamp.rotation_euler=(-Vector(pos)).to_track_quat("-Z","Y").to_euler()
    s.render.engine="CYCLES"
    s.cycles.device="CPU"
    s.cycles.use_denoising=False
    s.cycles.use_adaptive_sampling=False
    s.cycles.max_bounces=1
    s.render.resolution_percentage=100
    s.render.image_settings.color_mode="RGB"
    return s,board


def render(s,path,beauty=False,preview=False):
    s.render.filepath=str(path)
    s.render.image_settings.file_format="PNG" if beauty or preview else "OPEN_EXR"
    s.render.image_settings.color_depth="8" if beauty or preview else "32"
    s.render.resolution_x=s.render.resolution_y=288 if beauty or preview else 64
    s.render.filter_size=1.5 if beauty else .01
    s.cycles.samples=96 if beauty else 1
    s.view_settings.view_transform="AgX" if beauty else "Standard"
    assert not path.exists()
    assert "FINISHED" in bpy.ops.render.render(write_still=True)
    assert path.stat().st_size>0
    if beauty or preview:
        return
    im=bpy.data.images.load(str(path),check_existing=False)
    im.colorspace_settings.name="Non-Color"
    rgb=[list(im.pixels[4*(y*64+x):4*(y*64+x)+3]) for x,y in POINTS]
    bpy.data.images.remove(im)
    return rgb


def boundary_check(out, target):
    """Compare *all* pixel centres, including the old linear-bleed sample."""
    def read(key):
        im = bpy.data.images.load(str(target / (key + ".exr")), check_existing=False)
        im.colorspace_settings.name = "Non-Color"
        assert tuple(im.size) == (64, 64)
        values = im.pixels[:]
        bpy.data.images.remove(im)
        return values

    original = read("noPolish-rma")
    proof = {}
    for key, mid in (("hybrid", 128/255), ("sixteen", 32769/65535)):
        w, r = read(key+"-weights"), read(key+"-rma")
        peak = zero = leaked = 0
        for y in range(64):
            for x in range(64):
                u, v = int((x+.5)*47/64), int((y+.5)*31/64)
                expected = ((0 if u < 16 else mid if u < 31 else 1) if v < 15 else (1 if u < 16 else 0))
                i = (64*y+x)*4
                peak = max(peak, abs(w[i+2] - expected))
                if expected == 0:
                    zero += 1
                    leaked += int(w[i+2] != 0 or r[i] != original[i])
                assert r[i+1:i+3] == original[i+1:i+3]
                assert abs(r[i] - original[i]*(1-expected)) < 2e-6
        assert zero == 2068 and leaked == 0 and peak < 2e-6, (key, zero, leaked, peak)
        i = (30*64+21)*4
        proof[key] = dict(count=4096, zero_centres=zero, changed_protected=leaked, max_abs=peak,
                          at_21_30=dict(weight=w[i+2], original=original[i], roughness=r[i]))
    write_json(out/"boundary-review.json", proof)


def measure(out,context):
    s,board=scene_setup()
    target=out/"renders"
    target.mkdir()
    readings={}
    for key in ("ten","hybrid","sixteen","reorder","noGlaze","noHaze","noPolish","zero","independent"):
        mat=bpy.data.materials[key]
        tree=mat.node_tree
        group=tree.nodes["stack"]
        board.data.materials[0]=mat
        board.data.uv_layers[0].name="FinishUV" if key=="ten" else "CoatingUV"
        if key in ("ten","hybrid","reorder","noGlaze","noHaze","noPolish"):
            render(s,target/(key+".png"),beauty=True)
        # No changes are saved. Tap native outputs only after rendering the intact material.
        em=tree.nodes.new("ShaderNodeEmission")
        link=tree.links.new
        link(em.outputs[0],tree.nodes["output"].inputs["Surface"])
        values=readings[key]={}
        def sample(label,src):
            link(src,em.inputs["Color"])
            values[label]=render(s,target/f"{key}-{label}.exr")
        def triplet(label,ports):
            pack=tree.nodes.new("ShaderNodeCombineColor")
            for i,ch in enumerate(ports):
                link(group.outputs[ch],pack.inputs[i])
            sample(label,pack.outputs[0])
        sample("color",group.outputs["Base Color"])
        triplet("rma",("Roughness","Metallic","AO"))
        if key=="ten":
            triplet("weights",("W:paint","W:grip"))
            encode=tree.nodes.new("ShaderNodeVectorMath")
            encode.operation="MULTIPLY_ADD"
            encode.inputs[1].default_value=(.5,.5,.5)
            encode.inputs[2].default_value=(.5,.5,.5)
            link(group.outputs["Normal"],encode.inputs[0])
            sample("normal",encode.outputs[0])
            # Observe actual image buffers, including the 16-bit height and the two packed ORMs.
            raw={}
            for node in group.node_tree.nodes:
                if node.type=="TEX_IMAGE":
                    im=node.image
                    raw[im["sl_image"]]=[list(im.pixels[4*(y*64+x):4*(y*64+x)+3]) for x,y in POINTS]
            values["decoded"]=raw
        else:
            triplet("weights",("W:glaze","W:haze","W:polish"))
        if key in ("hybrid","noPolish","ten","reorder"):
            link(group.outputs["Roughness"],em.inputs["Color"])
            render(s,target/f"{key}-rough.png",preview=True)
        if key=="hybrid":
            link(group.outputs["W:polish"],em.inputs["Color"])
            render(s,target/"mask.png",preview=True)
    boundary_check(out, target)
    t1={}
    for key in ("minimal","zeroS","halfS","fullS","quarterW"):
        mat=bpy.data.materials[key]
        board.data.materials[0]=mat
        tree=mat.node_tree
        em=tree.nodes.new("ShaderNodeEmission")
        tree.links.new(tree.nodes["stack"].outputs["Roughness"], em.inputs["Color"])
        tree.links.new(em.outputs[0],tree.nodes["output"].inputs["Surface"])
        t1[key]=[row[0] for row in render(s,target/f"{key}.exr")]
    write_json(out/"measurements.json",dict(host=context,points=POINTS,readings=readings,t1=t1))
