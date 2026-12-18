"""Local acceptance driver. Only disposable processes started by this test are terminated."""
import argparse
from copy import deepcopy
from pathlib import Path
import re
import subprocess
import sys
import time

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT/"tools"))
from surface_workflow.jobs import digest, read, require, sha, write
from surface_workflow.rebind import REBIND, INHERITED_MATERIAL
from surface_workflow.transfer.cli import Parent, execute
from surface_workflow.transfer.runtime import Private, environment
from surface_workflow.transfer.steps import Steps

AUDIT = ROOT/"runtime/audit/material-b4-transfer-20261217"
SOURCE = ROOT/"runtime/audit/material-b3-rebind-20261217/release030/builds"
SOURCE_PLAN = "a1e03f989a1d65b346bdc88f24e09d8863b9302182c6e0016c515e9cd1556a5c"
SOURCE_ENGINE = "b804a6835e916edb32e171be56e72df806745f0b14a2044ea527d9c92754119d"
BLENDER = read(AUDIT/"discover.json")["data"]["selected_blender"]["file"]


def ref(file):
    return dict(path=str(file), sha256=sha(file))


def local_plan(out):
    """Refreeze only the known historical test vector for the installed binary."""
    original = read(SOURCE/"plan.json", SOURCE_PLAN)
    require(original["engine_sha256"] == SOURCE_ENGINE and REBIND.resolve() == REBIND,
            "unexpected original fixture or installed engine")
    path = out/"plan.json"
    write(path, dict(original, engine_sha256=sha(REBIND)))
    return path


def make(out, plan, chart):
    request = out/"request.json"
    write(request, dict(schema="surface.transfer.v1", plan=ref(plan), chart=ref(chart),
                        material="Grip restored"))
    return request


def call(out, rid, request=None, state=None):
    opts = dict(request_id=rid)
    if request:
        action = "transfer"
        opts.update(request=str(request), expected_sha256=sha(request))
    elif state:
        action = "transfer-recover"
        opts.update(expected_sha256=state)
    else:
        action = "transfer-status"
    return execute(action, opts, blender=BLENDER, jobs_dir=out/"j", timeout=180)


def check(out, label, result, code=None):
    require(read(out/(label+".json"), write(out/(label+".json"), result)) == result,
            "response readback failed")
    if code:
        require(not result["ok"] and result["error"]["code"] == code and not result["data"],
                label + " expected " + code + " got " + str(result)[:550])
    else:
        require(result["ok"] and not result["data"]["accepted"], label + str(result["error"]))
    print(label, code or result["data"]["phase"], flush=True)
    return result["data"]


def directory(out, rid):
    return out/"j/transfer"/("id-"+rid)


def interrupted(out, rid, phase, request, state):
    # Instrument only the private test process, after real NTFS checkpoint publication.
    # No test payload, exit switch, or new trust path exists in production code.
    save = Parent.save
    def pause(parent, data):
        save(parent, data)
        if data["phase"] == phase and not data["error"]:
            write(out/(rid+"-"+phase+".pause.json"), dict(status=parent.status()))
            time.sleep(120)
            raise RuntimeError("test supervisor did not terminate this process")
    Parent.save = pause
    raise RuntimeError(str(call(out, rid, request, state))[:500])


def kill_at(out, rid, phase, request=None, state=None):
    label = rid+"-"+phase
    flag = out/(label+".pause.json")
    args = [sys.executable, "-B", __file__, "--batch", out.name, "--child", rid, "--phase", phase]
    args.extend(["--request", str(request)] if request else ["--state", state])
    with (out/(label+".log")).open("xb") as log:
        proc = subprocess.Popen(args, stdout=log, stderr=subprocess.STDOUT, env=environment(out))
        try:
            deadline = time.monotonic() + 180
            while not flag.exists() and proc.poll() is None and time.monotonic() < deadline:
                time.sleep(.1)
            require(flag.is_file() and proc.poll() is None, "checkpoint not reached: " + label)
            paused = read(flag)["status"]
            require("receipt" not in paused and paused["phase"] == phase and not paused["accepted"],
                    "published unfinished candidate")
            check(out, label+"-locked", call(out,rid,state=paused["state_sha256"]), "CONFLICT")
            if rid == "drift":
                # Opening for append without writing must fail while this parent owns the read set.
                try:
                    with (out/"drift/chart.json").open("ab"):
                        raise RuntimeError("input was writable")
                except PermissionError:
                    pass
        finally:
            if proc.poll() is None:
                proc.kill()
            exit_code = proc.wait(timeout=15)
    require(exit_code != 0, "failed to terminate our own driver")
    stopped = check(out,label+"-stopped",call(out,rid))
    require(paused == stopped, "state changed after interruption")
    write(out/(label+"-exit.json"), dict(pid=proc.pid, exit_code=exit_code, phase=phase,
          job_id=stopped["job_id"], state_sha256=stopped["state_sha256"]))
    return stopped


