# SPDX-License-Identifier: GPL-3.0-or-later
"""Actual public catalog material application to a known multi-object scene."""
import argparse,hashlib,json,os,shutil,subprocess,sys,zipfile
from pathlib import Path
from mesh_pair_bake_new import pair_resources
from catalog_apply_new import SCHEMA

HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[1]
def need(ok,msg):
    if not ok:raise RuntimeError(msg)
def sha(p):
    with p.open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()
def load(p):return json.loads(p.read_bytes())
def write(p,v):p.write_text(json.dumps(v),encoding="utf8")

def test(a):
    out=a.evidence;out.mkdir(mode=0o700)
    fixture=out/"fixture";fixture.mkdir(mode=0o700)
    binary=a.blender.resolve(strict=True)
    def run(label,cmd,ok=True):
        p=subprocess.run([str(v) for v in cmd],cwd=ROOT,capture_output=True,text=True,timeout=400)
        (out/(label+".log")).write_text(p.stdout+"\n"+p.stderr)
        need((p.returncode==0)==ok,label+" wrong status: "+(p.stdout+p.stderr)[-2200:])
        return p
    def blender(label,action,folder):
        pair_resources(out,512)
        return run(label,[binary,"-b","-t","1","--factory-startup","--offline-mode","--disable-autoexec",
            "--python-exit-code","3","--python",HERE/"catalog_project_fixture.py","--",action,folder])
    blender("create-existing-project","create",fixture)
    grid=out/"grid.json";grid_zip=out/"generated-pbr.zip"
    write(grid,dict(schema="surface.periodic-grid.v1",name="Public project coating",size_mm=[100,100],
        heights_um=[[0,900,0,-900],[300,1200,300,-600],[0,900,0,-900],[-300,600,-300,-1200]],
        resolution=64,samples=16,base_color_linear=[.41,.22,.08],metallic=.0,roughness=.48))
    periodic=[ROOT/"blenderctl","surface-local","periodic-bake-new","--request",grid,"--expected-sha256",sha(grid),
        "--blender",binary,"--output",grid_zip]
    pair_resources(out,512);run("real-periodic-library-source",periodic)
    pack=fixture/"library";pack.mkdir(mode=0o700)
    plain_pack=fixture/"plain-library";plain_pack.mkdir(mode=0o700)
    raw_maps=fixture/"real-pbr-maps";raw_maps.mkdir(mode=0o700)
    with zipfile.ZipFile(grid_zip) as z:
        need(z.testzip() is None,"Generated pack CRC")
        manifest=json.loads(z.read("manifest.json"))
        plain=plain_pack/"material.blend";plain.write_bytes(z.read("material.blend"))
        (raw_maps/"manifest.json").write_bytes(z.read("manifest.json"))
        for key in manifest["recipe"]["maps"]:
            name=key+".png";(raw_maps/name).write_bytes(z.read(name))
    need(sha(plain)==manifest["material_sha256"],"Generated plain material changed")
    recipe=manifest["recipe"];maps={k:v["sha256"] for k,v in recipe["maps"].items()}
    need(all(sha(raw_maps/(k+".png"))==v for k,v in maps.items()),"Original actual baked map mismatch")
    plain_index=plain_pack/"index.json";name=recipe["name"]
    write(plain_index,dict(schema="surface.builtin.v1",items=[dict(id="periodic-fixture",name=name,material=name,
        file="material.blend",category="public-fixture",version="1",sha256=sha(plain))]))
    blender("build-actual-editable-catalog","library",fixture)
    lib=pack/"material.blend";index=pack/"index.json";library_proof=load(fixture/"library-proof.json")
    need(library_proof["library_sha256"]==sha(lib) and library_proof["maps"]==maps and
        library_proof["source_manifest_sha256"]==sha(raw_maps/"manifest.json"),"Editable library provenance mismatch")
    source=fixture/"source.blend"
    original={p:sha(p) for p in [source,fixture/"source-object.blend",fixture/"source-empty.blend",fixture/"unused.blend",
        fixture/"shared.blend",fixture/"timeline.blend",fixture/"loose.blend",fixture/"paint-original.png",lib,index,
        plain,plain_index,*raw_maps.iterdir()]}
    dest=out/"receiver.blend"
    base=dict(schema=SCHEMA,source=str(source),expected_source=sha(source),object="Timber specimen",slot=1,
        expected_material="Original finish",index=str(index),expected_index=sha(index),asset="periodic-fixture",expected_asset=sha(lib))
    request=out/"request.json"
    def apply(label,r,ok,reason=None,destination=None):
        write(request,r);(out/(label+'-request.json')).write_bytes(request.read_bytes());target=destination or dest
        cmd=([sys.executable,"-B",HERE/"catalog_apply_new.py"] if a.direct else
             [ROOT/"blenderctl","surface-local","catalog-apply-new"])
        p=run(label,[*cmd,"--request",request,"--expected-sha256",sha(request),
            "--blender",binary,"--output",target],ok)
        if not ok:
            need(reason in p.stdout+p.stderr,label+" wrong refusal: "+(p.stdout+p.stderr)[-400:])
            return
        item=json.loads(p.stdout);return item if a.direct else item["data"]
    for label,update,reason in [
        ("bad-source-hash",dict(expected_source="0"*64),"Project digest mismatch"),
        ("bad-index-hash",dict(expected_index="0"*64),"digest mismatch"),
        ("bad-asset",dict(expected_asset="0"*64),"Selected catalog"),
        ("bad-object",dict(object="Missing"),"Target object/slot missing"),
        ("bad-slot",dict(slot=8),"Target object/slot missing"),
        ("stale-expected-material",dict(expected_material="Original panel paint"),"Expected material slot changed"),
        ("shared-geometry",dict(source=str(fixture/"shared.blend"),expected_source=sha(fixture/"shared.blend")),"shared, linked"),
        ("unused-slot",dict(source=str(fixture/"unused.blend"),expected_source=sha(fixture/"unused.blend")),"target slot has no assigned faces"),
        ("unpacked-original-image",dict(source=str(fixture/"loose.blend"),expected_source=sha(fixture/"loose.blend")),"Original image must be packed FILE"),
        ("actual-populated-timeline",dict(source=str(fixture/"timeline.blend"),expected_source=sha(fixture/"timeline.blend")),"Unsupported populated sequence timeline"),
        ("plain-asset-no-finish-controls",dict(index=str(plain_index),expected_index=sha(plain_index),
            expected_asset=sha(plain)),"Selected material lacks native Surface finish controls")]:
        apply(label,dict(base,**update),False,reason)
        need(not dest.exists(),"Rejected job made output: "+label)
    proof=apply("apply-real-catalog-to-existing-slot",base,True)
    need(proof["independent_reopen"] and proof["protected_unchanged"] and proof["slot"]==1 and
        proof["object"]=="Timber specimen" and proof["new_material"]["maps"]==maps and not proof["accepted"] and
        proof["candidate_sha256"]==sha(dest),"Actual receiver proof failed")
    variants={}
    for label,original_name,old,link,expected in (
        ("object","source-object.blend","Original finish","OBJECT","expected-object.json"),
        ("empty","source-empty.blend",None,"DATA","expected-empty.json")):
        old_source=fixture/original_name;new=out/("receiver-"+label+".blend")
        r=apply("apply-real-"+label+"-slot",dict(base,source=str(old_source),expected_source=sha(old_source),
            expected_material=old),True,destination=new)
        need(r["independent_reopen"] and r["protected_unchanged"] and r["slot_link"]==link
            and r["old_material"]==old and r["new_material"]["maps"]==maps and sha(new)==r["candidate_sha256"],"Wrong slot variant")
        variants[label]=(new,expected,r)
    first_sha=sha(dest);second=out/"receiver-second-application.blend"
    repeated=apply("apply-to-protected-frame-next",dict(base,source=str(dest),expected_source=first_sha,
         object="Protected frame",slot=0,expected_material="Original finish"),True,destination=second)
    need(repeated["protected_unchanged"] and repeated["source_sha256"]==first_sha and
        repeated["new_material"]["maps"]==maps and repeated["new_material"]["name"]!=proof["new_material"]["name"]
        and repeated["protected_counts"]["materials"]==proof["protected_counts"]["materials"]+1
        and sha(dest)==first_sha,"Second material did not independently preserve previous source")
    keep=sha(dest);apply("refuse-overwrite",base,False,"Destination already exists")
    need(sha(dest)==keep,"Overwrite changed receiver")
    for p,key in original.items():need(sha(p)==key,"Changed source/catalog file: "+p.name)
    # Only public test fixture paths are moved. The CLI has already removed all
    # staging inputs; this further independent process cannot open the real
    # source project, catalog .blend, or the source PNG at their old paths.
    held=out/"independent-source-hold";fixture.rename(held)
    for p,key in original.items():need(not p.exists() and sha(held/p.relative_to(fixture))==key,"Original fixture altered")
    iso=out/"independent";iso.mkdir(mode=0o700);shutil.copyfile(dest,iso/"receiver.blend")
    shutil.copyfile(held/"expected.json",iso/"expected.json");write(iso/"maps.json",maps)
    blender("independent-open-only-new-project","check",iso)
    repeat_iso=out/"independent-repeat";repeat_iso.mkdir(mode=0o700);shutil.copyfile(second,repeat_iso/"receiver.blend")
    shutil.copyfile(held/"expected.json",repeat_iso/"expected.json");write(repeat_iso/"maps.json",maps)
    blender("independent-open-two-distinct-applied-slots","check-repeat",repeat_iso)
    repeat_check=load(repeat_iso/"verified.json")
    need(repeat_check["repeat"]["controls_independent"] and repeat_check["repeat"]["maps_second"]==maps
        and sha(dest)==first_sha,"Independent sequential source failed")
    final=load(iso/"verified.json")
    need(final["independent_geometry_uv_material_scene_exact"] and final["maps"]==maps,"Independent original witness failed")
    alternative={}
    for label,(new,expected,r) in variants.items():
        iso=out/("independent-"+label);iso.mkdir(mode=0o700);shutil.copyfile(new,iso/"receiver.blend")
        shutil.copyfile(held/expected,iso/"expected.json");write(iso/"maps.json",maps)
        blender("independent-open-"+label+"-slot","check",iso)
        additional=load(iso/"verified.json")
        need(additional["independent_geometry_uv_material_scene_exact"] and additional["maps"]==maps,
             "Alternative slot independent witness failed")
        alternative[label]=dict(actual=r,independent=additional)
    write(out/"report.json",dict(actual=proof,nonauthor_inputs=final,additional=alternative,sequential_application=dict(actual=repeated,independent=repeat_check),source_unchanged=True,negative_tests=12))
    print("REAL_CATALOG_PROJECT",json.dumps(dict(actual=proof,independent=final,additional=alternative,sequential_application=dict(actual=repeated,independent=repeat_check))),flush=True)

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--blender",type=Path,required=True)
    p.add_argument("--evidence",type=Path,required=True);p.add_argument("--direct",action="store_true");test(p.parse_args())
