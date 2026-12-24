# SPDX-License-Identifier: GPL-3.0-or-later
"""One representative new 4096 projection of the same verified two-island geometry.

The independent analysis uses a separately measured 512 flat atlas as its
negative control, rather than running a second heavy 4K negative case.
"""
import argparse,hashlib,json,shutil,subprocess,sys,zipfile
from pathlib import Path
from mesh_pair_input import parse
from mesh_pair_uv_islands import SCHEMA,island_layout,verify_coverage_png,certify
from test_mesh_pair_islands import low_fixture
from test_mesh_pair import mesh

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
N=4096
PAD=64

def need(ok,what):
    if not ok:raise RuntimeError(what)
def digest(path):
    with path.open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()

def command(req,dest,b):
    return [str(ROOT/"blenderctl"),"surface-local","mesh-pair-bake-new",
            "--request",str(req),"--expected-sha256",digest(req),"--blender",str(b),"--output",str(dest)]

def run(b,e):
    e.mkdir(mode=0o700,parents=False,exist_ok=False)
    fixture=e/"public-fixture";fixture.mkdir(mode=0o700)
    low=fixture/"source-low.obj"; high=fixture/"source-relief-high.obj"
    low.write_bytes(low_fixture());high.write_bytes(mesh(False))
    low.chmod(0o400);high.chmod(0o400)
    proof=island_layout(*parse(low.read_bytes(),True,rect_islands=True),N,PAD)
    need([c["rect_px"] for c in proof["charts"]]==[[256,256,1792,3840],[2304,256,3840,3840]]
         and proof["expected_hit"]==11010048 and proof["unused"]==5767168 and len(proof["seam_edges"])==8,
         "Wrong source atlas")
    original={k:dict(path=str(p),sha256=digest(p)) for k,p in (("low",low),("high",high))}
    request=dict(schema=SCHEMA,uv_padding_px=PAD,**original,resolution=N,samples=48,
                 cage_m=.014,ray_distance_m=.035,shading="smooth")
    req=fixture/"relief.json";req.write_text(json.dumps(request),encoding="utf8");req.chmod(0o400)
    dest=e/"relief.zip";args=command(req,dest,b)
    actual=subprocess.run(args,cwd=ROOT,capture_output=True,text=True,timeout=2200)
    (e/"actual-cli.log").write_text(actual.stdout+"\n"+actual.stderr,encoding="utf8")
    need(actual.returncode==0,"Actual 4K two-island projection failed: "+(actual.stdout+actual.stderr)[-3500:])
    record=json.loads(actual.stdout)["data"]
    need(record["sha256"]==digest(dest) and record["source_request_sha256"]==digest(req) and
         not record["accepted"],"Wrong actual output archive")
    resources=record["worker_resources"]
    for stage in ("bake","reopen"):
        mem=resources[stage]["available_memory_bytes"]; disk=resources[stage]["free_storage_bytes"]
        need(mem>=5*(1<<30) and disk>=5*(1<<30),"4K worker resource protection was not respected")
    received=e/"relief";received.mkdir(mode=0o700)
    names={"normal.png","ao.png","coverage.png","native-coverage.png","native-footprint.png","request.json","bake.json","low.blend","reopen.json","uv-layout.json"}
    with zipfile.ZipFile(dest) as z:
        need(set(z.namelist())==names and len(z.namelist())==len(names) and z.testzip() is None,
             "Wrong archive structure or CRC")
        for name in names:
            with z.open(name) as src,(received/name).open("xb") as out:shutil.copyfileobj(src,out,1<<20)
    rec=json.loads((received/"bake.json").read_bytes());expected=json.loads((received/"uv-layout.json").read_bytes())
    need(expected==proof and rec["uv_layout"]==proof and rec["resolution"]==N and
         rec["coverage"]==dict(hit=11010048,total=11010048,image_total=N*N,unused=5767168,unexpected=0),
         "Wrong actual 4K atlas coverage or layout")
    real=certify(received/"native-coverage.png",received/"native-footprint.png",proof,existing=received/"coverage.png")
    need(real==rec["rasterization"] and verify_coverage_png(received/"coverage.png",proof)==11010048,
         "Independent native/calibrated/certified 4K coverage mismatch")
    for k in ("normal.png","ao.png","coverage.png","native-coverage.png","native-footprint.png"):
        need(digest(received/k)==rec["maps"][k],"Wrong actual projected map bytes")
    need(digest(received/"low.blend")==rec["source_candidate_sha256"] and
         json.loads((received/"reopen.json").read_bytes())["uv_seams"]==proof["seam_edges"],"Changed receiver or seam")
    keep=digest(dest);previous=subprocess.run(args,cwd=ROOT,capture_output=True,text=True,timeout=30)
    need(previous.returncode!=0 and digest(dest)==keep,"Overwrite protection failed")
    for tag,row in original.items():
        p=Path(row["path"]);need(digest(p)==row["sha256"] and p.stat().st_mode&0o777==0o400,"Changed public source "+tag)
    print("REAL_4K_ATLAS",json.dumps(dict(expected=proof,coverage=rec["coverage"],native_calibration=real,resources=resources,
                                  published_sha256=keep)),flush=True)

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--blender",type=Path,required=True);p.add_argument("--evidence",type=Path,required=True)
    args=p.parse_args();run(args.blender,args.evidence)
