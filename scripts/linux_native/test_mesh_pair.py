# SPDX-License-Identifier: GPL-3.0-or-later
"""Create real, open, cylindrical geometric high/low OBJ pairs, not a periodic plane or precomputed maps."""
import argparse,hashlib,json,math,os,re,shutil,subprocess,sys,tempfile,unittest,zipfile
from pathlib import Path
from mesh_pair_input import parse
ROOT=Path(__file__).resolve().parents[2];HERE=Path(__file__).resolve().parent
def key(raw):return hashlib.sha256(raw).hexdigest()
def mesh(low,flat=False,offset=0.,partial=False):
    nx,ny=(32,8) if low else (64,64)
    v=[];tex=[];f=[]
    for j in range(ny+1):
        for i in range(nx+1):
            u=i/nx;t=j/ny
            if not low:u=(u*(.68 if partial else 1.16))-.08;t=t*1.16-.08
            theta=(u-.5)*2*math.pi/3
            h=(.0005 if flat else .0024*math.sin(2*math.pi*(u+.35*t))-.008*math.exp(-((t-.5-.14*(u-.5))/.09)**2)+.0025*math.exp(-(((u-.72)/.1)**2+((t-.72)/.08)**2)))
            r=.075+(0 if low else h)
            v.append("v %.12g %.12g %.12g"%(r*math.sin(theta)+offset,(t-.5)*.16,r*math.cos(theta)))
            if low:tex.append("vt %.12g %.12g"%(u,t))
    for j in range(ny):
        for i in range(nx):
            x=j*(nx+1)+i+1;indices=(x,x+1,x+nx+2,x+nx+1)
            f.append("f "+" ".join(f"{a}/{a}" if low else str(a) for a in indices))
    return ("\n".join(v+tex+f)+"\n").encode()
def cli(req,p,dest,b,*,timeout=730):
    return subprocess.run([str(ROOT/"blenderctl"),"surface-local","mesh-pair-bake-new","--request",str(req),
        "--expected-sha256",key(p),"--blender",str(b),"--output",str(dest)],text=True,capture_output=True,cwd="/",timeout=timeout)
class Input(unittest.TestCase):
 def test_bounded_working_space_for_full_resolution(self):
    from unittest.mock import patch
    sys.path.insert(0,str(ROOT/"tools"))
    import mesh_pair_bake_new as module
    with patch.object(module,"gate"),patch.object(module,"headroom",return_value=(4<<30,8<<30)):
        self.assertRaisesRegex(ValueError,"5 GiB",module.pair_resources,Path("/"),4096)
        self.assertEqual(module.pair_resources(Path("/"),512)["available_memory_bytes"],4<<30)
    with patch.object(module,"gate"),patch.object(module,"headroom",return_value=(2<<30,8<<30)):
        self.assertRaisesRegex(ValueError,"3 GiB",module.pair_resources,Path("/"),2048)
        self.assertEqual(module.pair_resources(Path("/"),1024)["available_memory_bytes"],2<<30)
    with patch.object(module,"gate"),patch.object(module,"headroom",return_value=(7<<30,4<<30)):
        self.assertRaisesRegex(ValueError,"5 GiB",module.pair_resources,Path("/"),4096)

 def test_real_nonplanar_and_invalid_inputs(self):
    low=mesh(True);high=mesh(False);parsed=parse(low,True);self.assertEqual((len(parsed[0]),len(parsed[2])),(297,256))
    self.assertEqual(len(parse(high,False)[2]),4096)
    for bad in [low+b"mtllib reference.mtl\n",low.replace(b"vt 0 0\n",b"vt -1 0\n"),low.replace(b"f 1/1 2/2 35/35 34/34",b"f 1/1 34/34 35/35 2/2"),low+b"v 0 0 inf\n"]:
        with self.assertRaises((ValueError,UnicodeError)):parse(bad,True)
 def test_no_output_for_invalid_source(self):
    with tempfile.TemporaryDirectory() as td:
      d=Path(td);low=d/"mesh.obj";low.write_bytes(mesh(True));f=d/"r.json";dst=d/"new.zip"
      p=json.dumps(dict(schema="surface.mesh-pair.v1",low=dict(path=str(low),sha256="0"*64),high=dict(path=str(low),sha256=key(low.read_bytes())),resolution=128,samples=8,cage_m=.01,ray_distance_m=.03,shading="smooth")).encode();f.write_bytes(p)
      r=cli(f,p,dst,"/bin/false");self.assertNotEqual(r.returncode,0);self.assertFalse(dst.exists());self.assertIn("digest",r.stdout)