def cli_reject(out, jobs, label, *args):
    proc = subprocess.run(["pwsh","-NoProfile","-File",ROOT/"blenderctl.ps1","--jobs-dir",jobs,
            "--timeout","180","surface",*args], env=environment(out), capture_output=True, timeout=200)
    path = out/(label+".json")
    with path.open("xb") as stream:
        stream.write(proc.stdout)
    reply = read(path)
    require(proc.returncode and not reply["ok"] and reply["error"]["code"] == "NOT_FOUND",
            str(reply)[:400])
    print(label, "NOT_FOUND", flush=True)


def child(root, name):
    d = root/name/"sealed"/"requests"/("id-"+name)
    state = read(d/"state.json")
    return read(d/state["receipt_file"], state["receipt_sha256"])


def verify(out, rid, result):
    state = read(directory(out,rid)/"state.json", result["state_sha256"])
    receipt = result["receipt"]
    require(digest(receipt) == result["receipt_sha256"] and receipt["accepted"] is False and
            state["phase"] == "verified" and state["accepted"] is False, "unexpected publication")
    folders = [directory(out,rid)/p["job_id"] for p in state["parts"]]
    base, restored = child(folders[1],"compose"), child(folders[2],"restore")
    fresh = read(folders[3]/"cold/cold/snapshot.json", receipt["fresh_sha256"])
    inputs = read(directory(out,rid)/("input-"+state["intent"]+".json"),state["intent"])
    before = read(Path(inputs["snapshot"]), inputs["snapshot_sha256"])
    staged = read(folders[0]/"stage/stage/staged.json")
    uv = read(folders[0]/"stage/stage/result.json")["data"]["uv"]
    require(base["report"]["family"]["strength"] == 1 and
            sha(base["candidate"]) == base["candidate_sha256"] != receipt["candidate_sha256"]
            and digest(restored) == receipt["restore_receipt_sha256"] and
            restored == fresh["source"]["receipt"] and
            sha(receipt["candidate"]) == restored["candidate_sha256"] == receipt["candidate_sha256"]
            and receipt["candidate"] == restored["candidate"] and
            receipt["strength"] == 0 and receipt["pins"] == {"strength":"operator"}
            and receipt["events"] == ["finger.polish","restore.grain","under.collar"]
            and [e["op"] for e in fresh["journal"]["events"]] == ["add","erase","add"],
            "wrong final candidate, pin or order")
    for key in ("mask", "material"):
        require(before["author"]["family"]["record"][key] == fresh["author"]["family"]["record"][key],
                "lost inherited or local parameter")
    require(staged["others"] == fresh["others"] == receipt["others"] and
            fresh["others"]["slots"] == 59 and fresh["others"]["faces"] == 9726 and
            fresh["grip"]["maps"]["guard"]["raw_sha256"] == before["grip"]["maps"]["guard"]["raw_sha256"]
            and fresh["grip"]["maps"]["guard"]["nonzero"] == 32562 and
            fresh["grip"]["maps"]["weight"]["nonzero"] == 0 and
            uv == receipt["uv"] and fresh["active"] == fresh["render"] == "GuideUV"
            and uv["layers"][uv["active"]]["name"] == "GuideUV" and uv["uv"] == "GripUV"
            and [v["name"] for v in uv["layers"] if v["render"]] == ["GuideUV"], "inventory drift")
    for index,name in ((1,"compose"),(2,"restore")):
        for mode in ("plan","write","verify"):
            require(read(folders[index]/name/"sealed"/mode/"result.json")["data"]["uv"] == uv,
                    "UV changed in " + name + " " + mode)
    return dict(job_ids=[f.name for f in folders], intent=state["intent"],
                receipt_sha256=digest(receipt), restored_sha256=digest(restored),
                cold_sha256=digest(fresh), candidate=ref(Path(receipt["candidate"])),
                donor_uv=receipt["donor_uv"], recipient_uv=uv, guard_nonzero=32562,
                guard_sha256=fresh["grip"]["maps"]["guard"]["raw_sha256"],
                weight_nonzero=0, strengths=[1,0], events=receipt["events"],
                pins=receipt["pins"], other_slots=59, other_faces=9726,
                mapped=[staged["evidence"][key] for key in ("parents","children")], accepted=False)


