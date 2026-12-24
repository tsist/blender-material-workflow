# SPDX-License-Identifier: GPL-3.0-or-later
"""Boundaries for the public, data-only grid baker on an isolated Linux runner."""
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
import zipfile

from periodic_bake_new import validated
from surface_workflow.jobs import Failure
from test_periodic_bake_new import png

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
N=512
TAU=2*math.pi
SX,SY=.160,.096
AMP=.0035


def check(ok,what):
    if not ok: raise RuntimeError(what)


def key(data):return hashlib.sha256(data).hexdigest()


def relief(u,v):
    return AMP*(.85*math.cos(TAU*2*u)+.65*math.cos(TAU*(2*u+2*v))+.45*math.sin(TAU*4*v))


def request():
    # Physical periods differ across axes. The height is also deliberately
    # invariant under half-period translation in each axis.
    return dict(schema="surface.periodic-grid.v1",name="Rectangular half-period",
        size_mm=[160,96],resolution=N,samples=64,heights_um=[
            [round(relief((i%32)/64,(j%32)/64)*1e6) for i in range(64)] for j in range(64)],
        base_color_linear=[.31,.26,.22],roughness=.37,metallic=.2)


def quiet_checks():
    p=request(); encoded=json.dumps(p).encode()
    check(validated(encoded)==p,"Upper boundary 64x64/512 rejected")
    def invalid(q,expected):
        try: validated(q)
        except (Failure,ValueError,TypeError,RuntimeError) as err:
            check(expected.lower() in str(err).lower(),"Wrong refusal reason: "+str(err))
            return
        raise RuntimeError("Invalid data accepted")
    invalid(json.dumps(dict(p,resolution=1024)).encode(),"resolution")
    invalid(json.dumps(dict(p,heights_um=[[0]*65]*64)).encode(),"64 columns")
    invalid(json.dumps(dict(p,heights_um=[[0]*64]*65)).encode(),"64 rows")
    invalid(encoded[:-1]+b',"resolution":512}',"duplicate")
    invalid(encoded[:-1]+b',"opacity":0.5}',"surface.periodic-grid.v1")
    invalid(json.dumps(dict(p,roughness=float("nan"))).encode(),"out of range float")
    invalid(json.dumps(dict(p,base_color_linear=[0.,0.,float("inf")])).encode(),"out of range float")
    with tempfile.TemporaryDirectory(prefix="surface-grid-negative-") as tmp:
        d=Path(tmp); inp=d/"request.json"; inp.write_bytes(encoded)
        output=d/"occupied.zip"; original=d/"immutable.zip"; original.write_bytes(b"keep")
        output.symlink_to(original)
        cmd=[sys.executable,"-B",str(HERE/"periodic_bake_new.py"),"--request",str(inp),
             "--expected-sha256",key(encoded),"--blender","/bin/false","--output",str(output)]
        p=subprocess.run(cmd,capture_output=True,text=True,timeout=20)
        check(p.returncode!=0 and "already exists" in p.stderr and output.is_symlink() and original.read_bytes()==b"keep",
              "Existing symbolic output was changed")
        linked=d/"linked.json"; linked.symlink_to(inp); dest=d/"new.zip"
        cmd[cmd.index("--request")+1]=str(linked);cmd[-1]=str(dest)
        p=subprocess.run(cmd,capture_output=True,text=True,timeout=20)
        check(p.returncode!=0 and not dest.exists() and "Need 2 GiB" not in p.stderr,"Symbolic input was accepted")
    print("PASS: 64×64/512 accepted by input contract; larger grid/map, duplicate fields, NaN/Inf and symlinks refused")


