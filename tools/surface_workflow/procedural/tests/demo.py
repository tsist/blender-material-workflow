"""Replay example and regressions. Usage: python -B demo.py BLENDER NEW_ABSOLUTE_FOLDER"""
from pathlib import Path
import json
import struct
import subprocess
import sys
import zlib

TESTS = Path(__file__).resolve().parent
sys.path.insert(0,str(TESTS.parents[2]))
from surface_workflow import procedural
from surface_workflow.jobs import Failure, sha, write
from surface_workflow.transfer.runtime import environment

BLENDER, ROOT = map(Path,sys.argv[1:3])
assert ROOT.is_absolute() and procedural.PACKAGE == TESTS.parent
SCHEMA = "surface.procedural.v1"


def host(script, folder, *args):
    folder.mkdir()
    command = [str(BLENDER),"--background","--factory-startup","--disable-autoexec","--offline-mode",
               "--threads","2","--python-exit-code","1","--python",str(TESTS/script),"--",*map(str,args)]
    with (folder/"host.log").open("xb") as f:
        subprocess.run(command, cwd=folder, env=environment(folder), stdout=f, stderr=subprocess.STDOUT,
                       check=True,timeout=600)


def stripes(path, reverse=False):
    def chunk(tag,payload):
        return struct.pack(">I",len(payload))+tag+payload+struct.pack(">I",zlib.crc32(tag+payload))
    colors = (bytes([240,134,38]),bytes([250,226,153]))
    data = b"".join(b"\0"+b"".join(colors[((x+y//2)//10%2)^reverse] for x in range(128))
                   for y in range(128))
    with path.open("xb") as f:
        f.write(b"\x89PNG\r\n\x1a\n"+chunk(b"IHDR",struct.pack(">IIBBBBB",128,128,8,2,0,0,0))
                +chunk(b"IDAT",zlib.compress(data))+chunk(b"IEND",b""))


def create(b=False):
    def layer(key, **values):
        return dict(id=key,kind="base" if key=="shell" else "over",enabled=True,
                    strength=1 if key!="dust" else .86,
                    inputs=[dict(port=key+"."+ch,channel=ch,
                           source=v if isinstance(v,dict) else dict(kind="constant",value=v))
                           for ch,v in values.items()])
    def noise(lo,hi):
        return dict(kind="noise",field="grain",low=lo,high=hi)
    layers = [layer("shell",base_color=noise([.012,.036,.065],[.095,.32,.31]),
                    roughness=noise(.27,.56),metallic=.36),
              layer("dust",base_color=[.57,.33,.145],roughness=.87,metallic=0)]
    masks = [dict(layer="dust",up=[0,0,1],start=.15,end=.94,field="drift",variation=.72,
                  region="Coatable",guard="Guard",
                  corrections=[dict(id="wipe",anchor="Wipe",amount=-.45),
                               dict(id="touch",anchor="Touch",amount=.85)])]
    fields = [dict(id="grain",period_mm=1.5,seed=701,detail=2,roughness=.52,contrast=3.2),
              dict(id="drift",period_mm=11,seed=761,detail=3,roughness=.67,contrast=3)]
    images, paths = [], {}
    if b:
        paths["mark"] = str(ROOT/"stripes.png")
        images.append(dict(id="mark",role="sRGB",bits=8,size_px=[128,128],sha256=sha(paths["mark"]),
                           uv="UVMap",registration="test",bindings=[dict(port="ink.base_color",component="RGB")]))
        layers.insert(1, layer("ink",base_color=dict(kind="image",image="mark",component="RGB"),roughness=.43))
        masks.insert(0,dict(layer="ink",up=[0,0,1],start=-1,end=-.85,region="Mark",guard="Guard",corrections=[]))
    recipe = dict(schema="surface.procedural.recipe.v1",id="marine",revision=1,
                  uv="UVMap" if b else None,registration="test",images=images,unbound=[],
                  fields=fields,masks=masks,layers=layers)
    return dict(op="create", name="Marine hybrid" if b else "Marine", recipe=recipe, paths=paths)


def ref(stem):
    path = ROOT/(stem+".blend")
    return dict(source=str(path),expected_sha256=sha(path),object="Seal" if stem=="B" else "Coupling",
                slot=0,expected_material=None)


def call(label,p,error=None):
    print(label,flush=True)
    write(ROOT/(label+".request.json"),p)
    try:
        result = procedural.execute(p,blender=BLENDER,jobs_dir=ROOT/"jobs")
    except Failure as exc:
        write(ROOT/(label+".result.json"),dict(ok=False,error=str(exc),code=exc.code))
        if error and error in str(exc):
            return
        raise
    assert error is None, label
    write(ROOT/(label+".result.json"),result)
    return result


def build(label,ref,edit):
    p = dict(schema=SCHEMA,op="plan",**ref,edit=edit)
    plan = call(label+"-plan",p)
    result = call(label,dict(p,op="run",plan_sha256=plan["plan_sha256"]))
    assert result["independent_reopen"] and result["report"]==plan["report"]
    return {k:v for k,v in result["verify_request"].items() if k not in ("op","schema")}


def split_ref(row):
    return {k:v for k,v in row.items() if k!="expected_record"}


def revise(label,row,change):
    return build(label,split_ref(row),dict(op="edit",name=label,expected_record=row["expected_record"],
                                           change=change))


def changed(row,stem):
    file = ROOT/(stem+".blend")
    return dict(row,source=str(file),expected_sha256=sha(file))


def regressions(a,b,patch):
    def reject(label,origin,edit,error):
        call(label,dict(schema=SCHEMA,op="plan",**origin,edit=edit),error)

    reject("missing-uv",ref("A"),create(True),"missing named UV")
    no_unit = create()
    no_unit["recipe"]["fields"][0]["period_mm"] = 0
    reject("zero-period",ref("A"),no_unit,"noise field")
    clash = create()
    clash["recipe"]["masks"][0]["corrections"][0]["anchor"] = "Guard"
    reject("ambiguous-anchor",ref("A"),clash,"correction or anchor")
    reject("shared-mesh",ref("shared"),create(),"shared, linked")
    reject("missing-guard",ref("missing"),create(),"FACE anchor")
    old = create()
    old["recipe"]["schema"] = "surface.layers.v1"
    reject("old-schema",ref("A"),old,"expected procedural")
    hybrid = create(True)
    hybrid["recipe"]["uv"] = None
    reject("null-image",ref("B"),hybrid,"require a named UV")
    hybrid["paths"]["mark"] = str(ROOT/"new.png")
    reject("wrong-png",ref("B"),hybrid,"changed file")
    hybrid["paths"]["mark"] = str(ROOT/"unavailable.png")
    reject("missing-png",ref("B"),hybrid,"missing or indirect")
    reject("wrong-record",split_ref(patch),dict(op="refresh",name="x",expected_record=a["expected_record"]),
           "stale or unknown")
    for mode,error in (("unknown","unknown native"),("broken","unknown native"),
                       ("lost","FACE anchor"),("drift","changed mesh, UV or anchor"),
                       ("shared_mat","private material"),
                       ("shared_group","shared graph"),("posed","refresh required"),
                       ("manual","unadopted")):
        call("reject-"+mode,dict(schema=SCHEMA,op="verify",**changed(patch,mode)),error)
    call("stale-hash",dict(schema=SCHEMA,op="verify",**dict(b,expected_sha256=a["expected_sha256"])),
         "changed file")
    call("stale-plan",dict(schema=SCHEMA,op="run",**ref("A"),edit=create(),plan_sha256="0"*64),
         "plan changed")
    reject("occupied",split_ref(patch),create(),"empty DATA")
    reject("wrong-adoption",split_ref(changed(patch,"manual")),dict(op="adopt",layer="dust",value=.4,
           name="Wrong",expected_record=patch["expected_record"]),"exact observed")


def main():
    ROOT.mkdir()
    host("fixture.py",ROOT/"fixtures",ROOT)
    stripes(ROOT/"stripes.png")
    stripes(ROOT/"new.png",True)
    a = build("pure",ref("A"),create())
    b = build("mixed",ref("B"),create(True))
    mini = create()
    mini["recipe"].update(layers=mini["recipe"]["layers"][:1],masks=[],fields=mini["recipe"]["fields"][:1])
    build("minimal",ref("A"),mini)
    patch = revise("patch",a,dict(op="append",layer="dust",
                   correction=dict(id="repair",anchor="Patch",amount=1)))
    host("stock.py",ROOT/"native",ROOT)
    manual = changed(patch,"manual")
    info = call("read-native",dict(schema=SCHEMA,op="inspect",**split_ref(manual)))
    assert info["report"]["target"]["changes"] == {"dust":0}
    off = build("adopt",split_ref(manual),dict(op="adopt",layer="dust",value=0,
                name="Native zero",expected_record=patch["expected_record"]))
    revised = revise("return",off,dict(op="strength",layer="dust",value=.86))
    moved = build("refresh",split_ref(changed(patch,"posed")),dict(op="refresh",name="Tilted",
                  expected_record=patch["expected_record"]))
    reuse = build("reuse",ref("B"),dict(op="reuse",name="Transferred",donor=patch))
    edit = revise("local",reuse,dict(op="amount",layer="dust",id="repair",value=-.9))
    mixed = revise("image",b,dict(op="replace_image",image="mark",path=str(ROOT/"new.png"),
                   sha256=sha(ROOT/"new.png"),expected_sha256=sha(ROOT/"stripes.png")))
    copied = build("copy",ref("B"),dict(op="reuse",name="Copied seal",donor=mixed,
                   fit=dict(uv="UVMap",agent_confirmed=True,basis="same fixture mesh, same UVMap")))
    revise("seed",b,dict(op="field",field="grain",parameter="seed",value=812))
    # Existing packed bytes, no donor, caller PNG or prior ledger in this request.
    for label,row in (("a",patch),("b",b)):
        import shutil
        copy = ROOT/("detached-"+label+".blend")
        shutil.copyfile(row["source"],copy)
        assert sha(copy)==row["expected_sha256"]
        revise("detached-"+label,dict(row,source=str(copy)),dict(op="strength",layer="dust",value=.25))
    for label,row in (("donor-a",patch),("donor-b",mixed),("copy-b",copied)):
        call(label,dict(schema=SCHEMA,op="verify",**row))
    regressions(a,b,patch)
    print("all author operations passed",flush=True)


if __name__=="__main__":
    main()
