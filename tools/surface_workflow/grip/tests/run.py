"""End-to-end independent development test. Uses stdlib, Windows and factory Blender only."""
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys
from time import perf_counter

from isolated import AUDIT, EXE, HERE, ROOT, dump, host, load, sha

CORE="domain contact guard allowed coverage inner baseline add erase weight".split()
DETAIL="hit seam_zone concavity ao_valid ao self_occlusion neighbour_occlusion seam source propagation drain flow_x flow_y flow_z bare lift rust".split()
ALL=CORE+DETAIL


def compare(a,b,keys):
    assert all(a["maps"][k]["raw_sha256"]==b["maps"][k]["raw_sha256"] for k in keys),keys


def main(folder):
    out=(AUDIT/folder).resolve()
    assert out.parent==AUDIT and not out.exists()
    out.mkdir()
    host(out,"fixtures")
    original={p.name:sha(p) for p in out.iterdir() if p.is_file()}
    preset=HERE.parent/"native"/"grip.json"
    assert sha(preset)==sha(ROOT/"work/blender-material-workflow-rd/design/examples/grip.json")
    original_preset=sha(preset)
    results={}
    def request(source):
        return load(out/(source+".input.json"))
    def run(case,q,keys=ALL,state="ready",error=None):
        folder=out/case
        folder.mkdir()
        q=deepcopy(q)
        if "exports" not in q:
            q["exports"]={k:str(folder/(k+".png")) for k in keys}
        dump(folder/"request.json",q)
        start=perf_counter()
        task=subprocess.run([EXE],input=json.dumps(q,allow_nan=False).encode(),capture_output=True,
                            timeout=240,cwd=folder)
        reply=json.loads(task.stdout)
        elapsed=perf_counter()-start
        dump(folder/"reply.json",reply)
        print(case,round(elapsed,3),reply.get("error") or reply["data"]["state"],flush=True)
        if error:
            assert task.returncode==1 and not reply["ok"] and error in reply["error"],reply
            assert not list(folder.glob("*.png"))
            results[case]={"rejected":reply["error"],"seconds":elapsed}
            return
        assert reply["ok"] and task.returncode==0,reply
        data=reply["data"]
        assert data["state"]==state and data["can_run"]==(state=="ready"),data.get("issues")
        if state=="blocked":
            assert data["writes"]==0 and not list(folder.glob("*.png"))
        else:
            assert not data["geometry"]["protected_violations"]
            assert data["preset"]==load(preset)
            assert data["writes"]==len(keys)
            for k in keys:
                assert sha(folder/(k+".png"))==data["maps"][k]["sha256"]
        results[case]={"state":state,"seconds":elapsed,"issues":data["issues"],
                       "writes":data["writes"],"pending":data.get("pending",[])}
        return data
    def probe(report,name,key,code="B1"):
        xy=load(out/(code+".labels.json"))["points"][name]
        return next(row["values"][key] for row in report["probes"] if row["xy"]==xy)
    def compact(q):
        q=deepcopy(q)
        for k in ("primary","secondary","effects"):
            q.pop(k,None)
        return q
    def geo(q):
        q=deepcopy(q)
        q.pop("primary")
        del q["effects"]["projection"]
        return q
    def dry(q):
        q=geo(q)
        q.pop("secondary")
        del q["effects"]["seam"]
        return q
    def ablate(q,*keys):
        q=deepcopy(q)
        for k in keys:
            del q["fields"][k],q["bindings"][k]
        return q
    a=run("alpha",request("A"))
    missing=run("missingBoth",request("missing"),state="blocked")
    assert [(v["at"],v["reason"]) for v in missing["issues"]]==[("contact","INPUT_MISSING"),("guard","ANCHOR_MISSING")]
    base=request("B0")
    b=run("before",base)
    naked=run("unpainted",ablate(base,"add","erase"))
    assert naked["local"]["strokes"]=={} and naked["maps"]["add"]["nonzero"]==0
    assert b["preset_sha256"]==a["preset_sha256"] and b["local"]["instance"]!=a["local"]["instance"]
    assert b["maps"]["add"]["raw_sha256"]!=a["maps"]["add"]["raw_sha256"]
    assert b["geometry"]["hidden_stroke_texels"]>0
    for key,val in dict(zero=0,half=.5,full=1,guard=0,added=1,erased=0,back=0,outside=0).items():
        assert abs(probe(b,key,"weight")-val)<1e-8
    for code,report in [("A",a),("B0",b)]:
        labels=load(out/(code+".labels.json"))
        z=(((labels["points"]["edge"][1]+.5)/512-.025)/.225-.1)*labels["band"]
        assert abs(probe(report,"edge","inner")-z/3)<.00005
    for k,s in [("zero",0),("half",.5),("hard",1),("disabled",1)]:
        q=compact(base)
        q["parameters"]={"strength":s,"enabled":k!="disabled","falloff":0 if k=="hard" else 3}
        r=run(k,q,CORE)
        compare(b,r,["add","erase","guard"])
        if k in ("zero","disabled"):
            assert r["maps"]["weight"]["nonzero"]==0
        elif k=="half":
            assert abs(probe(r,"half","weight")-.25)<1e-8 and abs(probe(r,"full","weight")-.5)<1e-8
        else:
            assert probe(r,"edge","inner")==1
    ne=run("noErase",ablate(compact(base),"erase"),CORE)
    assert probe(ne,"erased","weight")>.99
    na=run("noAdd",ablate(compact(base),"add"),CORE)
    assert probe(na,"added","weight")==0
    for k in ("noRust","off","gray","noBare","noLift","dry"):
        q=dry(base)
        switches=q["effects"]["chip"]
        if k in ("noRust","off"): switches.update(rust=False)
        if k in ("noBare","off"): switches.update(bare=False)
        if k in ("noLift","off"): switches.update(lift=False)
        if k=="off": q["parameters"]={"enabled":False}
        if k in ("gray","dry"):
            field=q["fields"]["exposure" if k=="gray" else "wet"]
            field["values"]=[[.5 if k=="gray" else 0]*3 for _ in field["values"]]
        data=run(k,q,CORE+["bare","lift","rust"])
        for key in ("bare","lift","rust"):
            if not switches[key] or (k=="gray" and key=="lift") or (k=="dry" and key=="rust"):
                assert data["maps"][key]["nonzero"]==0
            elif k!="gray":
                compare(b,data,[key])
        if k!="off": compare(b,data,["weight"])
    q=compact(base)
    q["mode"]="linked"
    r=run("linked",q,CORE)
    assert r["mode"]=="linked"
    compare(b,r,CORE)
    q=ablate(compact(base),"coverage")
    q["coverage_png"]={"path":str(out/"before/coverage.png"),"sha256":sha(out/"before/coverage.png")}
    t=run("r8",q,CORE)
    compare(b,t,["coverage"])
    q["coverage_png"]["sha256"]="0"*64
    run("wrongHash",q,error="changed")

    # Old, unknown and explicitly reviewed new local raster pairs.
    q=request("B1")
    clean=run("clean",q)
    q["prior"]=b["local"]
    unknown=run("unmatched",q,state="blocked")
    assert unknown["pending"]==["add","erase"] and unknown["retain"]==b["local"]
    assert clean["local"]["mapping"]!=b["local"]["mapping"]
    pairs={k:[rec["local"]["strokes"][k]["raw_sha256"] for rec in (b,clean)] for k in ("add","erase")}
    q["rebind"]={"from":b["local"]["mapping"],"to":clean["local"]["mapping"],"checked":pairs}
    bad=deepcopy(q)
    del bad["rebind"]["checked"]["add"]
    assert run("oneUnknown",bad,state="blocked")["pending"]==["add"]
    after=run("after",q)
    compare(after,clean,ALL)
    assert probe(b,"old_groove","seam")>0 and probe(after,"old_groove","seam")==0
    assert probe(after,"new_groove","seam")>0 and probe(b,"new_groove","seam")==0
    assert probe(after,"flat","seam")==0
    assert probe(after,"lip","drain")>probe(after,"down","drain")>0
    for k in ("reverse","after","barrier","turned"):
        assert probe(after,k,"drain")==0
    away=run("moved",request("away"))
    compare(after,away,CORE+["hit","self_occlusion","drain","source","concavity"])
    assert probe(after,"groove","seam")>probe(away,"groove","seam")
    assert away["maps"]["neighbour_occlusion"]["nonzero"]==0
    turned=run("rotated",request("turned"))
    assert probe(turned,"down","drain")==0 and probe(turned,"turned","drain")>0
    stretch=run("scaled",request("stretch"))
    assert abs(probe(stretch,"edge","inner")/probe(after,"edge","inner")-1.5)<.00005
    flip=run("flipV",request("flip"))
    for p in after["probes"]:
        x,y=p["xy"]
        moved=next(v for v in flip["probes"] if v["xy"]==[x,511-y])
        for field in ("weight","drain","seam"):
            assert abs(p["values"][field]-moved["values"][field])<.0001
    no_source=ablate(request("B1"),"source")
    assert run("noSource",no_source,state="blocked")["issues"][0]["at"]=="source"
    clamp=compact(base)
    clamp["fields"]["coverage"]["values"]=[[0]*3 for _ in clamp["geometry"]["triangles"]]
    blank=run("noCoverage",clamp,CORE)
    assert blank["maps"]["baseline"]["nonzero"]==0 and probe(blank,"added","weight")==1
    q=geo(request("B1"))
    q["effects"]["seam"].pop("ao")
    noa=run("missingAO",q,state="blocked")
    assert noa["issues"]==[{"at":"seam.v1.ao","reason":"INPUT_MISSING"}] and "seam" not in noa["maps"]
    compare(noa,after,["drain"])
    q=request("miss")
    q["probes"]=[[x,y] for y in range(8,512,16) for x in range(8,512,16)]
    miss=run("missed",q,state="blocked")
    assert miss["geometry"]["primary_misses"]>0
    for k in ("gravity","amount","peak","threshold","jitter","side","noGuard","flat","disconnected"):
        q=dry(request("B1"))
        d=q["effects"]["drain"]
        if k=="gravity": q["gravity_world"]=[0,0,1]
        elif k=="flat": q["gravity_world"]=[0,-1,0]
        elif k=="side":
            for val,tr in zip(q["fields"]["source"]["values"],q["geometry"]["triangles"]):
                u,v=[sum(c[j] for c in tr["uv"])/3 for j in (0,1)]
                val[:]=[int(.445<u<.555 and .849<v<.873)]*3
        elif k=="noGuard":
            for val in q["fields"]["guard"]["values"]: val[:]=[0]*3
        elif k=="disconnected":
            # Duplicate vertices of the downstream strip, conserving world coordinates and UV.
            vs=q["geometry"]["vertices"]
            split={}
            for tr in q["geometry"]["triangles"]:
                if max(uv[1] for uv in tr["uv"])<.755:
                    for j,v in enumerate(tr["v"]):
                        if v not in split:
                            split[v]=len(vs)
                            vs.append(vs[v])
                        tr["v"][j]=split[v]
        else: d[k]=dict(amount=.45,peak=.4,threshold=.72,jitter=.18)[k]
        r=run(k,q,CORE+["drain","source","propagation"])
        if k=="noGuard":
            assert probe(r,"after","drain")>0 and probe(r,"guard","weight")>.99
        if k in ("flat","disconnected","side","gravity"): assert probe(r,"down","drain")==0
        if k=="gravity": assert probe(r,"reverse","drain")>0
        assert r["maps"]["drain"]["raw_sha256"]!=after["maps"]["drain"]["raw_sha256"]
    # A very short radius yields an unoccluded white probe within the valid groove domain.
    q=geo(request("B1"))
    q["effects"]["seam"]["ao"]["radius_mm"]=.2
    white=run("white",q,["ao","ao_valid","seam"])
    assert probe(white,"groove","ao")==1 and probe(white,"groove","ao_valid")==1
    q=geo(request("B1"))
    q["effects"]["seam"]["ao"]["neighbours"]=["Reference"]
    run("wrongGroup",q,error="wrong AO")
    q=request("B1")
    q["effects"]["projection"]["object"]="Shield"
    run("wrongPrimary",q,error="wrong or missing primary")
    for k,err in [("duplicate","duplicate"),("later","upstream"),("cross","upstream"),("cycle","cyclic"),
                  ("overlap","overlap"),("outside","outside"),("negative","strength"),("fractional","binary"),
                  ("wrongOwner","wrong prior")]:
        q=compact(base)
        anchor=q["anchors"][0]
        if k=="duplicate": q["anchors"].append(anchor)
        elif k=="later": anchor["order"]=1
        elif k=="cross": anchor["object"]="Case_A"
        elif k=="cycle":
            anchor["depends_on"]=["next"]
            q["anchors"].append(dict(anchor,id="next",order=-2,depends_on=[anchor["id"]]))
        elif k=="overlap": q["geometry"]["triangles"][2]["uv"]=q["geometry"]["triangles"][0]["uv"]
        elif k=="outside": q["geometry"]["triangles"][0]["uv"][0][0]=1.2
        elif k=="negative": q["parameters"]={"strength":-.1}
        elif k=="fractional": q["fields"]["guard"]["values"][0]=[.5]*3
        elif k=="wrongOwner": q["prior"]=a["local"]
        run(k,q,error=err)
    q=compact(base)
    q["anchors"][0]["id"]="different.id"
    assert run("newId",q,state="blocked")["issues"][0]["at"]=="guard"
    q=compact(base)
    q["exports"]={"add":str(out/"preflight-leak.png"),"weight":str(out/"before/weight.png")}
    run("collision",q,error="existing export")
    assert not (out/"preflight-leak.png").exists()
    q=deepcopy(base)
    q["mode"]="independent"
    explicit=run("independent",q,[])
    assert explicit["intent_sha256"]==b["intent_sha256"]
    for key in ALL:
        assert sha(out/"before"/(key+".png"))==b["maps"][key]["sha256"]
    for code,source,old in [("againB","B0",b),("againA","A",a)]:
        replay=run(code,request(source),[])
        assert replay["intent_sha256"]==old["intent_sha256"] and replay["local"]==old["local"]
        compare(replay,old,ALL)
    q=request("B1")
    q["size"]=[2048,2048]
    q["probes"]=[[x*4+2,y*4+2] for x,y in q["probes"]]
    large=run("large",q)
    assert large["geometry"]["primary_misses"]==0
    assert sha(preset)==original_preset and all(sha(out/k)==v for k,v in original.items())
    dump(out/"matrix.json",results)
    dump(out/"sources.json",dict(inputs=original,preset=original_preset,executable=sha(EXE)))
    finish(out)


def finish(out):
    host(out,"decode")
    host(out,"author")
    host(out,"append")
    # Retire only our disposable test-only carrier, within this new audit run.
    source=(out/"append-source.blend").resolve(strict=True)
    archived=(out/"offline.blend").resolve()
    assert source.parent==archived.parent==out and out.parent==AUDIT and not archived.exists()
    source.rename(archived)
    host(out,"cold")
    host(out,"sample")
    src=load(out/"sources.json")
    assert all(sha(out/name)==v for name,v in src["inputs"].items())
    assert sha(HERE.parent/"native"/"grip.json")==src["preset"]
    subprocess.run(["pwsh","-NoProfile","-File",str(HERE/"boards.ps1"),str(out)],check=True)
    dump(out/"passed.json",dict(cases=len(load(out/"matrix.json")),isolated_processes=[
        load(out/(task+".process.json")) for task in ("fixtures","decode","author","append","cold","sample")],
        sources_unchanged=True,sample=load(out/"sample.json"),receipt=sha(out/"received.blend")))


if __name__=="__main__":
    if not __debug__: raise RuntimeError("Tests require assertions")
    main(sys.argv[1])
