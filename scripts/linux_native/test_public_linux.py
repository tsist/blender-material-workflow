# SPDX-License-Identifier: GPL-3.0-or-later
"""Real public Linux subprocesses: discovery, guarded routes and scalar PNG creation."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest
import zlib

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT/"tools/blenderctl"))
import surface_cli
CTL=ROOT/"blenderctl"
def sha(b): return hashlib.sha256(b).hexdigest()
def dump(path,obj): path.write_text(json.dumps(obj,ensure_ascii=False),"utf8"); return sha(path.read_bytes())
def cli(*args):
    r=subprocess.run([str(CTL),*map(str,args)],cwd="/",capture_output=True,text=True,timeout=80)
    return r.returncode,json.loads(r.stdout)
def png(w,h,bits,values):
    def chunk(tag,data):return struct.pack(">I",len(data))+tag+data+struct.pack(">I",zlib.crc32(tag+data))
    rows=b"".join(b"\0"+b"".join(i.to_bytes(bits//8,"big") for i in values[y*w:(y+1)*w]) for y in range(h))
    return b"\x89PNG\r\n\x1a\n"+chunk(b"IHDR",struct.pack(">IIBBBBB",w,h,bits,0,0,0,0))+chunk(b"IDAT",zlib.compress(rows))+chunk(b"IEND",b"")
@unittest.skipUnless(sys.platform=="linux","Linux entry point")
class LinuxCLI(unittest.TestCase):
    def test_registry_and_managed_calls(self):
        code,r=cli("discover","--product","surface","--actions")
        rows=r["data"]["actions"]["items"];self.assertEqual(code,0)
        self.assertEqual({x["action_id"] for x in rows if x["host_supported"]},{"surface.describe","surface-local.author-new","surface-local.mask-new","surface-local.maps-new","surface-project.compose","surface-batch.compose","surface-local.grip-rebind-prepare","surface-local.grip-rebind-new","surface-local.grip-rebind-status","surface-local.grip-rebind-recover","surface-local.revision-maps-check","surface-local.assembly-export-new","surface-local.assembly-receive-new","surface-local.periodic-bake-new","surface-local.mesh-pair-bake-new","surface-local.inspect-object","surface-local.catalog-apply-new","surface-local.extract-slot-new","surface-local.portable-slot-check"})
        self.assertEqual(len(rows),50)
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); job=root/"jobs"; request=root/"request.json";key=dump(request,{})
            subs=next(a for a in surface_cli.parser()._actions if isinstance(a,argparse._SubParsersAction))
            vals=dict(request=str(request),file=str(root/"project.blend"),request_id="audit",expected_sha256=key,
                      object="Sample",uv="UVMap",review=str(request),params=str(request),manifest=str(request),action="verify")
            for name,cmd in subs.choices.items():
                with self.subTest(name=name):
                    args=[]
                    for act in cmd._actions:
                        if act.required or (name=="run" and act.dest=="request"):
                            if act.option_strings:args.append(act.option_strings[0])
                            args.append(vals[act.dest])
                    code,r=cli("--jobs-dir",job,"surface",name,*args)
                    if name=="describe":
                        self.assertEqual(code,0);self.assertFalse(r["data"]["offline_jobs"])
                    else:
                        self.assertEqual((code,r["job_id"],r["error"]["code"]),(10,None,"UNSUPPORTED"))
                    self.assertFalse(job.exists())
        row=next(x for x in rows if x["action_id"]=="surface-local.mask-new")
        self.assertEqual(subprocess.run(row["launchers"][0]["argv"],capture_output=True).returncode,0)

    @unittest.skipUnless(os.environ.get("SURFACE_TEST_CORE"),"Set SURFACE_TEST_CORE to the built Linux ELF")
    def test_real_masks(self):
        from PIL import Image
        with tempfile.TemporaryDirectory() as tmp:
            d=Path(tmp); src=d/"原遮罩.png";guard=d/"guard.png";req=d/"request.json"; new=d/"new.png"
            core=os.environ["SURFACE_TEST_CORE"]
            def go(req,dst,sha):
                return cli("surface-local","mask-new","--request",req,"--expected-sha256",sha,"--core",core,"--output",dst)
            for bits in (8,16):
                with self.subTest(bits=bits):
                    n=10 if bits==8 else 10000
                    original=png(5,3,bits,[n]*15);src.write_bytes(original)
                    guard.write_bytes(png(5,3,8,[0]*12+[255,0,0]))
                    body=dict(schema="surface.strokes.v1",op="paint",image="coverage",
                              source=dict(path=str(src),sha256=sha(original)),
                              protect=dict(path=str(guard),sha256=sha(guard.read_bytes())),
                              strokes=[dict(id="A",mode="add",radius=1,amount=n,points=[[0,0],[4,0]])],undo=[])
                    key=dump(req,body); code,r=go(req,new,key);self.assertEqual(code,0,r)
                    rep=r["data"]["report"];self.assertEqual((rep["raised"],rep["violations"],rep["bits"]),(9,0,bits))
                    with Image.open(new) as im:
                        self.assertEqual(list(im.getdata()),[n]*5+[2*n]*5+[2*n,2*n,n,2*n,2*n])
                    self.assertEqual(src.read_bytes(),original)
                    before=new.read_bytes();self.assertNotEqual(go(req,new,key)[0],0);self.assertEqual(new.read_bytes(),before)
                    new.unlink();body["undo"]=["A"];key=dump(req,body)
                    self.assertEqual(go(req,new,key)[0],0);self.assertEqual(new.read_bytes(),original);new.unlink()
                    self.assertNotEqual(go(req,new,"0"*64)[0],0);self.assertFalse(new.exists())
                    src_link=d/"link.png";src_link.symlink_to(src);body["source"]["path"]=str(src_link)
                    self.assertNotEqual(go(req,new,dump(req,body))[0],0);self.assertFalse(new.exists());src_link.unlink()
if __name__=="__main__": unittest.main()
