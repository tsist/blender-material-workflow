# SPDX-License-Identifier: GPL-3.0-or-later
"""Source checkout CLI for LOCAL, NEW Linux outputs, not the guarded Windows job ledger."""
import json
import os
from pathlib import Path
import platform
import re
import subprocess
import sys
import tempfile
from protocol import CODES, Failure, ROOT, envelope
from surface_cli import Parser, digest

GRIP={"grip-rebind-prepare":"Read both registered native mesh fields, validate an explicit correspondence and write only a ready JSON request",
      "grip-rebind-new":"Create a checked native grip material on a different, explicitly matched local mesh",
      "grip-rebind-status":"Read the last registered material-transfer checkpoint and its actual retained files",
      "grip-rebind-recover":"Resume the remaining local grip stages against a verified registered prefix"}
LOCAL = {**GRIP,"assembly-export-new": "Export a bounded original static assembly and its packed material slots to a new portable archive",
         "assembly-receive-new": "Rebuild standard maps on the included white model and verify the new project after reopening",
         "revision-maps-check": "Read and compare both published assembly map sets, real source meshes and protected pixels",
         "portable-slot-check": "Verify a prior trusted local slot exchange by reopening its receiver and independently reconstructing from the real library",
         "extract-slot-new": "Extract a supported local packed PBR slot into a new verified library, original PNGs and receiver",
         "catalog-apply-new": "Assign a pinned catalog asset to one named existing slot on a new protected project copy",
         "inspect-object": "Inspect every slot, graph and texture of one pinned existing mesh twice; create only a report",
         "mesh-pair-bake-new": "Bake real normal and AO from one pinned high OBJ to an existing correctly unwrapped low OBJ",
         "periodic-bake-new": "Bake a new six-map packed material from a pinned periodic height grid (no input project)",
         "author-new": "Build a NEW editable layered sphere and check it in another Blender 5.3.0 process",
         "maps-new": "Build a new editable UV sphere with pinned PBR PNGs, check packed bytes and scalar controls after reopening",
         "mask-new": "Paint a NEW 8/16-bit scalar PNG from pinned original and optional protect map, replay twice"}
MANAGED = "Existing-project / ledger actions require the Windows host; nothing was read, opened or submitted."
MIB = 1 << 20


def rows():
    return [dict(action_id="surface-local."+name, cli_command="surface-local "+name, label=doc,
                 scope="Linux x86_64 source checkout; explicitly trusted local tools",
                 host_scope="New local outputs only; no managed Windows job", product="Surface Workflow",
                 version="0.9.0", status="source route", evidence_file="docs/LINUX-CLI.md")
            for name, doc in LOCAL.items()]


def managed(action, params, **kwargs):
    if action != "describe":
        raise Failure("UNSUPPORTED", MANAGED)
    return envelope("surface.describe", data=dict(platform=sys.platform, offline_jobs=False,
                    local_actions=rows(), blender_build_verified=False, scope=MANAGED))


