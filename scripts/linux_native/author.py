# SPDX-License-Identifier: GPL-3.0-or-later
"""Build a new, independently reopened Surface layers material on a UV sphere."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import uuid
from contextlib import contextmanager
import stat
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
MIB = 1024 * 1024
sys.path.insert(0, str(HERE.parents[1] / "tools"))
from surface_workflow.jobs import Failure
from surface_workflow.tiling.posix_variant import directory, local, regular_at


@contextmanager
def regular_path(value, suffix, limit):
    path = local(value, suffix)
    with directory(path.parent) as fd, regular_at(fd, path.name, limit) as opened:
        yield opened


def publish(candidate, fd, name):
    # Private staging + exclusive publication also works across mount points.
    temp = ".surface-" + uuid.uuid4().hex + ".tmp"
    stage = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=fd)
    try:
        with os.fdopen(stage, "wb") as out, candidate.open("rb") as src:
            shutil.copyfileobj(src, out, MIB)
            out.flush()
            os.fsync(out.fileno())
        os.link(temp, name, src_dir_fd=fd, dst_dir_fd=fd, follow_symlinks=False)
    finally:
        os.unlink(temp, dir_fd=fd)



def unique(pairs):
    data = {}
    for key, value in pairs:
        if key in data:
            raise ValueError("Duplicate JSON field: " + key)
        data[key] = value
    return data


def snapshot(request, folder):
    with regular_path(request, ".json", MIB) as (stream, size):
        raw = stream.read(MIB + 1)
        if len(raw) != size or not 0 < len(raw) <= MIB:
            raise ValueError("Changed or oversized recipe")
    item = json.loads(raw, object_pairs_hook=unique)
    images = item["recipe"]["images"]
    if not isinstance(images, list) or len(images) > 64:
        raise ValueError("Expected up to 64 registered maps")
    if set(item["paths"]) != {row["id"] for row in images} or len(item["paths"]) != len(images):
        raise ValueError("Expected exactly one path per image ID")
    total = 0
    for i, row in enumerate(images):
        source = item["paths"][row["id"]]
        dest = folder / f"map-{i}.png"
        with regular_path(source, ".png", 64*MIB) as (f, size):
            if not size:
                raise ValueError("Empty PNG")
            total += size
            if total > 512 * MIB:
                raise ValueError("Map inputs exceed 512 MiB")
            digest = hashlib.sha256()
            remaining = size
            with dest.open("xb") as out:
                while remaining:
                    block = f.read(min(MIB, remaining))
                    if not block:
                        raise ValueError("Truncated map")
                    out.write(block)
                    digest.update(block)
                    remaining -= len(block)
                if f.read(1) or digest.hexdigest() != row["sha256"]:
                    raise ValueError("Changed map: " + row["id"])
        item["paths"][row["id"]] = str(dest)
    return json.dumps(item, ensure_ascii=False, allow_nan=False).encode(), hashlib.sha256(raw).hexdigest()


def checked(cmd, **kwargs):
    proc = subprocess.run(cmd, capture_output=True, timeout=180, **kwargs)
    if proc.returncode:
        detail = (proc.stdout + proc.stderr).decode(errors="replace")[-4000:]
        raise RuntimeError(f"Command failed ({proc.returncode}): {detail}")
    return proc.stdout


def author(request, output, binary, layers):
    if sys.platform != "linux" or platform.machine() != "x86_64":
        raise ValueError("Expected Linux x86_64")
    output = local(output, ".blend")
    binary, layers = binary.resolve(strict=True), layers.resolve(strict=True)
    with directory(output.parent) as fd, tempfile.TemporaryDirectory(prefix=".surface-new-") as work:
        meta = os.fstat(fd)
        if not ((meta.st_uid == os.geteuid() and not meta.st_mode & 0o022)
                or (meta.st_uid == 0 and meta.st_mode & stat.S_ISVTX)):
            raise ValueError("Use a private output directory or root-owned sticky temporary directory")
        try:
            os.stat(output.name, dir_fd=fd, follow_symlinks=False)
        except FileNotFoundError:
            pass
        else:
            raise ValueError("Choose a NEW .blend path in an existing directory")
        d = Path(work)
        body, request_key = snapshot(request, d)
        cooked = json.loads(checked([str(layers)], input=body), object_pairs_hook=unique)
        if not cooked.get("ok") or cooked["data"]["recipe"]["schema"] != "surface.layers.compiled.v1":
            raise ValueError("Layer compiler did not produce a compiled recipe")
        (d / "binding.json").write_text(json.dumps(cooked["data"], ensure_ascii=False), encoding="utf-8")
        env = {k: v for k, v in os.environ.items()
               if not k.startswith(("BLENDER_", "PYTHON", "XDG_"))}
        env.update(HOME=work, TMPDIR=work, BLENDER_USER_RESOURCES=str(d / "profile"),
                   XDG_CONFIG_HOME=str(d / "config"), XDG_DATA_HOME=str(d / "data"),
                   XDG_CACHE_HOME=str(d / "cache"))
        for action in ("make", "cold"):
            checked([str(binary), "-b", "--factory-startup", "--disable-autoexec", "--offline-mode",
                     "--python-exit-code", "3", "--python", str(HERE / "worker.py"),
                     "--", action, work], env=env, cwd=work)
            if action == "make":
                for p in d.glob("map-*.png"):
                    p.unlink()  # Verify only data actually saved into the candidate.
        receipt = json.loads((d / "verified.json").read_bytes())
        if receipt["recipe_sha256"] != cooked["data"]["recipe"]["sha256"]:
            raise ValueError("Cold reopen returned another recipe")
        publish(d / "candidate.blend", fd, output.name)
        return dict(output=str(output), request_sha256=request_key, **receipt)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--blender", type=Path, required=True, help="Trusted Blender 5.3.0 executable")
    p.add_argument("--layers", type=Path, required=True, help="surface-layers built from this checkout")
    p.add_argument("recipe", type=Path)
    p.add_argument("new_blend", type=Path)
    a = p.parse_args()
    print(json.dumps(author(a.recipe, a.new_blend, a.blender, a.layers), ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except (Failure, KeyError, ValueError, TypeError, RuntimeError, OSError, subprocess.TimeoutExpired) as exc:
        sys.exit(str(exc))