def integrate(B,e):
    e.mkdir(mode=0o700)
    with tempfile.TemporaryDirectory() as td:
        d=Path(td);l=d/"low.obj";l.write_bytes(mesh(True));l.chmod(0o400);low_sha=key(l.read_bytes())
        for name,flat,offset in (("miss",False,1.),("partial",False,0.),("flat",True,0.),("groove",False,0.)):
            h=d/(name+"-high.obj");h.write_bytes(mesh(False,flat,offset,partial=name=="partial"));h.chmod(0o400)
            hs=key(h.read_bytes());r=dict(schema="surface.mesh-pair.v1",low=dict(path=str(l),sha256=low_sha),high=dict(path=str(h),sha256=hs),
                 resolution=256,samples=48,cage_m=.014,ray_distance_m=.035,shading="smooth")
            raw=json.dumps(r).encode();q=d/(name+".json");q.write_bytes(raw);dst=e/(name+".zip")
            run=cli(q,raw,dst,B);(e/(name+'.log')).write_text(run.stdout+run.stderr)
            if name in ("miss","partial"):
                assert run.returncode and not dst.exists(),run.stdout
                match=re.search(r"INCOMPLETE_PAIR_PROJECTION: hit=(\d+)/(\d+)",run.stdout)
                assert match is not None,run.stdout
                hit,total=map(int,match.groups());assert total==256*256 and (hit==0 if name=="miss" else .3*total<hit<.85*total)
                assert key(l.read_bytes())==low_sha and key(h.read_bytes())==hs
                continue
            assert run.returncode==0,(run.stdout,run.stderr)
            data=json.loads(run.stdout)["data"];assert data["sha256"]==key(dst.read_bytes()) and not data["accepted"]
            assert key(l.read_bytes())==low_sha and key(h.read_bytes())==hs and l.stat().st_mode&0o777==h.stat().st_mode&0o777==0o400
            folder=e/name;folder.mkdir(mode=0o700)
            with zipfile.ZipFile(dst) as z:
                assert set(z.namelist())=={"coverage.png","ao.png","normal.png","low.blend","request.json","reopen.json","bake.json"}
                for n in z.namelist():(folder/n).write_bytes(z.read(n))
            # Public fixtures are distributable and serve as the independent high / low input record.
            (folder/"source-high.obj").write_bytes(h.read_bytes());(folder/"source-low.obj").write_bytes(l.read_bytes())
            cold=d/("no-source-"+name);cold.mkdir(mode=0o700)
            lowfile=cold/"receiver.blend";shutil.copyfile(folder/"low.blend",lowfile)
            proof=subprocess.run([str(B),"-b","-t","1","--factory-startup","--offline-mode","--disable-autoexec","--python-exit-code","5","--python",str(HERE/"mesh_pair_reopen_probe.py"),"--",str(lowfile),str(l),str(folder/"bake.json")],capture_output=True,text=True,timeout=180)
            (e/(name+"-independent-reopen.txt")).write_text(proof.stdout+proof.stderr)
            print(proof.stdout[-1400:],proof.stderr[-800:],flush=True);assert proof.returncode==0
            assert cli(q,raw,dst,B).returncode and key(dst.read_bytes())==data["sha256"]
        check=subprocess.run([sys.executable,"-B",str(HERE/"mesh_pair_map_probe.py"),str(e/"groove"),"--flat",str(e/"flat")],capture_output=True,text=True)
        (e/"independent-maps.txt").write_text(check.stdout+check.stderr)
        print(check.stdout,check.stderr,flush=True);assert check.returncode==0
if __name__=="__main__":
    a=argparse.ArgumentParser();a.add_argument("--blender",type=Path);a.add_argument("--evidence",type=Path);v=a.parse_args()
    assert unittest.TextTestRunner().run(unittest.defaultTestLoader.loadTestsFromTestCase(Input)).wasSuccessful()
    if v.blender:integrate(v.blender,v.evidence)
