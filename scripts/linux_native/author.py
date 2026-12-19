# SPDX-License-Identifier: GPL-3.0-or-later
"""Build a new, independently reopened Surface layers material on a UV sphere."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import stat
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
MIB = 1024 * 1024


def unique(pairs):
    data = {}
    for key, value in pairs:
        if key in data:
            raise ValueError("Duplicate JSON field: " + key)
        data[key] = value
    return data


def snapshot(request, folder):
    if request.is_symlink() or not request.is_file():
        raise ValueError("Expected a local regular recipe")
    with request.open("rb") as stream:
        raw = stream.read(MIB + 1)
    if len(raw) > MIB:
        raise ValueError("Recipe exceeds 1 MiB")
    item = json.loads(raw, object_pairs_hook=unique)
    images = item["recipe"]["images"]
    if not isinstance(images, list) or len(images) > 64:
        raise ValueError("Expected up to 64 registered maps")
    if set(item["paths"]) != {row["id"] for row in images} or len(item["paths"]) != len(images):
        raise ValueError("Expected exactly one path per image ID")
    total = 0
    for i, row in enumerate(images):
        source = Path(item["paths"][row["id"]])
        if (not source.is_absolute() or source != source.resolve(strict=True)
                or source.suffix.lower() != ".png"):
            raise ValueError("Expected a direct absolute PNG path")
        dest = folder / f"map-{i}.png"
        with os.fdopen(os.open(source, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW), "rb") as f:
            meta = os.fstat(f.fileno())
            if not stat.S_ISREG(meta.st_mode) or not 0 < meta.st_size <= 64 * MIB:
                raise ValueError("Map must be a regular PNG of at most 64 MiB")
            total += meta.st_size
            if total > 512 * MIB:
                raise ValueError("Map inputs exceed 512 MiB")
            digest = hashlib.sha256()
            remaining = meta.st_size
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
    output = output.absolute()
    if output.suffix.lower() != ".blend" or os.path.lexists(output):
        raise ValueError("Choose a NEW .blend path in an existing directory")
    binary, layers = binary.resolve(strict=True), layers.resolve(strict=True)
    with tempfile.TemporaryDirectory(prefix=".surface-new-", dir=output.parent) as work:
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
        os.link(d / "candidate.blend", output)  # Same filesystem; never replace an existing destination.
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
    except (KeyError, ValueError, TypeError, RuntimeError, OSError, subprocess.TimeoutExpired) as exc:
        sys.exit(str(exc))
