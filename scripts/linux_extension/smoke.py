# SPDX-License-Identifier: GPL-3.0-or-later
"""Install the release ZIP and use its real operators in clean Blender 5.3 processes."""
import argparse
from pathlib import Path
import tempfile
import os
import subprocess
import sys

HERE = Path(__file__).resolve().parent


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--blender", type=Path, required=True)
    args = parser.parse_args()
    binary = str(args.blender.resolve(strict=True))
    with tempfile.TemporaryDirectory(prefix="surface 目录 ") as tmp:
        root = Path(tmp)
        env = {k: v for k, v in os.environ.items() if not k.startswith(("BLENDER_", "XDG_"))
               and k not in ("PYTHONPATH", "PYTHONHOME", "SURFACE_BUILTIN_LIBRARY")}
        env.update(HOME=tmp, XDG_CONFIG_HOME=str(root / "config"),
                   XDG_CACHE_HOME=str(root / "cache"), XDG_DATA_HOME=str(root / "data"),
                   BLENDER_USER_RESOURCES=str(root / "profile"), PYTHONDONTWRITEBYTECODE="1")
        def run(args):
            return subprocess.run(args, env=env, cwd=root, check=True, timeout=180)
        version = subprocess.check_output([binary, "--version"], env=env, text=True).splitlines()[0]
        if version != "Blender 5.3.0":
            parser.error("Pass the Blender 5.3.0 binary (got " + version + ")")
        build = [sys.executable, "-B", str(HERE.parent / "build_release.py"), "--output", "dist"]
        run(build)
        run(build + ["--verify"])
        bundle, = (root / "dist").glob("surface_workflow-*.zip")
        cmd = [binary, "-b", "--offline-mode", "--disable-autoexec"]
        run(cmd + ["-c", "extension", "install-file", "-r", "user_default", "--enable", str(bundle)])
        worker = ["--python-exit-code", "71", "--python", str(HERE / "receiver.py"), "--"]
        run(cmd + worker + ["create", tmp])
        run(cmd + worker + ["assign", tmp])
        (root / "内容包").rename(root / "pack-unavailable")
        run(cmd + [str(root / "receiver.blend")] + worker + ["reopen", tmp])
        print("PASS: ZIP installed; real catalog assignment and reuse; reopened material with packed image.")


if __name__ == "__main__":
    main()
