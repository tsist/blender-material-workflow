# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise the actual Linux project CLI through source handoff, review and branch commit."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--core", type=Path, required=True)
    p.add_argument("--blender", type=Path, required=True)
    p.add_argument("--keep", type=Path, help="New private directory for the fixture and resulting evidence")
    p.add_argument("--two-layer",action="store_true",help="Apply a second, UV-masked contrasting coat")
    p.add_argument("--mask-bits",type=int,choices=(8,16),help="Instead of a procedural checker use one pinned grayscale image")
    a = p.parse_args()
    if a.keep:
        a.keep.mkdir(mode=0o700)
        run(a.keep.resolve(), a)
    else:
        with tempfile.TemporaryDirectory(prefix="surface project 测试-") as tmp:
            run(Path(tmp), a)


def run(out, a):
    jobs = out / "run"
    jobs.mkdir(mode=0o700)
    source = out / "Hand off.blend"
    command = [a.blender.resolve(), "--background", "-t", "1", "--factory-startup", "--offline-mode", "--disable-autoexec",
               "--python-exit-code", "1", "--python", HERE / "project_fixture.py", "--", source]
    subprocess.run(command, check=True, timeout=120, capture_output=True)
    key = digest(source)
    cmd = [ROOT / "blenderctl", "surface-project", "--jobs", jobs, "--core",
           a.core.resolve(), "--blender", a.blender.resolve()]

    def call(action, *arguments, ok=True):
        proc = subprocess.run(cmd + [action, *arguments], capture_output=True, timeout=300, text=True)
        if (proc.returncode == 0) != ok:
            raise RuntimeError(proc.stdout + proc.stderr)
        if not proc.stdout:
            raise RuntimeError(proc.stderr)
        r = json.loads(proc.stdout)
        if not ok:
            print(action, "rejected:", r["error"], flush=True)
            return r["error"]
        print(action, "ok", flush=True)
        return r["data"]

    request = {
        "schema":"surface.request.v2", "branch":"coating", "generation":0,
        "object":"Review Sphere", "slot":0, "source":str(source), "expected_sha256":key,
        "expected_material":None, "edit": {
            "op":"compose", "name":"Review Paint",
            "layers":json.loads((ROOT / "tools/surface_workflow/layers/minimal.json").read_bytes())}}
    if a.two_layer or a.mask_bits:
        recipe=request["edit"]["layers"]["recipe"]
        recipe["layers"].append(dict(id="weathered",kind="over",enabled=True,strength=.8,inputs=[
            dict(port="weathered.coverage",channel="coverage",source=dict(kind="checker",scale=8,low=.1,high=.9)),
            dict(port="weathered.base_color",channel="base_color",source=dict(kind="constant",value=[.82,.19,.018])),
            dict(port="weathered.roughness",channel="roughness",source=dict(kind="constant",value=.84))]))
    if a.mask_bits:
        from mask_fixture import build
        mask=out/"original artist mask.png"
        build(request,mask,a.mask_bits)
        original_stat=(mask.read_bytes(),mask.stat().st_mode, source.stat().st_mode)
        def plan_for(f,ok=True): return call("plan-mask",f,digest(f),ok=ok)
    else:
        def plan_for(f,ok=True): return call("plan",f,ok=ok)
    req = out / "request.json"
    req.write_text(json.dumps(request), encoding="utf-8")
    # A real UDIM datablock is unsupported even if all other inputs are valid.
    tiled = out/"Tiled source.blend"
    subprocess.run(command[:-1]+["--tiled",tiled], check=True, timeout=120, capture_output=True)
    bad=out/"unsupported.json"
    bad.write_text(json.dumps(dict(request,source=str(tiled),expected_sha256=digest(tiled))),encoding="utf8")
    error=plan_for(bad,ok=False)
    assert "Unsupported or unpacked image" in error["message"], error
    assert not list(jobs.rglob("candidate.blend")) and not list(jobs.rglob("branch-*.json"))
    plan = plan_for(req)
    if a.mask_bits:
        original_request=req.read_bytes()
        original_mask=mask.with_name("artist-original-kept-offline.png")
        mask.rename(original_mask)  # only this generated fixture; the CLI never moves original assets
    r = call("run", "first", plan["plan"], plan["plan_sha256"])
    assert r["phase"] == "verified" and r["receipt"]["report"]["independent_reopen"]
    assert r["receipt"]["report"]["protected_instances"] == 1
    assert digest(Path(r["receipt"]["candidate"])) == r["receipt"]["candidate_sha256"]
    assert r == call("lookup", "first") == call("verify", "first")
    replay = call("run", "first", plan["plan"], plan["plan_sha256"])
    assert replay.pop("replay") and replay == r
    view = call("observe", "first")
    assert len(view["images"]) == 5
    assert all(digest(Path(item["path"])) == item["sha256"] for item in view["images"])
    review = out / "review.json"
    review.write_text(json.dumps(view["review"]), encoding="utf-8")
    assert call("accept", "first", r["receipt_sha256"], review, ok=False)["code"] == "VALIDATION_FAILED"
    accepted = dict(view["review"], decision="accept", notes="Synthetic QA fixture: verify review binding, not visual approval.")
    review.write_text(json.dumps(accepted), encoding="utf-8")
    head = call("accept", "first", r["receipt_sha256"], review)
    assert head["phase"] == "accepted" and head["head"]["generation"] == 1
    assert head == call("accept", "first", r["receipt_sha256"], review)
    assert call("run", "stale", plan["plan"], plan["plan_sha256"], ok=False)["code"] == "CONFLICT"
    assert call("cancel", "first", r["receipt_sha256"], ok=False)["code"] == "CONFLICT"
    # Inject the state from before the final accept write in this disposable fixture.
    # This simulates interruption after the real head pointer was advanced.
    state = jobs / "surface/requests/id-first/state.json"
    old = json.loads(state.read_bytes())
    old.pop("head")
    old["phase"] = "verified"
    state.write_text(json.dumps(old), encoding="utf-8")
    assert call("cancel", "first", r["receipt_sha256"], ok=False)["message"] == "candidate is already committed"
    assert call("accept", "first", r["receipt_sha256"], review)["head"] == head["head"]
    if a.mask_bits:
        assert req.read_bytes()==original_request and (original_mask.read_bytes(),original_mask.stat().st_mode,source.stat().st_mode)==original_stat
        original_mask.rename(mask)
    request["branch"] = "discard"
    req.write_text(json.dumps(request), encoding="utf-8")
    plan = plan_for(req)
    discard = call("run", "discard", plan["plan"], plan["plan_sha256"])
    assert call("cancel", "discard", "0"*64, ok=False)["code"] == "CONFLICT"
    # Damaged recorded receipt must not cause a partial cancel behind an error.
    evidence=Path(discard["receipt_path"]); candidate=Path(discard["receipt"]["candidate"])
    record=jobs/"surface/requests/id-discard/state.json"
    record_key, before_candidate, original_receipt=digest(record),digest(candidate),evidence.read_bytes()
    evidence.write_bytes(original_receipt+b" ")
    assert call("cancel","discard",discard["receipt_sha256"],ok=False)["code"] == "CONFLICT"
    assert digest(record)==record_key and digest(candidate)==before_candidate and evidence.read_bytes()==original_receipt+b" "
    evidence.write_bytes(original_receipt)
    canceled = call("cancel", "discard", discard["receipt_sha256"])
    assert canceled["phase"] == "canceled" and canceled == call("lookup", "discard")
    assert canceled == call("cancel", "discard", discard["receipt_sha256"])
    assert call("accept", "discard", discard["receipt_sha256"], review, ok=False)["code"] == "CONFLICT"
    assert not (jobs / "surface/heads/branch-discard.json").exists()
    assert digest(Path(discard["receipt"]["candidate"])) == discard["receipt"]["candidate_sha256"]
    assert digest(source) == key
    if a.mask_bits:
        assert (mask.read_bytes(),mask.stat().st_mode,source.stat().st_mode)==original_stat
        # The standalone readback must no longer find this generated loose source PNG.
        mask.rename(out/"artist-original-kept-offline.png")
    print(json.dumps(dict(source_sha256=key, candidate_sha256=r["receipt"]["candidate_sha256"],
                          generation=head["head"]["generation"], review_images=view["images"]),
                     ensure_ascii=False))


if __name__ == "__main__":
    main()
