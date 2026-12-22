# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise the production CLI without a test-only material implementation."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import zlib

HERE = Path(__file__).resolve().parent
EXAMPLES = HERE.parents[1] / "tools/surface_workflow/layers"


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--blender", required=True)
    p.add_argument("--layers", required=True)
    a = p.parse_args()
    cli = [sys.executable, "-B", str(HERE / "author.py"), "--blender", a.blender, "--layers", a.layers]

    def chunk(tag, payload):
        return struct.pack(">I", len(payload)) + tag + payload + struct.pack(">I", zlib.crc32(tag + payload))

    def run(recipe, target, success=True):
        proc = subprocess.run(cli + [str(recipe), str(target)], capture_output=True, text=True)
        if (proc.returncode == 0) != success:
            raise RuntimeError(proc.stdout + proc.stderr)
        if success:
            print(proc.stdout.strip())
            return json.loads(proc.stdout)
        print("Rejected:", proc.stderr.strip()[-300:])

    with tempfile.TemporaryDirectory(prefix="surface 纹理 ") as temp:
        d = Path(temp)
        sheen = run(EXAMPLES / "sheen.json", d / "New sheen.blend")
        if not sheen["cold_reopen"] or len(sheen["layers"]) < 2 or "sheen_tint" not in sheen["channels"]:
            raise RuntimeError(sheen)
        im = d / "注册.png"
        im.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 4, 4, 8, 2, 0, 0, 0))
                       + chunk(b"IDAT", zlib.compress((b"\0" + b"\x20\x40\x80" * 4) * 4)) + chunk(b"IEND", b""))
        sample = json.loads((EXAMPLES / "minimal.json").read_bytes())
        spec = sample["recipe"]
        spec["images"].append(dict(id="color", bits=8, role="sRGB", size_px=[4, 4],
                                   uv=spec["uv"], registration=spec["registration"],
                                   sha256=hashlib.sha256(im.read_bytes()).hexdigest(),
                                   bindings=[dict(port="base.base_color", component="RGB")]))
        spec["layers"][0]["inputs"][0]["source"] = dict(kind="image", image="color", component="RGB")
        sample["paths"] = {"color":str(im)}
        recipe = d / "Mapped.json"
        recipe.write_text(json.dumps(sample), encoding="utf-8")
        out = d / "Mapped.blend"
        result = run(recipe, out)
        if result["maps"] != 1 or not result["cold_reopen"]:
            raise RuntimeError(result)
        indirect = d / "indirect"
        indirect.symlink_to(d, target_is_directory=True)
        run(indirect / recipe.name, d / "bad-recipe-parent.blend", False)
        run(recipe, indirect / "bad-destination.blend", False)
        sample["paths"]["color"] = str(indirect / im.name)
        indirect_recipe = d / "indirect.json"
        indirect_recipe.write_text(json.dumps(sample))
        run(indirect_recipe, d / "bad-map-parent.blend", False)
        fifo = d / "fifo.json"
        os.mkfifo(fifo)
        run(fifo, d / "bad-fifo.blend", False)
        if list(d.glob("bad-*.blend")):
            raise RuntimeError("Published a refused indirect or nonregular input")
        keep = out.read_bytes()
        run(recipe, out, False)
        if out.read_bytes() != keep:
            raise RuntimeError("Overwrote an existing project")
        im.write_bytes(b"not the registered map")
        run(recipe, d / "Bad.blend", False)
        if (d / "Bad.blend").exists():
            raise RuntimeError("Published a failed job")
        print("PASS: layered sheen; registered packed PNG; existing output preserved; changed map rejected")


if __name__ == "__main__":
    main()
