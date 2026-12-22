# SPDX-License-Identifier: GPL-3.0-or-later
"""CPU test of Surface's real projection baker on a closed-form periodic heightfield.

No artist files, arbitrary requests, network, renders, the Windows transaction
runner, or existing output locations are accepted. This is a synthetic fixture
qualification, not a production authoring entry point or approval of a material.
"""
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve()
SIZE = .125
RES = 128
AMP = .006
TAU = 2*math.pi
CHANNELS = ["base_color","roughness","metallic","normal","ao"]


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write(path, obj):
    with path.open("x", encoding="utf8") as f:
        json.dump(obj,f,indent=2,sort_keys=True,allow_nan=False)


def height(u,v,cos,sin):
    return .016 + AMP*(.85*cos(TAU*2*u) + .65*cos(TAU*(u+v)) + .45*sin(TAU*3*v))


def add_fixture(bpy, name, planar):
    # 3 x 3 periods of source geometry around a single central receiver;
    # padding avoids a spurious open sky boundary at the target UV seams.
    cells = 144
    verts, faces = [], []
    for j in range(cells+1):
        v = -1+3*j/cells
        for i in range(cells+1):
            u = -1+3*i/cells
            z = .016 if planar else height(u,v,math.cos,math.sin)
            verts.append(((u-.5)*SIZE,(v-.5)*SIZE,z))
    for j in range(cells):
        for i in range(cells):
            k = i + (cells+1)*j
            faces.append((k,k+1,k+cells+2,k+cells+1))
    mesh=bpy.data.meshes.new(name)
    mesh.from_pydata(verts,[],faces)
    mesh.update()
    for face in mesh.polygons:
        face.use_smooth = True
    mat=bpy.data.materials.new(name)
    shader=next(n for n in mat.node_tree.nodes if n.type=="BSDF_PRINCIPLED")
    shader.inputs["Base Color"].default_value=(.25,.32,.38,1)
    shader.inputs["Roughness"].default_value=.45
    mesh.materials.append(mat)
    obj=bpy.data.objects.new(name,mesh)
    bpy.context.scene.collection.objects.link(obj)
    bpy.context.view_layer.update()
    return obj


def request(name):
    return dict(schema="surface.tile.v1",mode="projection",name="Relief verification",
                size_m=[SIZE,SIZE],uv="UVMap",high=[name],samples=64,resolution=RES,margin=0,
                preview=0,params={},engines=["CYCLES"],cage_extrusion=.045,ray_distance=.09,
                channels=CHANNELS)


def make(bpy, root):
    from surface_workflow.tiling import cycles,worker
    from surface_workflow.tiling.contract import validate
    bpy.ops.wm.read_factory_settings(use_empty=True)
    flat=add_fixture(bpy,"Flat control",True)
    shape=add_fixture(bpy,"Periodic relief",False)
    source=root/"fixture.blend"
    if bpy.ops.wm.save_as_mainfile(filepath=str(source),compress=True) != {"FINISHED"}:
        raise RuntimeError("fixture save failed")
    ctrl=root/"control"
    ctrl.mkdir()
    control=cycles.bake(dict(request(flat.name),channels=["normal","ao"]),ctrl)
    package=root/"package"
    package.mkdir()
    req=validate(request(shape.name))
    result=worker.run(dict(token=dict(mode="tile-produce",source=str(source),expected=digest(source)),
                 request=req,package=str(package)))
    for item in (control,result["bake"]):
        assert item["coverage"]==dict(covered=RES*RES,total=RES*RES,missing=0)
        assert item["device"]=="CPU" and item["normal_space"]=="TANGENT_POS_Y"
        assert item["channels"]["normal"]["pass_type"]=="NORMAL" and item["channels"]["ao"]["pass_type"]=="AO"
    write(root/"bake.json",dict(source_sha256=digest(source),mode=req["mode"],pixels=RES*RES,
          high_quads=144**2,low_quads=1,flat=control,relief=result,flat_metrics=metrics(bpy,ctrl,True)))


def metrics(bpy,path,flat):
    import numpy as np
    def image(name):
        im=(bpy.data.images[name+".png"] if path is None
            else bpy.data.images.load(str(path/(name+".png")),check_existing=False))
        if path is None and not im.packed_file: raise ValueError("missing packed map")
        im.colorspace_settings.name="Non-Color"
        if tuple(im.size)!=(RES,RES): raise ValueError("invalid size")
        raw=np.empty((RES,RES,4),"f")
        im.pixels.foreach_get(raw.ravel())
        if path is not None: bpy.data.images.remove(im)
        assert np.isfinite(raw).all()
        return raw
    n=image("normal")[...,:3]*2-1
    ao=image("ao")[...,0]
    scale=np.linalg.norm(n,axis=-1,keepdims=True); assert np.min(scale)>.9
    n=n/scale
    u,v=np.meshgrid((np.arange(RES)+.5)/RES,(np.arange(RES)+.5)/RES)
    x=-(AMP*TAU/SIZE)*(1.7*np.sin(TAU*2*u)+.65*np.sin(TAU*(u+v)))
    y=(AMP*TAU/SIZE)*(-.65*np.sin(TAU*(u+v))+1.35*np.cos(TAU*3*v))
    expected=np.stack([-x,-y,np.ones_like(x)],axis=-1)
    if flat: expected[:,:,:2]=0
    expected/=np.linalg.norm(expected,axis=-1,keepdims=True)
    def angle(a,b):
        return np.degrees(np.arccos(np.clip(np.sum(a*b,axis=-1),-1,1)))
    err=angle(expected,n)
    reversed_y=n.copy(); reversed_y[...,1]*=-1
    z=height(u,v,np.cos,np.sin)
    lo,hi=np.quantile(z,[.2,.8])
    return dict(median_normal_error_deg=float(np.median(err)),p95_normal_error_deg=float(np.quantile(err,.95)),
          inverted_green_median_error_deg=float(np.median(angle(expected,reversed_y))),
          ao_avg=float(ao.mean()),ao_bottom20=float(ao[z<=lo].mean()),
          ao_top20=float(ao[z>=hi].mean()),ao_min=float(ao.min()),ao_max=float(ao.max()))