def interruptions(out, req):
    rid = "resume"
    first = kill_at(out,rid,"composed",request=req)
    replay = check(out,"unfinished-replay",call(out,rid,req))
    require(replay["replay"] and replay["state_sha256"] == first["state_sha256"] and
            "receipt" not in replay, "replayed an unfinished candidate")
    parent = directory(out,rid)
    base_root = parent/first["job_id"]
    mid = child(base_root, "compose")
    require(mid["report"]["family"]["strength"] == 1, "test did not hit uncorrected intermediate")
    cli_reject(out,out/"j","public-lookup","lookup","--request-id","compose")
    cli_reject(out,base_root/"compose","private-accept","accept","--request-id","compose",
               "--expected-sha256",digest(mid),"--review",out/"no-review.json")
    second = kill_at(out,rid,"restored",state=first["state_sha256"])
    check(out,"stale-recover",call(out,rid,state=first["state_sha256"]), "CONFLICT")
    restored = child(parent/second["job_id"],"restore")
    require(restored["report"]["family"]["strength"] == 0 and
            not (parent/second["job_id"]/"cold").exists(), "wrong interruption boundary")
    resumed = check(out,"resumed",call(out,rid,state=second["state_sha256"]))
    require(resumed["attempts"] == 3 and len({first["job_id"],second["job_id"],resumed["job_id"]}) == 3,
            "reused attempt directory")
    check(out,"complete-recover",call(out,rid,state=resumed["state_sha256"]), "CONFLICT")
    # Deliver a real late cold result into the discarded attempt, after successful recovery.
    previous = parent/second["job_id"]/"cold"
    s = read(parent/"state.json")
    owner = dict(request_id=rid,intent=s["intent"],job_id=second["job_id"],name="cold",
                 prefix=digest(s["parts"][:3]))
    rt = Private(BLENDER, previous, 180, owner)
    t = read(out/"plan.json")["target"]
    rt.invoke(previous/"cold","cold",restored["candidate"],restored["candidate_sha256"],
              source=dict(object=t["object"],slot=t["slot"],receipt=restored),uv=t["grip"]["uv"])
    write(previous/"proof.json",dict(owner=owner,record=dict(workers=rt.proofs)))
    after = check(out,"late-status",call(out,rid))
    require(resumed == after and sha(previous/"cold/snapshot.json") != resumed["receipt"]["fresh_sha256"],
            "late process replaced final result")
    verified = verify(out,rid,after)
    require(verified["job_ids"] == [first["job_id"], first["job_id"], second["job_id"],resumed["job_id"]],
            "rebuilt a committed prefix")
    return verified


