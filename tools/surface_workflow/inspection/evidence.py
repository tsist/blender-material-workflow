"""Verify the whole matrix, its actual cameras and the CLI render receipts."""
from pathlib import Path
import re
import subprocess
from time import monotonic

from ..jobs import CORE, digest, require, write
from ..transfer.runtime import environment
from ..transfer.frozen import check_hash
from .contract import HERE, BUILD, fields, label, project_tools, shots, spec


def implementation(files, blender):
    tools = project_tools()
    paths = list(HERE.glob("*.py")) + [HERE.parent/p for p in (
        "jobs.py","transfer/frozen.py","transfer/runtime.py","batch/protocol.py","batch/scene.py",
        "rebind/host.py","studio/__init__.py","host/_inspect.py","layers/_audit.py")]
    for sub in ("procedural","layers","host","studio","rebind","batch","grip","lineage","portable","transfer"):
        paths.extend(sorted((HERE.parent/sub).glob("*.py")))
    paths = list(dict.fromkeys(paths))
    paths.extend(tools/p for p in ("blenderctl/rendering.py","blenderctl/scenes.py",
                                  "blenderctl/render_contract.py","lighting_workflow_addon/__init__.py",
                                  "lighting_workflow_addon/presets.py"))
    return dict(host=BUILD, blender=str(blender), blender_sha256=files.pin(blender),
                core=str(CORE), core_sha256=files.pin(CORE), code={str(p):files.pin(p) for p in paths})


def _invoke(root, job, rt, deadline, files):
    directory = root/job["stage"]
    directory.mkdir()
    path = directory/"job.json"
    key = files.pin(path,write(path,job))
    threads = "1" if job["origin"]["kind"] == "pair" else "2"
    command = [str(rt.blender),"--background","--factory-startup","--disable-autoexec","--offline-mode",
               "--threads",threads,"--python-exit-code","1","--python",str(HERE/"worker.py"),"--",key]
    start = monotonic()
    require(start < deadline, "inspection timed out", "TIMEOUT")
    with (directory/"host.log").open("xb") as log:
        try:
            run = subprocess.run(command, cwd=directory, env=environment(directory), stdout=subprocess.PIPE,
                                 stderr=subprocess.STDOUT,timeout=deadline-start)
            log.write(run.stdout)
        except subprocess.TimeoutExpired as exc:
            log.write(exc.output or b"")
            raise
    stamps = re.findall(rb"(?m)^INSPECTION ([a-f0-9]{64})\r?$",run.stdout)
    require(run.returncode == 0 and len(stamps) == 1, "host failed, see "+str(directory/"host.log"),"WORKER_FAILED")
    return dict(job_sha256=key, result_sha256=stamps[0].decode(), seconds=round(monotonic()-start,3),
                log_sha256=files.pin(directory/"host.log"))


def stages(root, files, rt, common, saved=None, *, deadline=None):
    if deadline is None:
        deadline = monotonic()+rt.timeout
    origin = common["origin"]
    job = dict(**common, stage="prepare", file=origin["candidate"], sha256=origin["candidate_sha256"])
    receipts, pids = {}, []
    tools = project_tools()
    for stage in (("white",) if origin.get("side") == "white" else ("prepare","render")):
        job["stage"] = stage
        directory = root/stage
        proof = _invoke(root,job,rt,deadline,files) if saved is None else saved[stage]
        require(digest(job) == proof["job_sha256"], "stage input, checklist or implementation drift", "CONFLICT")
        files.pin(directory/"job.json",digest(job))
        files.pin(directory/"host.log",check_hash(proof["log_sha256"]))
        result = files.json(directory/"result.json",proof["result_sha256"])
        require(result["job_sha256"] == digest(job) and result["build"] == BUILD
                and all(result[k] == job[k] for k in ("stage","file","sha256"))
                and result["worker"] == str(HERE/"worker.py") and result["rig"] == str(HERE/"rig.py")
                and result["renderer"] == str(tools/"blenderctl/rendering.py")
                and result["preset"] == str(tools/"lighting_workflow_addon/presets.py"), "worker identity mismatch")
        pids.append(result["pid"])
        receipts[stage] = proof
        data = result["data"]
        if stage == "white":
            return receipts, pids, data, []
        if stage == "prepare":
            prepared = data
            child = directory/"review.blend"
            require(prepared["child"] == str(child) and not child.samefile(job["file"]), "wrong derivative")
            files.pin(child, check_hash(prepared["child_sha256"]))
            job = dict(**common, stage="render", file=str(child), sha256=prepared["child_sha256"],
                       asset_sha256=digest(prepared["asset"]),views_sha256=digest(prepared["views"]))
        else:
            require(data["asset_sha256"] == job["asset_sha256"] and data["views_sha256"] == job["views_sha256"],
                    "independent reopen mismatch")
    require(len(set(pids)) == 2, "expected independent Blender processes")
    return receipts, pids, prepared, data["frames"]


