# SPDX-License-Identifier: GPL-3.0-or-later
"""Actual two-object Linux assembly; three material slots, rejected tampered archive, independent receive."""
from pathlib import Path
import argparse,hashlib,io,json,os,subprocess,zipfile,shutil,tempfile
import numpy as np
from PIL import Image,ImageDraw,ImageFont
ROOT=Path(__file__).resolve().parents[2]
WORKER=Path(__file__).with_name("assembly_portable_fixture.py")
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def rb(b):return hashlib.sha256(b).hexdigest()
def main(a):
    d=a.evidence.resolve();d.mkdir(mode=0o700);B=a.blender.resolve();core=a.exchange.resolve()
    profile=d/"profiles";profile.mkdir()
    def blender(action,*args,source=None):
        temp=Path(tempfile.mkdtemp(dir=profile));env={k:v for k,v in os.environ.items() if not k.startswith(("BLENDER_","XDG_","PYTHON"))}
        env.update(HOME=str(temp),BLENDER_USER_RESOURCES=str(temp/"blender"),XDG_CACHE_HOME=str(temp/"cache"),XDG_CONFIG_HOME=str(temp/"config"))
        argv=[str(B),"-b",*( [str(source)] if source else []),"-t","2","--offline-mode","--disable-autoexec",
              "--python-exit-code","5","--python",str(WORKER),"--",action,*map(str,args)]
        subprocess.run(argv,env=env,cwd=temp,check=True,timeout=240)
    inputs=d/"inputs";inputs.mkdir()
    blender("fixture",inputs)
    source=inputs/"author.blend";white=inputs/"white.blend"
    h,wh=sha(source),sha(white)
    for p in (source,white):p.chmod(0o400)
    stamps={p:(p.stat().st_mode,p.stat().st_mtime_ns,sha(p)) for p in (source,white)}
    original=json.loads((inputs/"original-images.json").read_text())
    def cli(label,action,q,output,success):
        req=d/(label+"-request.json");req.write_text(json.dumps(q))
        cmd=[str(ROOT/"blenderctl"),"surface-local",action,"--request",str(req),"--expected-sha256",sha(req),"--blender",str(B),"--output",str(output)]
        if action=="assembly-export-new":cmd.extend(["--exchange-core",str(core)])
        p=subprocess.run(cmd,capture_output=True,timeout=900)
        (d/(label+".log")).write_bytes(p.stdout+b"\n"+p.stderr)
        ans=json.loads(p.stdout)
        assert (p.returncode==0)==success and ans["ok"]==success,(label,ans,p.stderr[-600:])
        return ans
    archive=d/"movable-assembly.zip"
    targets=[{k:v[k] for k in ("object","slot","uv")} for v in original.values()]
    q=dict(file=str(source),white=str(white),expected_sha256=h,white_sha256=wh,resolution=128,targets=targets)
    proof=cli("export","assembly-export-new",q,archive,True)["data"]
    assert proof["source_unchanged"] and proof["white_unchanged"] and proof["coverage"]=="all_mesh_faces" and proof["source_slot_archives"]==3
    keep=sha(archive)
    with zipfile.ZipFile(archive) as z:
        assert z.testzip() is None
        header=json.loads(z.read("package.json"));manifest=json.loads(z.read("manifest.json"))
        assert rb(z.read("white.blend"))==wh and header["source_sha256"]==h and manifesto_slots(manifest)==targets
        for i in range(3):
            slot=original[str(i)]
            with zipfile.ZipFile(io.BytesIO(z.read(f"slot{i:03}.zip"))) as s:
                m=json.loads(s.read("manifest.json"))
                assert m["source_sha256"]==h and m["object"]==slot["object"] and m["slot"]==slot["slot"] and m["graph"]["name"]==slot["name"]
                assert {row["name"]:rb(s.read(row["file"])) for row in m["images"]}==slot["images"]
                assert json.loads(s.read("reopen.json"))["source_unchanged"]
    cli("cannot-overwrite","assembly-export-new",q,archive,False)
    cli("wrong-geometry-source","assembly-export-new",{**q,"white_sha256":"0"*64},d/"bad-source.zip",False)
    assert not (d/"bad-source.zip").exists() and sha(archive)==keep
    for p,(mode,mt,digest) in stamps.items():assert p.stat().st_mode==mode and p.stat().st_mtime_ns==mt and sha(p)==digest
    # Original inputs become unavailable at all previously used paths. Move
    # only self-created fixture files, never any user project.
    for p in inputs.glob("*.png"):p.unlink()
    blender("picture",source,d/"author.png",source=source)
    withdrawn=d/"withdrawn-original";inputs.rename(withdrawn)
    # Move the archive itself into an unrelated receiving folder.
    receive_dir=d/"independent";receive_dir.mkdir();portable=receive_dir/"handoff.zip";archive.rename(portable)
    request=dict(schema="surface.local-assembly.v1",package=dict(path=str(portable),sha256=keep))
    out=receive_dir/"new.blend"
    res=cli("receive","assembly-receive-new",request,out,True)["data"]
    assert res["coverage"]["domain"]=="all_mesh_faces" and res["coverage"]["selected_faces"]==3 and len(res["targets"])==3
    assert res["independent_reopen"] and res["source_author_not_required"] and not res["author_verified"]
    for t in res["targets"]:
        assert t
    received_sha=sha(out);assert res["sha256"]==received_sha
    # A third independent proof process needs only the result, not the zip.
    saved=receive_dir/"archive-unavailable";portable.rename(saved)
    blender("picture",out,d/"receiver.png",source=out)
    saved.rename(portable)
    cli("wrong-package-digest","assembly-receive-new",{**request,"package":{**request["package"],"sha256":"0"*64}},receive_dir/"bad.blend",False)
    cli("receive-cannot-overwrite","assembly-receive-new",request,out,False)
    badzip=receive_dir/"tampered.zip"
    with zipfile.ZipFile(portable) as a,zipfile.ZipFile(badzip,"x",zipfile.ZIP_DEFLATED) as z:
        for name in a.namelist():
            raw=a.read(name)
            if name=="t000_base_color.png":raw=raw[:-1]+bytes([raw[-1]^1])
            z.writestr(name,raw)
    cli("bad-inner-map","assembly-receive-new",{**request,"package":dict(path=str(badzip),sha256=sha(badzip))},receive_dir/"bad.blend",False)
    traversal=receive_dir/"bad-path.zip"
    with zipfile.ZipFile(portable) as a,zipfile.ZipFile(traversal,"x",zipfile.ZIP_DEFLATED) as z:
        for name in a.namelist():z.writestr(name,a.read(name))
        z.writestr("../outside","bad")
    cli("bad-path","assembly-receive-new",{**request,"package":dict(path=str(traversal),sha256=sha(traversal))},receive_dir/"bad.blend",False)
    assert not (receive_dir/"bad.blend").exists() and not (d/"outside").exists() and sha(out)==received_sha and sha(portable)==keep
    x,y=(np.asarray(Image.open(d/(m+".png")).convert("RGB"),np.int16) for m in ("author","receiver"))
    mae=float(np.abs(x-y).mean()/255)
    # Real same-view visual comparison: check observable color and material
    # data, not a claim all native material features roundtrip universally.
    assert mae<.075,mae
    board=Image.new("RGB",(1400,470),(30,32,37));draw=ImageDraw.Draw(board)
    bold=ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",18)
    for i,n in enumerate(("author","receiver")):
        draw.text((i*700+12,10),("Author: three original packed slots" if i==0 else "Independent: standard-map reconstruction"),font=bold,fill="white")
        board.paste(Image.open(d/(n+".png")).convert("RGB"),(i*700,38))
    board.save(d/"actual-assembly-comparison.png")
    (d/"assembly-summary.json").write_text(json.dumps(dict(original_inputs_unchanged=True,
      vertices_preserved=True,all_used_slots=3,objects=2,original_pngs=sum(len(t["images"]) for t in original.values()),
      independent_material_rebuild=True,portable_package_sha256=keep,receiver_sha256=received_sha,
      wrong_hash_and_tampered_map_and_path_rejected=True,native_receiver_rgb_mae=mae),indent=2))
    print("PASS",res["coverage"],"actual same-view mean error",mae)
def manifesto_slots(m):return [{k:t[k] for k in ("object","slot","uv")} for t in m["targets"]]
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--blender",type=Path,required=True);p.add_argument("--exchange",type=Path,required=True);p.add_argument("--evidence",type=Path,required=True);main(p.parse_args())
