# SPDX-License-Identifier: GPL-3.0-or-later
"""Use the Surface production ledger for a single local v2 Compose job on Linux."""
import argparse
import json
import os
from pathlib import Path
import platform
import stat
import sys

ROOT = Path(__file__).resolve().parents[2]


def private(path):
    p = Path(path)
    if not p.is_absolute() or not p.is_dir() or p.resolve(strict=True) != p:
        raise ValueError("Use an existing, direct absolute Linux jobs directory")
    meta = p.stat()
    if meta.st_uid != os.geteuid() or stat.S_IMODE(meta.st_mode) != 0o700:
        raise ValueError("Jobs directory must be owned by the current user with mode 0700")
    for sub in p.rglob("*"):
        try:
            meta = sub.lstat()
        except FileNotFoundError:
            continue  # A concurrent writer may remove its atomic-write stage.
        if not (stat.S_ISDIR(meta.st_mode) or stat.S_ISREG(meta.st_mode)) or meta.st_uid != os.geteuid():
            raise ValueError("Jobs directory must contain only owned directories and files")
        if meta.st_mode & 0o077 or (stat.S_ISREG(meta.st_mode) and meta.st_nlink != 1):
            raise ValueError("Jobs directory entries must be private")
    return p


def register_root(path, action):
    """A 0.9 Compose ledger never adopts an older or unrelated jobs directory."""
    marker = path/".surface-linux-compose-0.9"
    info = path.stat()
    expected = f"surface-linux-compose-0.9 {info.st_dev} {info.st_ino}\n".encode()
    if not marker.exists():
        if action != "plan" or any(path.iterdir()):
            raise ValueError("Start with an empty private jobs directory and plan first")
        fd = os.open(marker,os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_WRONLY,0o600)
        with os.fdopen(fd, "wb") as f:
            f.write(expected)
            f.flush()
            os.fsync(f.fileno())
    info = marker.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size != len(expected) or marker.read_bytes() != expected:
        raise ValueError("This is not the original 0.9 Compose ledger directory")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--jobs", type=Path, required=True)
    p.add_argument("--core", type=Path, required=True)
    p.add_argument("--blender", type=Path, required=True)
    p.add_argument("--timeout", type=int, default=240, choices=range(1,601), metavar="1-600")
    sub = p.add_subparsers(dest="action", required=True)
    sub.add_parser("plan").add_argument("request")
    mask = sub.add_parser("plan-mask", help="Freeze one explicit 8/16-bit grayscale PNG as a two-layer coverage mask")
    mask.add_argument("request"); mask.add_argument("expected_sha256")
    run = sub.add_parser("run")
    run.add_argument("request_id")
    run.add_argument("plan")
    run.add_argument("expected_sha256")
    for name in ("lookup", "verify", "observe"):
        sub.add_parser(name).add_argument("request_id")
    cancel = sub.add_parser("cancel")
    cancel.add_argument("request_id")
    cancel.add_argument("expected_sha256")
    accept = sub.add_parser("accept")
    accept.add_argument("request_id")
    accept.add_argument("expected_sha256")
    accept.add_argument("review")
    a = p.parse_args()
    if sys.platform != "linux" or platform.machine() != "x86_64":
        raise ValueError("Expected Linux x86_64")
    # Every process, including the Blender worker, uses the same native executable.
    core, blender = (path.resolve(strict=True) for path in (a.core, a.blender))
    if not all(path.is_file() and os.access(path, os.X_OK) for path in (core, blender)):
        raise ValueError("Expected a trusted Blender executable and surface-core binary")
    os.environ["SURFACE_LINUX_CORE"] = str(core)
    os.umask(0o077)
    jobs = private(a.jobs)
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(ROOT / "tools"))
    from surface_workflow.linux_compose import direct as absolute_file, check_request as request_guard
    from surface_workflow.api import execute
    from surface_workflow.jobs import read
    params = {k: v for k, v in vars(a).items() if k not in {"action", "blender", "core", "jobs", "timeout"}}
    if a.action == "plan-mask":
        from surface_workflow.linux_mask_input import intake, register
        req, image = intake(a.request, a.expected_sha256)
    elif a.action == "plan":
        request_guard(read(absolute_file(a.request, ".json")))
    elif a.action == "run":
        path = absolute_file(a.plan, ".json")
        if path.parent != jobs / "surface/plans":
            raise ValueError("Plan must have been registered by this jobs directory")
        request_guard(read(path, a.expected_sha256)["request"],jobs)
    elif a.action == "accept":
        absolute_file(a.review, ".json")
    register_root(jobs, "plan" if a.action=="plan-mask" else a.action)
    os.environ["SURFACE_PRIVATE_COMPOSE_JOBS"] = str(jobs)
    action=a.action
    if action=="plan-mask":
        staged=register(jobs,a.expected_sha256,req,image)
        params={"request":str(staged)}; action="plan"
    r = execute(action, params, blender=str(blender), jobs_dir=str(jobs), timeout=a.timeout)
    print(json.dumps(r, ensure_ascii=False, allow_nan=False))
    return 0 if r["ok"] else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        print(str(exc), file=sys.stderr)
        sys.exit(2)
