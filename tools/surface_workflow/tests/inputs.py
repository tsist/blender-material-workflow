"""Exercise the real native binary, not a mock. Writes only to a fresh test directory."""
import argparse
from copy import deepcopy
from pathlib import Path
import shutil
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from surface_workflow.api import prepare
from surface_workflow.jobs import Runtime, Failure, read, write, sha


def run(src, out):
    out.mkdir(parents=True)
    rt = Runtime("",out,60)
    spec = read(src/"intake.json")
    source = src/"fixture.blend"
    request = dict(schema="surface.request.v1", branch="check", generation=0,
                   source=str(source), expected_sha256=sha(source), object="Case_A", slot=0,
                   expected_material=None, edit=dict(op="build", strength=0, name="Fixture"))
    shutil.copytree(src/"A", out/"A")
    errors = {}

    def reject(name, fn):
        try:
            fn()
        except Failure as exc:
            assert exc.code in {"INVALID_REQUEST","VALIDATION_FAILED"}
            errors[name] = str(exc)
        else:
            raise AssertionError(name)

    def check(name, data):
        path = out/(name+".json")
        write(path,data)
        return prepare(rt,dict(request,edit=dict(request["edit"], intake=str(path))))

    positive=check("valid",spec)
    decoded=rt.native("freeze",binding=positive["binding"])
    assert len(decoded)==10 and sum(decoded["gM"]["mask_zero_partial_full"])==64*64
    for key,keys,value in [
        ("normal-sign",("normal","green"),"-Y"),
        ("missing-map",("images",),spec["images"][:-1]),
        ("height-bits",("images",3,"bits"),8),
        ("duplicate",("images",2,"id"),"pC"),
        ("duplicate-channel",("images",1,"routes","G"),"paint.metallic"),
        ("wrong-role",("images",0,"role"),"Non-Color"),
        ("depth-as-height",("unbound",0,"allow_material_height"),True),
        ("tile",("sampling","tile"),1002),
        ("oversize",("sampling","size_px"),[16384,16384]),
        ("path-escape",("images",1,"file"),"../paint-orm.png"),
        ("alias",("images",5,"file"),spec["images"][1]["file"]),
    ]:
        bad=deepcopy(spec)
        node=bad
        for k in keys[:-1]:
            node=node[k]
        node[keys[-1]]=value
        reject(key,lambda:check(key,bad))

    duplicate=out/"duplicate-fields.json"
    duplicate.write_text('{"x":1,"x":2}',encoding="utf-8")
    reject("duplicate-json",lambda:read(duplicate))
    bad=deepcopy(spec)
    bad["sampling"]["size_px"]=[64,128]
    reject("actual-size",lambda:rt.native("freeze",binding=check("size",bad)["binding"]))
    bad=deepcopy(spec)
    bad["images"][0]["file"]="truncated.png"
    broken=out/"A"/"truncated.png"
    broken.write_bytes((out/"A"/spec["images"][0]["file"]).read_bytes()[:50])
    reject("truncated",lambda:rt.native("freeze",binding=check("truncated",bad)["binding"]))
    reject("fake-review",lambda:rt.native("evidence",images=[dict(path=str(broken),sha256=sha(broken))]))
    changed=deepcopy(positive["binding"])
    changed["paths"]["gM"]=changed["paths"]["chip"]
    reject("changed-after-binding",lambda:rt.native("freeze",binding=changed))
    patch=dict(op="patch_mask",points=[dict(x=1,y=2,value=.5)]*2)
    reject("repeated-point",lambda:prepare(rt,dict(request,expected_material="M",edit=patch)))
    assert not (out/"surface").exists()
    write(out/"passed.json",dict(rejected=errors,positive_images=len(decoded)))
    print(errors)


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--fixture",type=Path,required=True)
    parser.add_argument("--out",type=Path,required=True)
    p=parser.parse_args()
    run(p.fixture.resolve(),p.out.resolve())