def verify(bpy, root):
    from surface_workflow.tiling import worker
    # The isolated directory contains ONLY the copy of the generated library.
    expected = json.loads((root/"expected.json").read_bytes())
    manifest = expected["manifest"]
    clean=root/"isolated"/"material.blend"
    proof=root/"diagnostics"
    proof.mkdir()
    result=worker.run(dict(token=dict(mode="tile-reopen",source=str(clean),expected=manifest["material_sha256"]),
           recipe=manifest["recipe"],evidence=str(proof),preview=0,engines=["CYCLES"]))
    assert result["isolated_library_only"] and result["packed"] and result["independent_append"]
    assert set(result["active_maps"])==set(CHANNELS)-{"ao"} and result["auxiliary"]==["ao"]
    assert not result["previews"]
    # Verify numeric evidence on the mapped outputs without deriving any texture from the formula.
    flat=expected["flat"]; relief=metrics(bpy,None,False)
    write(root/"metrics.json",dict(flat=flat,relief=relief))
    assert flat["p95_normal_error_deg"]<.5 and flat["ao_avg"]>.995, flat
    assert relief["p95_normal_error_deg"]<8,relief
    assert relief["inverted_green_median_error_deg"]>relief["median_normal_error_deg"]+8,relief
    assert relief["ao_top20"]-relief["ao_bottom20"]>.06 and relief["ao_bottom20"]<.93,relief
    write(root/"verified.json",dict(reopen=result,precision="RGB16 OpenGL +Y, Gray16 geometric AO",
        work="fixed synthetic geometry only",geometry_projection=True,normal_error=relief,
        production=False,renderer_previews=0))


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--blender",required=True,type=Path,help="trusted Blender 5.3.0 rev 02f0899d78e3 executable")
    p.add_argument("--size",choices=(128,256),type=int,default=128,help="fixed fixture resolution")
    args=p.parse_args()
    exe = args.blender.resolve(strict=True)
    # Retain this private evidence directory for the caller to inspect.
    root=Path(tempfile.mkdtemp(prefix="surface-periodic-projection-"))
    print(root,flush=True)
    env={k:v for k,v in os.environ.items() if not k.startswith(("BLENDER_","PYTHON","XDG_"))}
    for mode in ("make","verify"):
        profile=root/("profile-"+mode)
        profile.mkdir(mode=0o700)
        stage=root
        if mode=="verify":
            # Supply the verifier only a packed library, expected hashes/recipe,
            # and the control's measured statistics. It never reads the high mesh
            # or any original PNG to compute the normal or AO on the tested tile.
            stage=root/"verification"
            stage.mkdir(mode=0o700)
            isolated=stage/"isolated"
            isolated.mkdir(mode=0o700)
            package=root/"package"
            made=json.loads((root/"bake.json").read_bytes())
            if made["relief"]["manifest_sha256"]!=digest(package/"manifest.json"):
                raise RuntimeError("manifest changed before transfer")
            manifest=json.loads((package/"manifest.json").read_bytes())
            shutil.copyfile(package/"material.blend",isolated/"material.blend")
            if digest(isolated/"material.blend")!=manifest["material_sha256"]:
                raise RuntimeError("library copy changed")
            write(stage/"expected.json",dict(manifest=manifest,flat=made["flat_metrics"]))
        env.update(HOME=str(profile),TMPDIR=str(profile),BLENDER_USER_RESOURCES=str(profile/"blender"),
                   XDG_CONFIG_HOME=str(profile/"config"),XDG_CACHE_HOME=str(profile/"cache"),XDG_DATA_HOME=str(profile/"data"))
        with (root/(mode+".log")).open("xb") as f:
            subprocess.run([str(exe),"-b","--factory-startup","--disable-autoexec","--offline-mode",
                "--threads","2","--python-exit-code","3","--python",str(HERE),"--",mode,str(stage),str(args.size)],
                env=env,cwd=profile,stdout=f,stderr=subprocess.STDOUT,check=True,timeout=300)
    print((root/"verification/metrics.json").read_text())


if __name__=="__main__":
    if "--" in sys.argv and "bpy" in sys.modules:
        sys.dont_write_bytecode = True
        import bpy
        if bpy.app.version!=(5,3,0) or bpy.app.build_hash!=b"02f0899d78e3":
            raise RuntimeError("expected Blender 5.3.0 02f0899d78e3")
        mode, work, size = sys.argv[sys.argv.index("--")+1:]
        RES = int(size)
        if RES not in (128,256): raise ValueError("Unsupported fixed fixture size")
        sys.path.insert(0,str(HERE.parents[2]/"tools"))
        {"make":make,"verify":verify}[mode](bpy,Path(work))
    else:
        main()
