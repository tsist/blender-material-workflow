# SPDX-License-Identifier: GPL-3.0-or-later
"""A real connected geometric pair, seam-split into two padded UV rectangles."""
import argparse,hashlib,json,os,re,struct,subprocess,sys,tempfile,unittest,zipfile,zlib
from pathlib import Path
from mesh_pair_input import parse
from mesh_pair_uv_islands import SCHEMA,island_layout,expected_rows,verify_coverage_png,certify
from test_mesh_pair import mesh

ROOT=Path(__file__).resolve().parents[2]
N=512
RECTS=((32,32,224,480),(288,32,480,480))
PADDING=16

def key(raw):return hashlib.sha256(raw).hexdigest()
def need(ok,why):
    if not ok:raise RuntimeError(why)

def low_fixture(rects=RECTS,mirror=False,partial_seam=False):
    # Geometry/order/face winding are exactly those of the original curved
    # low fixture. Only the corner UV indices are changed.
    v,_,faces,_=parse(mesh(True),True)
    xyz=["v %.12g %.12g %.12g"%p for p in v]
    uv=[];lookup={}
    width=33
    for chart,(x0,y0,x1,y1) in enumerate(rects):
        for j in range(9):
            for i in range(17):
                u=1-i/16 if mirror and chart==1 else i/16
                lookup[chart,i+chart*16,j]=len(uv)+1
                uv.append("vt %.12g %.12g"%((x0+(x1-x0)*u)/N,(y0+(y1-y0)*j/8)/N))
    if partial_seam:lookup[1,16,0]=lookup[0,16,0]
    lines=[]
    for idx,f in enumerate(faces):
        chart=0 if idx%32<16 else 1
        coords=[(a%width,a//width) for a in f]
        lines.append("f "+" ".join("%d/%d"%(a+1,lookup[chart,i,j]) for a,(i,j) in zip(f,coords)))
    return ("\n".join(xyz+uv+lines)+"\n").encode()

def partial_high():
    # Real connected subset of the already designed high mesh: remove every
    # face and unused vertex beyond column 40 of the 64-cell high. The
    # receiver still spans the whole cylinder, with two unchanged UV islands.
    vertices,_,faces,_=parse(mesh(False),False)
    keep=[f for f in faces if all(v%65<=40 for v in f)]
    used=sorted({v for f in keep for v in f});index={v:i+1 for i,v in enumerate(used)}
    return ("\n".join(["v %.12g %.12g %.12g"%vertices[i] for i in used]+
             ["f "+" ".join(str(index[i]) for i in f) for f in keep])+"\n").encode()

def layout(raw, padding=PADDING):
    return island_layout(*parse(raw,True,rect_islands=True),N,padding)

def make_request(low,high, **extra):
    out=dict(schema=SCHEMA,uv_padding_px=PADDING,low=dict(path=str(low),sha256=key(low.read_bytes())),
             high=dict(path=str(high),sha256=key(high.read_bytes())),resolution=N,samples=64,
             cage_m=.014,ray_distance_m=.035,shading="smooth")
    out.update(extra)
    return out

def cli(req,output,blender):
    return subprocess.run([str(ROOT/"blenderctl"),"surface-local","mesh-pair-bake-new","--request",str(req),
        "--expected-sha256",key(req.read_bytes()),"--blender",str(blender),"--output",str(output)],
        text=True,capture_output=True,cwd=ROOT,timeout=730)

class InputTests(unittest.TestCase):
    def test_true_split_and_old_path_unchanged(self):
        data=low_fixture(); v,t,f,ft=parse(data,True,rect_islands=True)
        old=parse(mesh(True),True)
        self.assertEqual((v,f),(old[0],old[2]))
        self.assertEqual((len(v),len(t),len(f)),(297,306,256))
        proof=layout(data)
        self.assertEqual([r["rect_px"] for r in proof["charts"]],[list(q) for q in RECTS])
        self.assertEqual((proof["expected_hit"],proof["unused"],len(proof["seam_edges"])),(172032,90112,8))
        self.assertEqual(sum(sum(row) for row in expected_rows(proof)),172032)
        with self.assertRaisesRegex(ValueError,"Single uncut UV chart"):parse(data,True)
    def test_bad_atlases(self):
        cases=[
            (low_fixture(((32,32,224,480),(208,32,400,480))),"Overlapping|Repeated"),
            (low_fixture(((32,32,224,480),(240,32,432,480))),"gutter"),
            (low_fixture(((0,32,192,480),(288,32,480,480))),"outer gutter"),
            (low_fixture(((32.5,32,224,480),(288,32,480,480))),"texel boundaries"),
            (low_fixture(mirror=True),"mirrored|Mirrored|orientation"),
            (low_fixture(partial_seam=True),"UV|seam|mirrored|Mirrored"),
            (low_fixture().replace(b"vt 0.0625 0.0625",b"vt -0.01 0.0625",1),"outside"),
            (low_fixture()+b"vt 0.5 0.5\n","Unused|Repeated"),
        ]
        for case,why in cases:
            with self.subTest(why=why):
                with self.assertRaisesRegex(ValueError,why):layout(case)
    def test_4k_expected_domain(self):
        proof=island_layout(*parse(low_fixture(),True,rect_islands=True),4096,64)
        self.assertEqual([r["rect_px"] for r in proof["charts"]],
                         [[256,256,1792,3840],[2304,256,3840,3840]])
        self.assertEqual((proof["expected_hit"],proof["unused"],len(proof["seam_edges"])),(11010048,5767168,8))
        self.assertEqual(sum(sum(row) for row in expected_rows(proof)),11010048)
    def test_geometric_vertex_pinch(self):
        # Two separate quads touch only at their common geometry vertex; the
        # inherited edge-manifold check alone permits that pinch.
        raw=b"""v 0 0 0
v 1 0 0
v 1 1 0
v 0 1 0
v -1 0 0
v -1 -1 0
v 0 -1 0
vt .0625 .0625
vt .4375 .0625
vt .4375 .9375
vt .0625 .9375
vt .5625 .0625
vt .9375 .0625
vt .9375 .9375
vt .5625 .9375
f 1/1 2/2 3/3 4/4
f 1/5 5/6 6/7 7/8
"""
        parsed=parse(raw,True,rect_islands=True)
        self.assertEqual(len(parsed[0]),7)
        with self.assertRaisesRegex(ValueError,"Disconnected geometric vertex fan"):
            island_layout(*parsed,N,PADDING)
    def test_native_mask_contract_rejects_missing_and_extra_pixels(self):
        # Synthetic mask only tests the independent decoder. It is never
        # substituted for an actual Cycles result.
        proof=layout(low_fixture()); rows=list(expected_rows(proof))
        def png_for(rows):
            def chunk(tag,data):return struct.pack(">I",len(data))+tag+data+struct.pack(">I",zlib.crc32(tag+data))
            pix=b"".join(b"\0"+bytes(v for slot in row for v in (255*slot,255*slot)) for row in rows[::-1])
            return b"\x89PNG\r\n\x1a\n"+chunk(b"IHDR",struct.pack(">IIBBBBB",N,N,16,0,0,0,0))+chunk(b"IDAT",zlib.compress(pix))+chunk(b"IEND",b"")
        with tempfile.TemporaryDirectory() as folder:
            file=Path(folder)/"probe.png";file.write_bytes(png_for(rows))
            self.assertEqual(verify_coverage_png(file,proof),172032)
            for x,y,replace in ((32,32,0),(240,40,1)):
                changed=rows.copy();row=bytearray(changed[y]);row[x]=replace;changed[y]=bytes(row)
                file.write_bytes(png_for(changed))
                with self.assertRaisesRegex(ValueError,"(?i)coverage pixels differ"):
                    verify_coverage_png(file,proof)
    def test_calibrated_native_footprint_contract(self):
        proof=layout(low_fixture());center=list(expected_rows(proof))
        def png_for(rows):
            def chunk(tag,data):return struct.pack(">I",len(data))+tag+data+struct.pack(">I",zlib.crc32(tag+data))
            pix=b"".join(b"\0"+bytes(v for slot in row for v in (255*slot,255*slot)) for row in rows[::-1])
            return b"\x89PNG\r\n\x1a\n"+chunk(b"IHDR",struct.pack(">IIBBBBB",N,N,16,0,0,0,0))+chunk(b"IDAT",zlib.compress(pix))+chunk(b"IEND",b"")
        def change(rows,x,y,code):
            new=rows.copy(); row=bytearray(new[y]);row[x]=code;new[y]=bytes(row);return new
        # These tiny synthetic maps test the gate only; no actual bake or
        # coverage claim is supplied by the test. The real CI invokes Blender.
        good=center.copy()
        for x0,y0,x1,y1 in RECTS:
            for y in range(y0,y1+1):
                row=bytearray(good[y]);row[x0:x1+1]=b"\1"*(x1-x0+1);good[y]=bytes(row)
        with tempfile.TemporaryDirectory() as folder:
            p=Path(folder);hi=p/"native-coverage.png";fp=p/"native-footprint.png";out=p/"coverage.png"
            def run(h,l,output=None,existing=None):
                hi.write_bytes(png_for(h));fp.write_bytes(png_for(l))
                return certify(hi,fp,proof,output=output,existing=existing)
            report=run(good,good,output=out);self.assertEqual(report["fringe_count"],1282)
            self.assertEqual(report["certified_hit"],172032)
            self.assertEqual(verify_coverage_png(out,proof),172032)
            self.assertEqual(run(good,good,existing=out),report)
            # Rejected despite the same valid interior or even the same total:
            cases=[
                (change(good,32,32,0),good,"misses a geometric centre"),
                (change(good,31,38,1),good,"outside calibrated"),
                (change(good,226,38,1),change(good,226,38,1),"outside verified"),
                (change(good,224,40,0),good,"disagree at the fringe"),
                (good,change(good,32,32,0),"misses a geometric centre"),
            ]
            for raw,foot,reason in cases:
                with self.assertRaisesRegex(ValueError,reason):run(raw,foot,existing=out)
            out.write_bytes(png_for(good))
            with self.assertRaisesRegex(ValueError,"not actual high coverage intersected"):
                run(good,good,existing=out)

    def test_legacy_schema_and_new_invalid_request_do_not_publish(self):
        with tempfile.TemporaryDirectory() as folder:
            d=Path(folder); low=d/"low.obj"; high=d/"high.obj"; low.write_bytes(low_fixture());high.write_bytes(mesh(False))
            req=d/"request.json";dest=d/"result.zip"
            old=make_request(low,high,schema="surface.mesh-pair.v1");del old["uv_padding_px"]
            req.write_text(json.dumps(old));res=cli(req,dest,"/bin/false")
            self.assertNotEqual(res.returncode,0);self.assertIn("Single uncut UV chart",res.stdout);self.assertFalse(dest.exists())
            for arg,reason in ((dict(uv_padding_px=2),"gutter"), (dict(resolution=8192),"4096"),(dict(resolution=1024),"Rectangular atlas"),
                               (dict(uv_padding_px=float("nan")),"Out of range")):
                req.write_text(json.dumps(make_request(low,high,**arg)))
                res=cli(req,dest,"/bin/false")
                self.assertNotEqual(res.returncode,0);self.assertIn(reason,res.stdout+res.stderr);self.assertFalse(dest.exists())

def fixtures(folder):
    folder.mkdir(mode=0o700,parents=False,exist_ok=False)
    lo=folder/"source-low.obj";lo.write_bytes(low_fixture());lo.chmod(0o400)
    for label,flat,offset in (("relief",False,0.),("flat",True,0.),("miss",False,1.),("partial",False,0.)):
        hi=folder/("source-"+label+"-high.obj")
        hi.write_bytes(partial_high() if label=="partial" else mesh(False,flat,offset));hi.chmod(0o400)
        q=folder/(label+".json");q.write_text(json.dumps(make_request(lo,hi)),encoding="utf8")
    (folder/"expected-layout.json").write_text(json.dumps(layout(lo.read_bytes()),indent=2),encoding="utf8")

def integration(blender,evidence):
    evidence.mkdir(mode=0o700)
    fixture=evidence/"public-fixture";fixtures(fixture)
    original={p.name:(key(p.read_bytes()),p.stat().st_mode&0o777) for p in fixture.glob("*.obj")}
    for label in ("miss","partial","flat","relief"):
        req=fixture/(label+".json");output=evidence/(label+".zip")
        run=cli(req,output,blender);(evidence/(label+".log")).write_text(run.stdout+"\n"+run.stderr)
        if label in ("miss","partial"):
            count=re.search(r"INCOMPLETE_ISLAND_PROJECTION: missing=(\d+)",run.stdout+run.stderr)
            need(run.returncode!=0 and count is not None and not output.exists(),
                 "Translated or partial high must actually fail centre coverage")
            observed=int(count.group(1))
            need(observed==172032 if label=="miss" else 0<observed<172032,
                 "Negative control did not measure the intended complete/partial miss")
            continue
        need(run.returncode==0,"Actual atlas projection failed in "+label+": "+(run.stdout+run.stderr)[-3500:])
        rec=json.loads(run.stdout)["data"]
        need(rec["sha256"]==key(output.read_bytes()) and not rec["accepted"],"Wrong output archive")
        need(rec["bake"]["coverage"]==dict(hit=172032,total=172032,image_total=262144,unused=90112,unexpected=0),
             "Wrong actual atlas coverage")
        got=evidence/label;got.mkdir(mode=0o700)
        with zipfile.ZipFile(output) as z:
            need(set(z.namelist())=={"coverage.png","ao.png","normal.png","low.blend","request.json",
                 "reopen.json","bake.json","uv-layout.json","native-coverage.png","native-footprint.png"} and z.testzip() is None,"Wrong native archive")
            for name in z.namelist():(got/name).write_bytes(z.read(name))
        actual=json.loads((got/"uv-layout.json").read_bytes())
        need(actual==layout((fixture/"source-low.obj").read_bytes()),"Wrong UV layout proof")
        real=certify(got/"native-coverage.png",got/"native-footprint.png",actual,existing=got/"coverage.png")
        need(verify_coverage_png(got/"coverage.png",actual)==172032 and real==rec["bake"]["rasterization"],
             "Wrong actual calibrated or certified coverage")
        previous=key(output.read_bytes());reject=cli(req,output,blender)
        need(reject.returncode!=0 and key(output.read_bytes())==previous,"Overwrite happened")
    need(original=={p.name:(key(p.read_bytes()),p.stat().st_mode&0o777) for p in fixture.glob("*.obj")},
         "Source geometry was changed")
    print("PASS: genuine curved shared seam, two rectangular islands, actual coverage and packed normal/AO independent reopen")

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--blender",type=Path);p.add_argument("--evidence",type=Path)
    p.add_argument("--fixture-only",type=Path);a=p.parse_args()
    need(unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(InputTests)).wasSuccessful(),
         "Input guard failed")
    if a.fixture_only:fixtures(a.fixture_only)
    if a.blender:integration(a.blender,a.evidence)
