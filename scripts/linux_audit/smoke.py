# SPDX-License-Identifier: GPL-3.0-or-later
"""Check actual installation, saved managed data and the public audit exit contract."""
import argparse
import hashlib
from pathlib import Path
import sys

from audit import HERE, run, session


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--blender", required=True, type=Path)
    opts = parser.parse_args()
    import json
    with session(opts.blender) as (folder, blender, env):
        run(blender + ["--python-exit-code", "70", "--python", str(HERE / "fixture.py"), "--", str(folder)], env)
        for png in folder.glob("*.png"):
            png.unlink()  # Packed maps must survive without their source images.
        good, bad = folder / "good.blend", folder / "damaged.blend"
        before = [hashlib.sha256(path.read_bytes()).hexdigest() for path in (good, bad)]
        cmd = [sys.executable, "-B", str(HERE / "audit.py"), "--blender", blender[0]]
        row = json.loads(run(cmd + [str(good)], env).stdout)["Linux audit 材质"]
        if row["issues"] or len(row["images"]) != 10 or row["instance_id"] != "linux-audit-fixture":
            raise RuntimeError(row)
        faults = json.loads(run(cmd + [str(bad)], env, (1,)).stdout)["Linux audit 材质"]["issues"]
        if "invalid_edit_data" not in faults:
            raise RuntimeError(faults)
        run(cmd + [str(folder / "missing.blend")], env, (2,))
        if before != [hashlib.sha256(path.read_bytes()).hexdigest() for path in (good, bad)]:
            raise RuntimeError("Audit changed its input")
        print(f"PASS: fresh ZIP installs; cold audit of {len(row['images'])} packed maps; invalid native "
              "edit rejected; missing project rejected; both input projects unchanged")


if __name__ == "__main__":
    main()