def arguments():
    p = Parser(prog="blenderctl surface-local", description=__doc__)
    sub = p.add_subparsers(dest="action", required=True)
    for name, description in LOCAL.items():
        cmd = sub.add_parser(name, help=description)
        if name in GRIP:
            if name=="grip-rebind-prepare":
                cmd.add_argument("--output",required=True,type=Path,help="A new, previously absent prepared JSON request")
            else:
                cmd.add_argument("--job",required=True,type=Path,help="A new owned job directory for new; the exact existing directory otherwise")
            if name in ("grip-rebind-new","grip-rebind-recover"):
                cmd.add_argument("--stop-after",choices=("registered","donor","map","compose","restore","cold"))
            if name=="grip-rebind-recover":
                cmd.add_argument("--expected-state",required=True,type=digest)
            if name in ("grip-rebind-new","grip-rebind-prepare"):
                cmd.add_argument("--request",required=True,type=Path)
                cmd.add_argument("--expected-sha256",required=True,type=digest)
                for executable in ("blender","core","rebind"):
                    cmd.add_argument("--"+executable,required=True,type=Path,help="Trusted matching Linux executable")
                    cmd.add_argument("--"+executable+"-sha256",required=True,type=digest)
            continue
        cmd.add_argument("--request", required=True, type=Path)
        cmd.add_argument("--expected-sha256", required=True, type=digest)
        cmd.add_argument("--output", required=True, type=Path, help="Previously absent file in a trusted private directory")
        if name in ("assembly-export-new","assembly-receive-new","revision-maps-check","portable-slot-check","catalog-apply-new","extract-slot-new","inspect-object","author-new","maps-new","periodic-bake-new","mesh-pair-bake-new"):
            cmd.add_argument("--blender", required=True, type=Path, help="Trusted Blender 5.3.0 binary")
            if name=="assembly-export-new":cmd.add_argument("--exchange-core",required=True,type=Path,help="Trusted Linux surface-exchange ELF from this checkout")
            if name=="revision-maps-check":cmd.add_argument("--core",required=True,type=Path,help="Trusted native surface-core comparator")
            if name == "author-new":
                cmd.add_argument("--layers", required=True, type=Path, help="Trusted surface-layers ELF from this build")
        else:
            cmd.add_argument("--core", required=True, type=Path, help="Trusted surface-core ELF from this build")
    return p


def tools():
    # Fixed checkout imports only; no script/module name comes from an input request.
    sys.path.insert(0, str(ROOT / "tools"))
    sys.path.insert(0, str(ROOT / "scripts/linux_native"))
    import author
    from surface_workflow import jobs
    from surface_workflow.tiling import posix_variant
    return author, jobs, posix_variant


def fixed_input(fs, path, ext, expected, max_size):
    path = fs.local(path, ext)
    with fs.directory(path.parent) as fd:
        return fs.checked_at(fd, path.name, expected, max_size)


def mask_new(a, work, request, author, jobs, fs):
    require = jobs.require
    p = json.loads(request.decode("utf-8-sig"), object_pairs_hook=jobs._pairs)
    require(isinstance(p, dict) and set(p) in
            (set("schema op image source strokes undo".split()), set("schema op image source strokes undo protect".split()))
            and p["schema"] == "surface.strokes.v1" and p["op"] == "paint"
            and isinstance(p["image"], str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,47}", p["image"]),
            "Expected one surface.strokes.v1 paint operation (use undo IDs for replay)", "INVALID_REQUEST")
    jobs.encode(p)  # reject NaN/Infinity
    dest = fs.local(a.output, ".png")
    # Fixed filenames in an owner-private directory. Core sees no external paths from the request.
    with fs.directory(dest.parent) as dfd:
        info = os.fstat(dfd)
        require(info.st_uid == os.geteuid() and not info.st_mode & 0o022, "Use a private output directory")
        try:
            os.stat(dest.name, dir_fd=dfd, follow_symlinks=False)
        except FileNotFoundError:
            pass
        else:
            raise jobs.Failure("Existing destination", "CONFLICT")
        for key in ("source", "protect"):
            if key in p:
                ref = p[key]
                require(isinstance(ref,dict) and set(ref)=={"path","sha256"}, "Expected pinned PNG","INVALID_REQUEST")
                img = work / (key+".png")
                img.write_bytes(fixed_input(fs, ref["path"], ".png", ref["sha256"], 64*MIB))
                p[key] = {**ref, "path": str(img)}
        binary = a.core.resolve(strict=True)
        require(a.core.is_absolute() and binary.is_file() and os.access(binary,os.X_OK),
                "Explicit trusted local surface-core required", "INVALID_REQUEST")
        candidate = work / "mask.png"
        def run(write):
            msg = dict(op="strokes",body=p)
            if write:
                msg["output"] = str(candidate)
            ret = subprocess.run([str(binary)],input=jobs.encode(msg),capture_output=True,timeout=120,cwd=work)
            require(ret.returncode == 0, "Native mask process failed", "WORKER_FAILED")
            reply=json.loads(ret.stdout)
            require(reply.get("ok"), reply.get("error","Mask validation failed"))
            return reply["data"]
        preview, actual = run(False), run(True)
        require(preview == actual and actual["sha256"] == jobs.sha(candidate) and actual["violations"] == 0,
                "Replay disagrees with actual mask", "CONFLICT")
        author.publish(candidate, dfd, dest.name)
        return dict(output=str(dest), request_sha256=a.expected_sha256, report=actual,
                    replay_verified=True, source_unchanged_by_tool=True, accepted=False)