def coverage(root, files, rt, plan, prepared, frames):
    matrix = list(shots(plan))
    asset = prepared["asset"]
    views = prepared["views"]
    require(len(matrix) == len(frames) and set(views) == {v["id"] for v in plan["views"]},
            "incomplete view matrix")
    seen, pixels, controls, images, sizes = set(), set(), {}, [], []
    for n, ((view, light, engine),frame) in enumerate(zip(matrix,frames,strict=True)):
        name = view["id"]
        row = views[name]
        require((frame["view"],frame["light"],frame["engine"]) == (name,light,engine)
                and frame["camera_sha256"] == digest(row["camera"])
                and frame["lighting_sha256"] == digest(row["rigs"][light]), "wrong view, light or engine")
        require(frame["checks"] == [c["id"] for c in view["checks"]] and
                len(row["checks"]) == len(view["checks"]), "missing checkpoint")
        for check, hit in zip(view["checks"],row["checks"],strict=True):
            x1,y1,x2,y2 = check["area"]
            x,y = hit["xy"]
            require(all(hit[k] == check[k] for k in ("id","object","slot")) and
                    x1 <= x <= x2 and y1 <= y <= y2 and hit["object"] in asset["subjects"], "wrong checkpoint")
            controls.setdefault(check["id"], []).append(frame["sha256"])
        require(frame["sha256"] not in seen and check_hash(frame["pixels_sha256"]) not in pixels,
                "duplicate image or duplicate decoded pixels")
        seen.add(frame["sha256"])
        pixels.add(frame["pixels_sha256"])
        directory = root/"render"/("%03d" % n)
        path = directory/("render-%06d.png" % asset["frame"])
        require(str(path) == frame["file"], "wrong frame path")
        files.pin(path, check_hash(frame["sha256"]))
        report = files.json(directory/"render-report.json",frame["report_sha256"])
        settings = spec(plan,view,engine,row["camera"]["name"],asset["layer"],asset["frame"])
        out, = report["outputs"]
        image, = out["images"]
        require(all(report["settings"].get(k) == v for k,v in settings.items())
                and report["device"]["backend"] == settings["device"]["backend"]
                and report["source_saved"] is False and not report["resource_hashes"]
                and out["file"] == str(path) and out["sha256"] == frame["sha256"]
                and out["frame"] == asset["frame"] and image["format"] == "uint8"
                and (image["width"],image["height"]) == (view["width"],view["height"]),
                "CLI render proof differs from checklist")
        if "pair" in asset:
            display = report["actual_display_settings"]
            require(display["display_device"] == "sRGB" and display["use_curve_mapping"] is False
                    and abs(display["exposure"]-plan["exposure"]) < 1e-6
                    and all(display[k] == settings["color"][k] for k in ("view","look","gamma")),
                    "actual display transform drift")
            if engine == "CYCLES":
                denoise = report["actual_denoising_settings"]
                require(denoise["enabled"] is True and denoise["use_gpu"] is False
                        and denoise["denoiser"] == "OPENIMAGEDENOISE", "denoising drift")
        images.append(dict(path=str(path),sha256=frame["sha256"]))
        sizes.append([view["width"],view["height"]])
    require(rt.native("evidence",images=images) == sizes, "PNG decode or dimensions mismatch")
    return controls


def judgement(review, controls):
    fields(review,"reviewer decision findings")
    rows = review["findings"]
    require(label(review["reviewer"],128) and review["decision"] in ("pass","return")
            and isinstance(rows,dict) and set(rows) == set(controls), "need a finding for every checkpoint")
    for key, images in controls.items():
        item = rows[key]
        fields(item,"verdict notes images")
        require(item["verdict"] in ("pass","return") and label(item["notes"],2048)
                and item["images"] == images, "missing, stale or incomplete finding: "+key)
    decision = "return" if any(x["verdict"] == "return" for x in rows.values()) else "pass"
    require(decision == review["decision"], "decision contradicts findings")