def negatives(out, req, good):
    plan = read(out/"plan.json")
    alt = out/"alternative.json"
    write(alt,dict(read(req),material="Different"))
    check(out,"same-id",call(out,"good",alt),"CONFLICT")
    for rid, name, code in (("reserved",INHERITED_MATERIAL,"INVALID_REQUEST"),
                            ("existing","Porcelain - study","VALIDATION_FAILED")):
        bad = out/(rid+".request.json")
        write(bad,dict(read(req),material=name))
        check(out,rid+"-error",call(out,rid,bad),code)
        require(not list(directory(out,rid).rglob("*.blend")), "name conflict produced a project")
    wrong = deepcopy(plan)
    wrong["chart"]["pairs"][0]["corners"] = [3,1,0]
    wrong["chart_sha256"] = digest(wrong["chart"])
    missing = deepcopy(plan)
    missing["target"]["grip"]["uv"] = "MissingLayer"
    for rid, spec in [("chart",wrong),("missing",missing)]:
        root = out/rid
        write(root/"plan.json",spec)
        write(root/"chart.json",spec["chart"])
        request = make(root,root/"plan.json",root/"chart.json")
        check(out,rid+"-error",call(out,rid,request),"VALIDATION_FAILED")
        data = check(out,rid+"-status",call(out,rid))
        require("receipt" not in data and data["error"]["step"] == "stage" and
                not list(directory(out,rid).rglob("*.blend")), "preflight produced a candidate")

    drift = out/"drift"
    chart = drift/"chart.json"
    write(chart,plan["chart"])
    request = make(drift,out/"plan.json",chart)
    before = kill_at(out,"drift","composed",request=request)
    # Only this test-owned throwaway input changes. Valid JSON, same parsed meaning, different bytes.
    with chart.open("ab") as stream:
        stream.write(b"\n")
    check(out,"drift-denied",call(out,"drift",state=before["state_sha256"]),"CONFLICT")
    require(check(out,"drift-after",call(out,"drift")) == before, "advanced despite input change")
    # Inject a previous successful request's actual receipt digest into the runner's return value.
    # The unmodified real ledger on disk must win. No original or private receipt is overwritten.
    run = Steps.run
    def obsolete(steps, root, owner, name):
        record = run(steps, root, owner, name)
        if name == "restore":
            old = good["receipt"]["restore_receipt_sha256"]
            require(old != record["receipt_sha256"], "need a different receipt")
            return dict(record, receipt_sha256=old)
        return record
    try:
        Steps.run = obsolete
        check(out,"wrong-receipt",call(out,"wrong",req),"CONFLICT")
    finally:
        Steps.run = run
    stale = check(out,"wrong-status",call(out,"wrong"))
    require(stale["phase"] == "composed" and stale["error"]["step"] == "restore"
            and "receipt" not in stale, "wrong restore reached cold publication")
    retry = check(out,"retry",call(out,"wrong",state=stale["state_sha256"]))
    abandoned = child(directory(out,"wrong")/stale["job_id"],"restore")
    require(retry["receipt"]["restore_receipt_sha256"] not in
            (digest(abandoned),good["receipt"]["restore_receipt_sha256"]), "reused old receipt")
    return verify(out,"wrong",retry)


def experiment(out):
    out.mkdir()
    plan = local_plan(out)
    req = make(out, plan, SOURCE/"chart.json")
    spec = read(plan)
    donor = read(spec["snapshot"])
    inputs = [SOURCE/"plan.json",SOURCE/"chart.json", Path(spec["snapshot"]),
              Path(spec["target"]["source"]),Path(donor["source"]["receipt"]["candidate"])]
    inputs.extend(Path(row["path"]) for row in donor["grip"]["maps"].values() if "path" in row)
    frozen = [ref(p) for p in inputs]
    write(out/"before.json",dict(files=frozen))
    good = check(out,"good",call(out,"good",req))
    readback = check(out,"readback",call(out,"good"))
    replay = check(out,"replay",call(out,"good",req))
    require(good == readback and dict(good,replay=True) == replay, "replay diverged")
    normal = verify(out,"good",good)
    resumed = interruptions(out,req)
    retry = negatives(out,req,good)
    require([ref(p) for p in inputs] == frozen and not list(out.rglob("heads/branch-*.json")),
            "input drift or unexpected acceptance")
    require(check(out,"final-status",call(out,"good")) == good, "successful result changed")
    summary = dict(normal=normal,resumed=resumed,retry=retry,request=ref(req),
                   unchanged=frozen, branch_heads=[], host=BLENDER)
    require(read(out/"passed.json",write(out/"passed.json",summary)) == summary,"summary changed")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--batch",required=True)
    p.add_argument("--child",choices=("resume","drift"))
    p.add_argument("--phase",choices=("composed","restored"))
    p.add_argument("--request")
    p.add_argument("--state")
    args = p.parse_args()
    require(re.fullmatch("[a-z][a-z0-9_-]{0,11}",args.batch), "need short fresh batch")
    out = AUDIT/args.batch
    if args.child:
        interrupted(out,args.child,args.phase,args.request,args.state)
    else:
        experiment(out)
