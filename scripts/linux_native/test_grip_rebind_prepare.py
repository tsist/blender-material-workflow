# SPDX-License-Identifier: GPL-3.0-or-later
"""Real read-only native grip planning and direct use of its new template."""
import argparse,copy,json,subprocess,sys
from pathlib import Path
from test_grip_rebind_core import need,sha,read
from surface_workflow.jobs import encode,digest
HERE=Path(__file__).resolve().parent

def invoke(a):
    out=a.evidence.resolve();out.mkdir(mode=0o700)
    b=a.blender.resolve(strict=True);core=a.core.resolve(strict=True);r=a.rebind.resolve(strict=True)
    orig=a.core_evidence.resolve(strict=True);inp=read(orig/"inputs.json");snap=read(orig/"prior-evidence/donor-snapshot/snapshot.json")
    def retained(p):return orig/"prior-evidence"/Path(p).relative_to(orig)
    d0=inp["donor"];t0=inp["target"]
    donor=retained(d0["path"]);target=retained(t0["source"])
    old={str(donor):d0["sha256"],str(target):t0["sha256"]}
    for p,k in old.items():need(sha(Path(p))==k,"Changed original")
    d={k:d0[k] for k in ("sha256","object","slot")};d["path"]=str(donor)
    t={k:t0[k] for k in ("sha256","object","slot","grip")};t["source"]=str(target)
    q=dict(schema="surface.grip-local-prepare.v1",donor=d,target=t,chart=inp["chart"],
        chart_sha256=digest(inp["chart"]),material_name="Read-only planned grip")
    args=[]
    for k,p in (("blender",b),("core",core),("rebind",r)):args+=["--"+k,str(p),"--"+k+"-sha256",sha(p)]
    def prepare(tag,x,ok=True,target_path=None):
        req=out/(tag+".json");req.write_bytes(encode(x));dest=target_path or out/(tag+"-ready.json")
        argv=[str(HERE.parents[1]/"blenderctl"),"surface-local","grip-rebind-prepare","--request",str(req),
            "--expected-sha256",sha(req),"--output",str(dest),*args]
        p=subprocess.run(argv,capture_output=True,text=True,timeout=240)
        (out/(tag+".log")).write_text(p.stdout+"\n"+p.stderr)
        need((p.returncode==0)==ok,tag+" failed: "+(p.stdout+p.stderr)[-4000:])
        row=json.loads(p.stdout);need(row["ok"]==ok and row["command"]=="surface-local.grip-rebind-prepare","Wrong prepare envelope")
        if not ok:
            if target_path is None:need(not dest.exists(),"Invalid preparation published an output")
            return row["error"]["message"]
        proof=row["data"];need(proof["expected_sha256"]==sha(dest),"Wrong published new request")
        need(not list(out.glob(".grip-prepare-*")),"Preparation left private scratch folders")
        return proof,dest
    # Actual invalid correspondence, actual source digest and registered grip
    # identity each must refuse and never create a candidate request.
    incomplete=copy.deepcopy(q);incomplete["chart"]["pairs"].pop();incomplete["chart_sha256"]=digest(incomplete["chart"])
    need("incomplete correspondence" in prepare("bad-correspondence",incomplete,False),"Wrong chart rejection")
    bad=copy.deepcopy(q);bad["target"]["sha256"]="0"*64
    need("Original project digest mismatch" in prepare("bad-source",bad,False),"Wrong source rejection")
    uv=copy.deepcopy(q);uv["target"]["grip"]["uv"]="GuideUV"
    need("unregistered target contract" in prepare("wrong-registered-uv",uv,False),"Wrong UV rejection")
    p,dest=prepare("real-prepare",q);ready=read(dest)
    need(ready==p["request"] and ready["chart"]==q["chart"] and ready["donor"]["expected_record"]==snap["author"]["family"]["record_sha256"]
         and ready["target"]["geometry"]==t0["geometry"] and ready["target"]["fields"]==t0["fields"],
         "Actual prepared template was not derived from real pinned native identities")
    proof=p["native_preflight"];need(proof["read_only"] and proof["verified_native_chart"] and proof["parents"]==12 and proof["children"]==36
       and proof["events"]==3 and p["no_blender_output"] and p["source_unchanged"] and p["accepted"] is False,
       "Read-only native preparation failed")
    before=sha(dest);need("Output already exists" in prepare("already-exists",q,False,dest) and sha(dest)==before,
        "Existing new request overwritten")
    need(not list(out.rglob("*.blend")),"Preparation emitted a Blender output")
    # The generated request is used as-is in the real Linux new-job host, not
    # reconstructed from a fixture's hidden desired digests.
    job=out/"actual-new-job";pnew=subprocess.run([str(HERE.parents[1]/"blenderctl"),"surface-local","grip-rebind-new","--request",str(dest),"--expected-sha256",sha(dest),"--job",str(job),*args],
        capture_output=True,text=True,timeout=360)
    (out/"actual-new.log").write_text(pnew.stdout+"\n"+pnew.stderr)
    need(pnew.returncode==0,"Actual new from prepared template failed: "+(pnew.stdout+pnew.stderr)[-4000:])
    created=json.loads(pnew.stdout);need(created["ok"] and created["command"]=="surface-local.grip-rebind-new","Wrong public new result")
    result=created["data"];final=read(job/"independent/verified.json")
    need(result["stage"]=="cold" and result["accepted"] is False and final["independent_reopen"]
        and all(proof["maps"][k]==v["raw_sha256"] for k,v in final["seven"].items()),
        "Actual new candidate did not match read-only native plan")
    for p,k in old.items():need(sha(Path(p))==k,"Original changed")
    summary=dict(schema="surface.grip-local-prepare.qualification.v1",read_only_native_preflight=True,
        originals_unchanged=True,actual_request_sha256=sha(dest),candidate_sha256=result["candidate_sha256"],
        actual_native_cold_candidate=True,parents=proof["parents"],children=proof["children"],events=proof["events"],
        all_seven_same_as_real_preflight=True,invalid_chart_source_uv_and_output_refused=True,accepted=False)
    (out/"prepare-report.json").write_bytes(encode(summary));print("REAL_GRIP_PREPARE",json.dumps(summary),flush=True)
if __name__=="__main__":
    p=argparse.ArgumentParser()
    for k in ("blender","core","rebind","core-evidence","evidence"):p.add_argument("--"+k,type=Path,required=True)
    invoke(p.parse_args())
