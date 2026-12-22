# SPDX-License-Identifier: GPL-3.0-or-later
"""Audit one .blend with this checkout's extension in a disposable Blender profile."""
import argparse
from contextlib import contextmanager
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent


def run(command, env, expected=(0,)):
    proc = subprocess.run(command, env=env, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    if proc.returncode not in expected:
        raise RuntimeError(f"{command!r}: expected {expected}, got {proc.returncode}\n{proc.stdout}")
    return proc


@contextmanager
def session(binary):
    if sys.platform != "linux" or platform.machine() != "x86_64":
        raise ValueError("Expected Linux x86_64")
    with tempfile.TemporaryDirectory(prefix="surface audit 临时 ") as tmp:
        folder = Path(tmp)
        env = {k: v for k, v in os.environ.items()
               if not k.startswith(("BLENDER_", "XDG_")) and k not in ("PYTHONPATH", "PYTHONHOME")}
        env.update(HOME=tmp, BLENDER_USER_RESOURCES=str(folder / "profile"),
                   XDG_CONFIG_HOME=str(folder / "config"), XDG_CACHE_HOME=str(folder / "cache"),
                   XDG_DATA_HOME=str(folder / "data"))
        blender = [str(binary.resolve(strict=True)), "-b", "--offline-mode", "--disable-autoexec"]
        version = run([blender[0], "--version"], env).stdout
        if version.splitlines()[0] != "Blender 5.3.0":
            raise ValueError("Pass the Blender 5.3.0 executable")
        package = folder / "packages"
        build = [sys.executable, "-B", str(HERE.parent / "build_release.py"), "--output", str(package)]
        run(build, env)
        run(build + ["--verify"], env)
        archive, = package.glob("surface_workflow-*.zip")
        run(blender + ["-c", "extension", "install-file", "-r", "user_default", "--enable", str(archive)], env)
        yield folder, blender, env


def audit(blender, env, blend):
    scene = blend.resolve(strict=True)
    if not scene.is_file() or scene.suffix.lower() != ".blend":
        raise ValueError("Expected a regular .blend file")
    proc = run(blender + [str(scene), "-c", "surface_audit"], env, (0, 1))
    lines = [line for line in proc.stdout.splitlines() if line.startswith("{")]
    if len(lines) != 1:
        raise RuntimeError(f"Missing unique audit result: {proc.stdout}")
    report = json.loads(lines[0])
    status = int(any(row["issues"] for row in report.values()))
    if status != proc.returncode:
        raise RuntimeError(f"Blender exit and audit result disagree: {proc.stdout}")
    return report, status


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--blender", required=True, type=Path)
    parser.add_argument("scene", type=Path)
    args = parser.parse_args()
    with session(args.blender) as (_, blender, env):
        result, status = audit(blender, env, args.scene)
        print(json.dumps(result, ensure_ascii=False))
        return status


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, RuntimeError) as exc:
        print(str(exc), file=sys.stderr)
        sys.exit(2)
