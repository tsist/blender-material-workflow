# SPDX-License-Identifier: GPL-3.0-or-later
"""Real host crash, exact immutable prefix, new suffix and Blender packed readback."""
import argparse,hashlib,json,os,signal,subprocess,sys,time
from pathlib import Path
from test_grip_rebind_core import need,sha,read
from surface_workflow.jobs import encode,digest
HERE=Path(__file__).resolve().parent

def invoke(a):
    out=a.evidence.resolve();out.mkdir(mode=0o700)
    b=a.blender.resolve(strict=True);core=a.core.resolve(strict=True);r=a.rebind.resolve(strict=True)
    # Use the preceding qualification's actual independently opened donor/target,
    # and only public original fixture data. No synthetic state/receipt.
    orig=a.core_evidence.resolve(strict=True)
    old=read(orig/"inputs.json")
    snap=read(orig/"prior-evidence/donor-snapshot/snapshot.json")
    def retained(p):return orig/"prior-evidence"/Path(p).relative_to(orig)
    d0=old["donor"];t0=old["target"]
    donor=retained(d0["path"]);target=retained(t0["source"])
    original={str(donor):d0["sha256"],str(target):t0["sha256"]}
    for p,k in original.items():need(sha(Path(p))==k,"Wrong real original fixture")
    donor_row=dict(path=str(donor),sha256=d0["sha256"],object=d0["object"],slot=d0["slot"],
        expected_record=snap["author"]["family"]["record_sha256"])
    target_row=dict(t0,source=str(target))
    request=dict(schema="surface.grip-local-transfer.v1",donor=donor_row,target=target_row,
        chart=old["chart"],chart_sha256=digest(old["chart"]),material_name="Recovered local grip")
    req=out/"request.json";req.write_bytes(encode(request));job=out/"real-job"
    cli=[str(HERE.parents[1]/"blenderctl"),"surface-local"]
    def public(args):
        if args[:len(cli)]!=cli:raise ValueError("Expected real public command")
        action=args[len(cli)]
        if action not in {"new","status","recover"}:raise ValueError("Unexpected local action")
        return cli+["grip-rebind-"+action]+args[len(cli)+1:]
    def begin(j):
        args=cli+["new","--job",str(j),"--request",str(req),"--expected-sha256",sha(req)]
        for k,p in (("blender",b),("core",core),("rebind",r)):
            args+=["--"+k,str(p),"--"+k+"-sha256",sha(p)]
        return args
    def call(tag,args,success=True):
        p=subprocess.run(public(args),capture_output=True,text=True,timeout=420)
        (out/(tag+".log")).write_text(p.stdout+"\n"+p.stderr)
        need((p.returncode==0)==success,tag+" wrong exit "+str(p.returncode)+" "+(p.stdout+p.stderr)[-4000:])
        row=json.loads(p.stdout)
        need(row["ok"]==success and row["command"]=="surface-local.grip-rebind-"+args[len(cli)],"Wrong public CLI envelope")
        return row["data"] if success else row["error"]["message"]
    # Actually interrupt the parent + all native children after a real committed
    # target map, once a genuine fresh composition has started but not committed.
    log=out/"interrupted.log"
    with log.open("wb") as f:
        p=subprocess.Popen(public(begin(job)),stdout=f,stderr=subprocess.STDOUT,start_new_session=True)
        observed=False;until=time.monotonic()+300
        live_status=live_recover=None
        try:
            while time.monotonic()<until and p.poll() is None:
                if live_status is None and (job/"state-0.json").is_file():
                    live_status=subprocess.Popen(public(cli+["status","--job",str(job)]),stdout=subprocess.PIPE,stderr=subprocess.PIPE)
                    live_recover=subprocess.Popen(public(cli+["recover","--job",str(job),"--expected-state",sha(job/"state-0.json")]),stdout=subprocess.PIPE,stderr=subprocess.PIPE)
                if (job/"state-2.json").is_file() and (job/"composed/coverage.png").is_file() and (job/"composed/coverage.png").stat().st_size>0 and not (job/"state-3.json").exists():
                    observed=True;os.killpg(p.pid,signal.SIGKILL);break
                time.sleep(.002)
            if p.poll() is None and not observed:os.killpg(p.pid,signal.SIGKILL)
            rc=p.wait(timeout=20)
        finally:
            if p.poll() is None:os.killpg(p.pid,signal.SIGKILL);p.wait()
    need(observed and rc==-signal.SIGKILL,"Did not interrupt actual partial composition")
    need(live_status is not None and live_recover is not None,"Missing live concurrency probes")
    live_out,live_err=live_status.communicate(timeout=30);locked_out,locked_err=live_recover.communicate(timeout=30)
    (out/"live-status.log").write_bytes(live_out+live_err);(out/"live-recover.log").write_bytes(locked_out+locked_err)
    live_row=json.loads(live_out)
    competing=json.loads(locked_out)
    need(live_row["ok"] and live_row["command"]=="surface-local.grip-rebind-status" and not competing["ok"]
         and competing["command"]=="surface-local.grip-rebind-recover" and competing["error"]["code"]=="CONFLICT","Wrong concurrent public envelopes")
    live=live_row["data"]
    need(live_status.returncode==0 and live["steps"] in (["registered"],["registered","donor"],["registered","donor","map"])
        and "candidate" not in live and live_recover.returncode==4 and "already running" in competing["error"]["message"],
        "Read-only active status or competing recovery lock was not enforced")
    # The original native compile really wrote at least part of a map.
    # Preserve exactly what the actual killed worker left, not a fake sentinel.
    interrupted_file_hashes={str(p.relative_to(job/"composed")):sha(p)
        for p in (job/"composed").rglob("*") if p.is_file()}
    need("coverage.png" in interrupted_file_hashes and (job/"composed/coverage.png").stat().st_size>0,
        "Interrupted compose has no actual bytes to preserve")
    prefix=call("before-recovery",cli+["status","--job",str(job)])
    need(prefix["steps"]==["registered","donor","map"] and "candidate" not in prefix,
        "Interrupted candidate unexpectedly visible")
    old_state=sha(job/"state-1.json")
    immutable={str(job/f"state-{i}.json"):sha(job/f"state-{i}.json") for i in range(3)}
    for i in range(3):
        for p,k in read(job/f"state-{i}.json")["files"].items():immutable[str(job/p)]=k
    bad=call("wrong-lease",cli+["recover","--job",str(job),"--expected-state",old_state],False)
    need("Stale or already complete" in bad,"Wrong stale lease refusal")
    good=call("actual-recovery",cli+["recover","--job",str(job),"--expected-state",prefix["state_sha256"]])
    need(good["stage"]=="cold" and good["steps"]==["registered","donor","map","compose","restore","cold"]
        and good["accepted"] is False and good["original_windows_transfer"] is False,
        "Did not recover genuine suffix")
    for p,k in {**original,**immutable}.items():need(sha(Path(p))==k,"Original or committed prefix changed")
    orphan=list(job.glob("orphan-compose-*"));need(len(orphan)==1 and (job/"composed").is_dir(),
        "Failed actual suffix was reused")
    retained={str(p.relative_to(orphan[0])):sha(p) for p in orphan[0].rglob("*") if p.is_file()}
    need(retained==interrupted_file_hashes,"Real interrupted suffix bytes were not preserved")
    again=call("complete-status",cli+["status","--job",str(job)])
    need(again==good,"Read-only status differs")
    last=call("completed-recover",cli+["recover","--job",str(job),"--expected-state",good["state_sha256"]],False)
    need("Stale or already complete" in last,"Completed recovery was not refused")
    final=read(job/"independent/verified.json");base=read(orig/"report.json")
    need(final["family_restored"] and final["independent_reopen"] and final["original_target_uv_and_slots"]
         and final["protected_violations"]==0 and final["parents"]==12 and final["children"]==36,
         "Actual final native candidate failed")
    need(all(final["seven"][k]["raw_sha256"]==base["seven"][k]["raw_sha256"] for k in base["seven"]),
         "Recovered seven maps do not match uninterrupted real reference")
    # A separate disposable job: actual committed data altered after registration;
    # status as well as recovery must now refuse it rather than trusting a state flag.
    invalid=out/"tamper-job"
    start=call("register-tamper",begin(invalid)+["--stop-after","registered"])
    badp=invalid/"request.json";badp.write_bytes(badp.read_bytes()+b" ")
    for tag,args in (("tampered-status",cli+["status","--job",str(invalid)]),
        ("tampered-recovery",cli+["recover","--job",str(invalid),"--expected-state",start["state_sha256"]])):
        message=call(tag,args,False);need("Committed grip stage files changed" in message,"Tamper was not detected")
    wrong=out/"wrong-input";badargs=begin(wrong);badargs[badargs.index("--expected-sha256")+1]="0"*64
    need("digest mismatch" in call("wrong-request",badargs,False) and not wrong.exists(),"Wrong request touched output")
    report=dict(schema="surface.grip-local-recovery.qualification.v1",actual_sigkill=rc,
        real_uncommitted_compose_retained=True,orphan_directory=orphan[0].name,
        actual_interrupted_files=interrupted_file_hashes,immutable_prefix_file_count=len(immutable),original_unchanged=True,
        stale_state_refused=True,completed_refused=True,tamper_refused=True,wrong_input_no_job=True,
        actual_live_status=True,competing_writer_refused=True,
        final=good,actual_seven_equal_to_uninterrupted=True,actual_independent_blender=True,
        original_windows_transfer=False,accepted=False)
    (out/"recovery-report.json").write_bytes(encode(report));print("RECOVERED_REAL_GRIP",json.dumps(report),flush=True)
if __name__=="__main__":
    p=argparse.ArgumentParser()
    for k in ("blender","core","rebind","core-evidence","evidence"):p.add_argument("--"+k,type=Path,required=True)
    invoke(p.parse_args())
