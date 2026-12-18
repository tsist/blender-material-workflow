"""Render a plugin-edited recipient after the original append source was moved."""
from pathlib import Path
import argparse
import json
import sys

sys.path.insert(0,str(Path(__file__).resolve().parent))
from isolated import check_host, discover, launch, new_root, sha, write_json
from verify import inspect_case, open_local, render_pass, require


def render_edited(task, out, src):
    import bpy
    open_local(bpy,src)
    host=check_host(bpy)
    author,stack=inspect_case(bpy)
    weak=set()
    for block in bpy.data.user_map():
        require(not block.library, "linked resource")
        ref=block.library_weak_reference
        if ref:
            weak.add(Path(bpy.path.abspath(ref.filepath)).resolve())
    paths=set(Path(p).resolve() for p in bpy.utils.blend_paths(absolute=True,packed=False))
    require(weak and not any(p.exists() for p in weak) and not paths-weak,"source still connected or unknown")
    report=render_pass(bpy,out,task,stack)
    write_json(out/(task+".json"),dict(host=host,author=author,source_sha256=sha(src),
                                       unavailable_origins=list(map(str,weak)),render=report))


def check_samples(report):
    strength=report["author"]["strength"]
    rows=[]
    for s in report["render"]["samples"]:
        x,y=[int(64*v) for v in s["target_uv"]]
        exposure=(1 if x<7 else 128/255 if x<10 else 0) if y>14 else 0
        coverage=0 if x<21 else 128/255 if x<43 else 1
        weight=coverage*strength
        base=((160+y//2)*(1-exposure)+(62+y//3)*exposure)/255
        rough=base*(1-weight)+25/255*weight
        errors=[abs(a-b) for a,b in zip(s["linear_rgb"],[rough,weight,.375],strict=True)]
        require(max(errors)<0.002, f"unexpected channel result: {s}, {errors}")
        rows.append(dict(region=s["region"],expected=[rough,weight,.375],errors=errors))
    require(len(rows)==6,"incomplete channel evidence")
    return rows


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--receipt",required=True,type=Path)
    parser.add_argument("--out",required=True,type=Path)
    opt=parser.parse_args()
    receipt=json.loads(opt.receipt.read_bytes())["data"]["receipt"]
    src=Path(receipt["candidate"])
    out=new_root(opt.out)
    blender=discover()
    for task in ("cycles","eevee","channels"):
        require(sha(src)==receipt["candidate_sha256"],"wrong receipt")
        launch(blender,out,__file__,task,src)
        result=json.loads((out/(task+".json")).read_bytes())
        require(result["author"]["strength"]==receipt["report"]["strength"],"different native value")
        require(sha(src)==receipt["candidate_sha256"],"input changed")
    write_json(out/"samples.json",check_samples(result))
    print(out/"samples.json")


if __name__=="__main__":
    if "bpy" in sys.modules and "--" in sys.argv:
        task,folder,source=sys.argv[sys.argv.index("--")+1:]
        render_edited(task,Path(folder),Path(source))
    else:
        main()