def metrics(z,req):
    # Independent use of actual PNG bytes. For memory and speed this test uses
    # NumPy only for vector reductions after the strict PNG decoder.
    import numpy as np
    r=json.loads(z.read("manifest.json"))["recipe"]
    geo=json.loads(z.read("source-geometry.json")); proof=json.loads(z.read("reopen-proof.json"))
    check(geo["high_quads"]==64*64*9 and geo["receiver_quads"]==1 and geo["size_m"]==[SX,SY],
          "Wrong rectangular geometry")
    check(proof["packed"] and proof["independent_append"],"Independent material read failed")
    maps={}
    for k,ref in r["maps"].items():
        data=z.read(k+".png")
        check(ref["sha256"]==key(data),"Wrong channel digest "+k)
        if k in ("ao","height","normal"):
            maps[k]=np.asarray(png(data,N,3 if k=="normal" else 1),dtype=np.float64).reshape(N,N,-1)
    u,v=np.meshgrid((np.arange(N)+.5)/N,1-(np.arange(N)+.5)/N)
    phase=TAU*(2*u+2*v)
    dx=-(AMP*TAU/SX)*(1.7*np.sin(TAU*2*u)+1.3*np.sin(phase))
    dy=(AMP*TAU/SY)*(-1.3*np.sin(phase)+1.8*np.cos(TAU*4*v))
    expected=np.stack([-dx,-dy,np.ones_like(dx)],axis=-1)
    expected/=np.linalg.norm(expected,axis=2,keepdims=True)
    actual=maps["normal"]*2-1
    actual/=np.linalg.norm(actual,axis=2,keepdims=True)
    angle=lambda a,b:np.degrees(np.arccos(np.clip(np.sum(a*b,axis=-1),-1,1)))
    err=angle(actual,expected)
    report=dict(normal_p95_deg=float(np.quantile(err,.95)),normal_median_deg=float(np.median(err)))
    true_h=AMP*(.85*np.cos(TAU*2*u)+.65*np.cos(phase)+.45*np.sin(TAU*4*v))
    measured=maps["height"][...,0]*r["height"]["scale_m"]-geo["source_translation_m"]
    report["height_max_error_m"]=float(np.max(np.abs(measured-true_h)))
    # Independent exact interpolation of every frozen high triangle at each
    # actual receiver pixel centre; no use of the producer's BVH.
    grid=np.asarray(req["heights_um"],dtype=float)
    ny,nx=grid.shape
    i=np.floor(u*nx).astype(int); j=np.floor(v*ny).astype(int)
    fx,fy=u*nx-i,v*ny-j
    a=grid[j,i]; b=grid[j,(i+1)%nx]; c=grid[(j+1)%ny,(i+1)%nx]; d=grid[(j+1)%ny,i]
    if geo["triangulation"]=="AC":
        exact=np.where(fx>=fy,a+(b-a)*fx+(c-b)*fy,a+(c-d)*fx+(d-a)*fy)
    elif geo["triangulation"]=="BD":
        exact=np.where(fx+fy<=1,a+(b-a)*fx+(d-a)*fy,c+(d-c)*(1-fx)+(b-c)*(1-fy))
    else:
        raise RuntimeError("Unknown frozen triangles in source evidence")
    report["centre_ray_exact_mesh_max_error_m"]=float(np.max(np.abs(measured-exact*1e-6)))
    rec=json.loads(z.read("bake-proof.json"))["bake"]["channels"]["height"]
    reference=z.read("cycles-height-reference.png")
    check(rec["pass_type"]=="BVH_CENTER_RAY" and rec["coverage"]==N*N and
          rec["cycles_reference"]["pass_type"]=="EMIT" and
          key(reference)==rec["cycles_comparison"]["cycles_height_sha256"],
          "Independent actual Cycles reference is missing")
    reference=np.asarray(png(reference,N,1)).reshape(N,N)
    decoded_max=float(np.max(np.abs(reference-maps["height"][...,0]))*r["height"]["scale_m"])
    report["decoded_cycles_reference_max_error_m"]=decoded_max
    report["producer_cycles_reference_max_error_m"]=rec["cycles_comparison"]["max_error_m"]
    check(report["centre_ray_exact_mesh_max_error_m"]<=2*r["height"]["scale_m"]/65535+1e-6,
          "Centre ray differs from exact triangle interpolation")
    check(abs(decoded_max-rec["cycles_comparison"]["max_error_m"])<=2*r["height"]["scale_m"]/65535,
          "Actual reference and ray comparison disagree")
    ao=maps["ao"][...,0]
    lo,hi=np.quantile(true_h,[.2,.8])
    report["ao_valley_mean"]=float(np.mean(ao[true_h<=lo]))
    report["ao_top_mean"]=float(np.mean(ao[true_h>=hi]))
    # Half-period translated texels represent exactly the same geometry. AO
    # has Monte Carlo noise; measure per-pixel p95 and 8x8 average block p95.
    def blocks(a):
        return a.reshape(N//8,8,N//8,8).mean(axis=(1,3))
    report["half_period"]={}
    for axis in (0,1):
        name=("v" if axis==0 else "u")
        d=np.abs(ao-np.roll(ao,N//2,axis=axis))
        band=np.abs(blocks(ao)-np.roll(blocks(ao),N//16,axis=axis))
        e=np.abs(measured-np.roll(measured,N//2,axis=axis))
        q=angle(actual,np.roll(actual,N//2,axis=axis))
        # Compare the seam-crossing signed AO band difference with the same
        # geometry at the interior half-period line, 32-pixel segments.
        a=np.swapaxes(ao,axis,0)
        seam=a[:4].mean(axis=0)-a[-4:].mean(axis=0)
        middle=a[N//2:N//2+4].mean(axis=0)-a[N//2-4:N//2].mean(axis=0)
        difference=np.abs((seam-middle).reshape(-1,32).mean(axis=1))
        av=np.swapaxes(actual,axis,0); ev=np.swapaxes(expected,axis,0)
        seam_normal=np.abs(angle(av[0],av[-1])-angle(ev[0],ev[-1]))
        report["half_period"][name]=dict(normal_p95_deg=float(np.quantile(q,.95)),
            height_max_m=float(np.max(e)),ao_texel_p95=float(np.quantile(d,.95)),
            ao_block_p95=float(np.quantile(band,.95)),ao_edge_band_max=float(np.max(difference)),
            normal_edge_residual_p95_deg=float(np.quantile(seam_normal,.95)))
    corners=[]
    for j in (0,N-8):
        for i in (0,N-8):
            original=float(ao[j:j+8,i:i+8].mean())
            others=[]
            for dy,dx in ((N//2,0),(0,N//2),(N//2,N//2)):
                y=(j+dy)%N;x=(i+dx)%N
                others.append(float(ao[y:y+8,x:x+8].mean()))
            corners.append(dict(x=i,y=j,mean=original,translated=others,
                                max_difference=max(abs(original-x) for x in others)))
    report["ao_corners"]=corners
    report["seam_visual_review"]=False
    return report


def integrate(blender,evidence):
    import numpy as np
    evidence.mkdir(mode=0o700,parents=False,exist_ok=False)
    with tempfile.TemporaryDirectory(prefix="surface-grid-boundary-") as tmp:
        d=Path(tmp); p=request(); raw=json.dumps(p).encode(); inp=d/"input.json"; inp.write_bytes(raw)
        dest=d/"sample.zip"
        # This intentionally checks the user-facing public entry, not a test
        # worker or fixture shortcut. The earlier standalone route is retained.
        cli=ROOT/"blenderctl"
        discover=subprocess.run([str(cli),"discover","--product","surface","--actions"],
                                check=True,capture_output=True,text=True,timeout=30,cwd=ROOT)
        check("surface-local.periodic-bake-new" in discover.stdout,"Public discover missing")
        helpout=subprocess.run([str(cli),"surface-local","periodic-bake-new","--help"],
                               check=True,capture_output=True,text=True,timeout=30,cwd=ROOT)
        check("--expected-sha256" in helpout.stdout,"Public help missing pin")
        command=[str(cli),"surface-local","periodic-bake-new","--request",str(inp),
                 "--expected-sha256",key(raw),"--blender",str(blender),"--output",str(dest)]
        run=subprocess.run(command,cwd=ROOT,capture_output=True,text=True,timeout=780)
        (evidence/"public.log").write_text(run.stdout+"\n"+run.stderr,encoding="utf8")
        check(run.returncode==0,"Public bounded numeric bake failed")
        reply=json.loads(run.stdout); data=reply["data"]
        check(reply["ok"] and data["sha256"]==key(dest.read_bytes()) and
              data["bake"]["coverage"]==dict(covered=N*N,total=N*N,missing=0),"Public projection receipt mismatch")
        with zipfile.ZipFile(dest) as z:
            check(z.read("source-grid.json")==raw,"Source input changed")
            report=metrics(z,p)
        # Save real metrics even if a stricter boundary fails; no success is
        # inferred merely from seam diagnostics or an archived material.
        (evidence/"boundary-metrics.json").write_text(json.dumps(report,indent=2),encoding="utf8")
        shutil.copyfile(dest,evidence/"rectangular-periodic-data.zip")

        # Route the actual, newly published six maps (including physical
        # height) through the converter and editable-map public CLI. Do not
        # substitute the old fixed fixture or a hand-written maps request.
        unpack=d/"tile"; unpack.mkdir()
        with zipfile.ZipFile(dest) as z:
            emitted=json.loads(z.read("manifest.json"))["recipe"]["maps"]
            for name in ("manifest.json",*(k+".png" for k in emitted)):
                (unpack/name).write_bytes(z.read(name))
        source=unpack/"manifest.json"; spec=d/"maps.json"
        convert=[sys.executable,"-B",str(ROOT/"skills/blender-material-authoring/scripts/tile_variant.py"),
                 str(source),str(spec),"--expected-sha256",key(source.read_bytes()),"--maps-only"]
        converted=subprocess.run(convert,cwd=ROOT,capture_output=True,text=True,timeout=30)
        (evidence/"six-map-convert.log").write_text(converted.stdout+"\n"+converted.stderr,encoding="utf8")
        check(converted.returncode==0 and json.loads(converted.stdout)["sha256"]==key(spec.read_bytes()),
              "New six-map converter failed")
        receiver=d/"editable.blend"
        route=[str(cli),"surface-local","maps-new","--request",str(spec),"--expected-sha256",
               key(spec.read_bytes()),"--blender",str(blender),"--output",str(receiver)]
        ret=subprocess.run(route,cwd=ROOT,capture_output=True,text=True,timeout=400)
        (evidence/"six-map-maps-new.log").write_text(ret.stdout+"\n"+ret.stderr,encoding="utf8")
        check(ret.returncode==0,"Actual six-map editable material rebuild failed")
        received=json.loads(ret.stdout)["data"]
        expected={k:v["sha256"] for k,v in emitted.items()}
        check(received["maps"]==expected and received["cold_reopen"],"Rebuilt six-map receiver differs")
        shutil.copyfile(receiver,evidence/"rectangular-editable.blend")
        check(report["normal_p95_deg"]<8 and report["height_max_error_m"]<.0006,
              "Normal or height diverges from rectangular analytic source")
        check(report["ao_top_mean"]-report["ao_valley_mean"]>.035,"No actual AO relief contrast")
        for name,row in report["half_period"].items():
            check(row["normal_p95_deg"]<.5 and row["height_max_m"]<.00001,
                  "Half-period geometric continuity failed: "+name)
            # For 64 stochastic samples, exact AO equality is not promised.
            # Aggregate comparison detects systematic periodic seams rather
            # than classifying single-sample random differences as a seam.
            check(row["ao_texel_p95"]<.30 and row["ao_block_p95"]<.08 and row["ao_edge_band_max"]<.08,
                  "Excessive AO periodic variation: "+name)
            check(row["normal_edge_residual_p95_deg"]<4,"Normal edge mismatch: "+name)
        check(max(c["max_difference"] for c in report["ao_corners"])<.08,"Excessive AO corner variation")
        keep=key(dest.read_bytes())
        rejection=subprocess.run(command,cwd=ROOT,capture_output=True,text=True,timeout=30)
        check(rejection.returncode!=0 and key(dest.read_bytes())==keep,"Existing public package was overwritten")
        failed_path=d/"no-partial.zip"
        fault=command.copy()
        fault[fault.index("--blender")+1]="/bin/false"
        fault[-1]=str(failed_path)
        failed=subprocess.run(fault,cwd=ROOT,capture_output=True,text=True,timeout=30)
        check(failed.returncode!=0 and "Blender produce failed" in failed.stdout+failed.stderr
              and not failed_path.exists(),"Failed process published partial result or failed for another reason")
        print("PASS: actual public 512x512/64x64 rectangular projection and measured half-period, edges and corners")


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--blender",type=Path)
    p.add_argument("--evidence",type=Path)
    args=p.parse_args()
    quiet_checks()
    if args.blender:
        check(args.evidence is not None,"Provide new evidence directory")
        integrate(args.blender,args.evidence)
