# SPDX-License-Identifier: GPL-3.0-or-later
"""Public numeric-grid projection acceptance. Test only generated, public synthetic data."""
import argparse
import hashlib
import json
import math
from pathlib import Path
import struct
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
import zlib

HERE=Path(__file__).resolve().parent
TAU=2*math.pi
SIZE=.125
AMP=.006


def surface(u,v):
    return AMP*(.85*math.cos(TAU*2*u)+.65*math.cos(TAU*(u+v))+.45*math.sin(TAU*3*v))


def request(flat=False):
    return dict(schema="surface.periodic-grid.v1",name="Flat" if flat else "Relief",
                size_mm=[125,125],resolution=128,samples=16 if flat else 64,
                heights_um=[[0 if flat else round(surface(i/48,j/48)*1e6)
                             for i in range(48)] for j in range(48)],
                base_color_linear=[.25,.32,.38],roughness=.45,metallic=0.)


def key(data):
    return hashlib.sha256(data).hexdigest()


def cmd(file,dest,blender,expected=None):
    return [str(HERE.parents[1]/"blenderctl"),"surface-local","periodic-bake-new","--request",str(file),
            "--expected-sha256",expected or key(file.read_bytes()),"--blender",str(blender),"--output",str(dest)]


class InvalidTest(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.folder=Path(self.tmp.name)
        self.input=self.folder/"grid.json"
        self.dest=self.folder/"package.zip"
        self.req=request()
    def invalid(self,req,expected=None):
        self.input.write_text(json.dumps(req),encoding="utf8")
        r=subprocess.run(cmd(self.input,self.dest,"/bin/false",expected),capture_output=True,text=True,timeout=10)
        self.assertNotEqual(r.returncode,0)
        reply=json.loads(r.stdout)
        self.assertFalse(reply["ok"])
        self.assertNotIn("Blender produce failed",reply["error"]["message"])
        self.assertFalse(self.dest.exists())
    def test_mutable_reference_and_extra_field(self):
        self.invalid(self.req,"0"*64)
        self.invalid(dict(self.req,source="/unknown/artist.blend"))
        self.invalid(dict(self.req,samples=99999))
    def test_numeric_geometry_and_wrap_slope(self):
        self.invalid(dict(self.req,heights_um=[[0.25]*4]*4))
        self.invalid(dict(self.req,heights_um=[[0]*3]*4))
        self.invalid(dict(self.req,heights_um=[[True]*4]*4))
        # All interior adjacent samples are below the limit, but the
        # toroidal wrap across the x edge exceeds it.
        self.invalid(dict(self.req,size_mm=[20,1000],
            heights_um=[[0]*54+[400*(i+1) for i in range(10)] for _ in range(4)]))
        self.invalid(dict(self.req,size_mm=[0,125]))
    def test_no_overwrite_even_for_valid_data(self):
        self.input.write_text(json.dumps(self.req),encoding="utf8")
        self.dest.write_bytes(b"protected")
        r=subprocess.run(cmd(self.input,self.dest,"/bin/false"),capture_output=True,text=True,timeout=10)
        self.assertIn("already exists",json.loads(r.stdout)["error"]["message"])
        self.assertEqual(self.dest.read_bytes(),b"protected")


def require(ok,message):
    if not ok: raise RuntimeError(message)


def png(raw,dim,colors):
    # The official Cycles PNG writer supplies unfiltered scanlines and 16-bit
    # channels. Decode those actual payloads independently in ordinary Python.
    require(raw[:8]==b"\x89PNG\r\n\x1a\n","Invalid PNG")
    i=8; body=[]; tags=[]
    while i+12<=len(raw):
        n,tag=struct.unpack_from(">I4s",raw,i)
        data=raw[i+8:i+8+n]; crc=struct.unpack_from(">I",raw,i+8+n)[0]
        require(zlib.crc32(data,zlib.crc32(tag))==crc,"PNG CRC")
        tags.append(tag)
        if tag==b"IHDR":
            require(struct.unpack(">IIBBBBB",data)==(dim,dim,16,2 if colors==3 else 0,0,0,0),"PNG shape")
        elif tag==b"IDAT": body.append(data)
        i+=n+12
    require(tags[0]==b"IHDR" and tags[-1]==b"IEND" and i==len(raw),"Incomplete PNG")
    sample=zlib.decompress(b"".join(body)); stride=1+2*dim*colors
    require(len(sample)==dim*stride and all(sample[j*stride]==0 for j in range(dim)),"PNG scanlines")
    data=b"".join(sample[j:j+stride-1] for j in range(1,len(sample),stride))
    return [tuple(x/65535 for x in row) for row in struct.iter_unpack(">"+"H"*colors,data)]


def angle(a,b):
    n1=math.sqrt(sum(v*v for v in a)); n2=math.sqrt(sum(v*v for v in b))
    return math.degrees(math.acos(min(1.,max(-1.,sum(x*y for x,y in zip(a,b))/(n1*n2)))))


def stats(z,req):
    def j(name):return json.loads(z.read(name))
    manifest=j("manifest.json"); recipe=manifest["recipe"]; geo=j("source-geometry.json")
    check=j("reopen-proof.json")
    require(manifest["schema"]=="surface.tile.package.v1" and not manifest["accepted"] and check["packed"]
            and check["independent_append"] and geo["high_quads"]==48*48*9
            and geo["receiver_quads"]==1,"Projection provenance")
    require(key(z.read("material.blend"))==manifest["material_sha256"],"Corrupted library")
    maps={}
    for k,entry in recipe["maps"].items():
        raw=z.read(k+".png")
        require(entry["path"]==k+".png" and key(raw)==entry["sha256"],"Corrupted channel "+k)
        maps[k]=png(raw,128,3 if k in ("base_color","normal") else 1)
    angular=[]; reversed_y=[]; samples=[]; height_errors=[]; ray_errors=[]
    grid=req["heights_um"]; ny,nx=len(grid),len(grid[0])
    check=j("bake-proof.json")["bake"]["channels"]["height"]
    require(check["pass_type"]=="BVH_CENTER_RAY" and check["coverage"]==128**2 and
            check["cycles_reference"]["pass_type"]=="EMIT" and
            key(z.read("cycles-height-reference.png"))==check["cycles_comparison"]["cycles_height_sha256"],
            "Missing actual separate Cycles height reference")
    for i,texel in enumerate(maps["normal"]):
        u=(i%128+.5)/128
        v=1-(i//128+.5)/128
        flat=req["name"]=="Flat"
        dx=-(AMP*TAU/SIZE)*(1.7*math.sin(TAU*2*u)+.65*math.sin(TAU*(u+v))) if not flat else 0.
        dy=(AMP*TAU/SIZE)*(-.65*math.sin(TAU*(u+v))+1.35*math.cos(TAU*3*v)) if not flat else 0.
        value=tuple(2*t-1 for t in texel)
        normal=(-dx,-dy,1.)
        angular.append(angle(value,normal))
        reversed_y.append(angle((value[0],-value[1],value[2]),normal))
        h=0 if flat else surface(u,v)
        sample=maps["height"][i][0]*recipe["height"]["scale_m"]
        height_errors.append(abs(sample-(h+geo["source_translation_m"])))
        # Independently evaluate the exact piecewise triangular cell at each
        # receiver centre, not the analytic sine or a copied periodic pixel.
        gi,gj=int(u*nx),int(v*ny); fx,fy=u*nx-gi,v*ny-gj
        a=grid[gj][gi]; b=grid[gj][(gi+1)%nx]
        c=grid[(gj+1)%ny][(gi+1)%nx]; d=grid[(gj+1)%ny][gi]
        if geo["triangulation"]=="AC":
            exact=a+(b-a)*fx+(c-b)*fy if fx>=fy else a+(c-d)*fx+(d-a)*fy
        elif geo["triangulation"]=="BD":
            exact=a+(b-a)*fx+(d-a)*fy if fx+fy<=1 else c+(d-c)*(1-fx)+(b-c)*(1-fy)
        else:
            raise RuntimeError("Missing consistent frozen triangle evidence")
        ray_errors.append(abs(sample-(exact*1e-6+geo["source_translation_m"])))
        samples.append((h,maps["ao"][i][0]))
    n=len(samples); ranked=sorted(samples); fifth=n//5
    av=lambda rows:sum(v[1] for v in rows)/len(rows)
    median=lambda seq:sorted(seq)[n//2]
    result=dict(normal_median=median(angular),normal_p95=sorted(angular)[int(.95*n)],
                wrong_green_median=median(reversed_y),ao_mean=av(samples),
                ao_bottom20=av(ranked[:fifth]),ao_top20=av(ranked[-fifth:]),
                height_max_error_m=max(height_errors),exact_mesh_ray_max_error_m=max(ray_errors),
                cycles_reference=check["cycles_comparison"])
    require(max(ray_errors)<=2*recipe["height"]["scale_m"]/65535+1e-6,
            "Centre ray does not match independent frozen triangle interpolation")
    reference=png(z.read("cycles-height-reference.png"),128,1)
    decoded_difference=max(abs(a[0]-b[0]) for a,b in zip(reference,maps["height"]))*recipe["height"]["scale_m"]
    require(abs(decoded_difference-check["cycles_comparison"]["max_error_m"])<=2*recipe["height"]["scale_m"]/65535,
            "Actual reference and centre-ray comparison disagree")
    # Constant channels still come from real Cycles EMIT, not generated PNGs.
    def srgb(v): return 12.92*v if v<=.0031308 else 1.055*v**(1/2.4)-.055
    require(max(abs(px[0]-req["roughness"]) for px in maps["roughness"])<=2/65535 and
            max(abs(px[0]-req["metallic"]) for px in maps["metallic"])<=2/65535,
            "Incorrect real scalar pass")
    require(max(abs(v-srgb(target)) for px in maps["base_color"] for v,target in zip(px,req["base_color_linear"]))<=2/65535,
            "Incorrect real base colour pass")
    return result


def integration(blender,evidence):
    evidence.mkdir(mode=0o700)
    with tempfile.TemporaryDirectory(prefix="surface-grid-fixtures-") as tmp:
        d=Path(tmp)
        reports={}
        for flat in (True,False):
            req=request(flat); label=req["name"].lower()
            inp=d/(label+".json"); inp.write_text(json.dumps(req))
            dst=d/(label+".zip")
            r=subprocess.run(cmd(inp,dst,blender),capture_output=True,text=True,timeout=780)
            (evidence/(label+".log")).write_text(r.stdout+"\n"+r.stderr,encoding="utf8")
            require(r.returncode==0,"Public projection entry failed; see "+label+".log")
            reply=json.loads(r.stdout)
            require(reply["ok"] and reply["command"]=="surface-local.periodic-bake-new" and reply["job_id"] is None,"Expected new public output only")
            result=reply["data"]
            require(result["sha256"]==key(dst.read_bytes()) and result["bake"]["coverage"]["missing"]==0,
                    "Wrong archive or incomplete coverage")
            with zipfile.ZipFile(dst) as z:
                require(z.read("source-grid.json")==inp.read_bytes(),"Wrong consumed grid")
                report=stats(z,req)
            require(report["height_max_error_m"]<.0008,"Height differs from source geometry")
            if flat:
                require(report["normal_p95"]<.5 and report["ao_mean"]>.995,"Flat negative control failed")
            else:
                require(report["normal_p95"]<8 and report["wrong_green_median"]>report["normal_median"]+8
                        and report["ao_top20"]-report["ao_bottom20"]>.06,"Relief normal/AO control failed")
                shutil.copyfile(dst,evidence/"public-relief-material.zip")
            reports[label]=report
        (evidence/"grid-projection-metrics.json").write_text(json.dumps(reports,indent=2),encoding="utf8")
        print("PASS: public numeric input to real six-map CPU projection, independent material, flat and relief controls")


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--blender",type=Path)
    p.add_argument("--evidence",type=Path)
    a=p.parse_args()
    outcome=unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(InvalidTest))
    require(outcome.wasSuccessful(),"Input protection regression")
    if a.blender:
        require(a.evidence is not None,"Use a new evidence directory")
        integration(a.blender,a.evidence)