def main(argv):
    p = arguments()
    a = p.parse_args(argv)
    cmd = "surface-local."+a.action
    if sys.platform != "linux" or platform.machine() != "x86_64":
        raise Failure("UNSUPPORTED", "Linux x86_64 source checkout required")
    author, jobs, fs = tools()
    try:
        if a.action in GRIP:
            from contextlib import redirect_stdout
            from grip_rebind_job import begin,recover,status,job_path
            # Keep progress on stderr and one machine-readable envelope on stdout.
            with redirect_stdout(sys.stderr):
                if a.action=="grip-rebind-prepare":
                    from grip_rebind_prepare import prepare
                    result=prepare(a)
                elif a.action=="grip-rebind-new":
                    result=begin(a)
                elif a.action=="grip-rebind-recover":
                    result=recover(a)
                else:
                    path=job_path(a.job)
                    with fs.directory(path) as fd:
                        result=status(path,fd)
        elif a.action in ("assembly-export-new","assembly-receive-new"):
            from assembly_portable_new import export, receive
            result=export(a) if a.action=="assembly-export-new" else receive(a)
        elif a.action=="revision-maps-check":
            from revision_maps_check import revision
            result=revision(a)
        elif a.action == "portable-slot-check":
            from portable_slot_check import check
            result=check(a)
        elif a.action == "extract-slot-new":
            from extract_slot_new import extract
            result=extract(a)
        elif a.action == "catalog-apply-new":
            from catalog_apply_new import apply
            result=apply(a)
        elif a.action == "inspect-object":
            from inspect_object import inspect
            result=inspect(a)
        elif a.action == "mesh-pair-bake-new":
            from mesh_pair_bake_new import bake
            result=bake(a)
        elif a.action == "periodic-bake-new":
            from periodic_bake_new import bake
            result=bake(a)
        else:
            with tempfile.TemporaryDirectory(prefix="surface-local-") as tmp:
                d=Path(tmp)
                raw=fixed_input(fs,a.request,".json",a.expected_sha256, MIB if a.action=="author-new" else 2*MIB)
                if a.action == "mask-new":
                    result=mask_new(a,d,raw,author,jobs,fs)
                elif a.action == "maps-new":
                    from maps_new import build
                    result=build(a,d,raw,author,fs)
                else:
                    if not a.blender.is_absolute() or not a.layers.is_absolute():
                        raise Failure("INVALID_REQUEST", "Specify absolute trusted binary paths")
                    snap=d/"request.json"
                    snap.write_bytes(raw)
                    result=author.author(snap, a.output, a.blender, a.layers)
                    if result["request_sha256"] != a.expected_sha256:
                        raise Failure("CONFLICT","Consumed a different request")
        reply=envelope(cmd,data=result)
    except (ValueError, TypeError, KeyError, OSError, RecursionError, RuntimeError, subprocess.TimeoutExpired, Failure, jobs.Failure) as exc:
        code=getattr(exc,"code",None)
        if not code:
            code=("CONFLICT" if isinstance(exc,FileExistsError) else "NOT_FOUND" if isinstance(exc,FileNotFoundError)
                  else "TIMEOUT" if isinstance(exc,subprocess.TimeoutExpired) else "IO_ERROR" if isinstance(exc,OSError)
                  else "VALIDATION_FAILED")
        reply=envelope(cmd,error=dict(code=code,message=str(exc)))
    print(json.dumps(reply,ensure_ascii=False,allow_nan=False))
    return 0 if reply["ok"] else CODES[reply["error"]["code"]]
