# SPDX-License-Identifier: GPL-3.0-or-later
"""Make a self-contained, seam-crossing editable tile with only generated inputs."""
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import struct
import subprocess
import uuid
import zlib


ROOT = Path(__file__).resolve().parents[1]
WIDTH, HEIGHT = 256, 128


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def reference(path):
    return {"path": str(path), "sha256": digest(path)}


def png(folder, name, channels, pixels):
    def chunk(label, data):
        return (struct.pack(">I", len(data)) + label + data
                + struct.pack(">I", zlib.crc32(label + data)))

    head = struct.pack(">IIBBBBB", WIDTH, HEIGHT, 8, {1: 0, 3: 2}[channels], 0, 0, 0)
    stride = WIDTH * channels
    if len(pixels) != stride * HEIGHT:
        raise ValueError("Incorrect example image size")
    rows = b"".join(b"\x00" + pixels[i:i+stride] for i in range(0, len(pixels), stride))
    path = folder / (name + ".png")
    with path.open("xb") as stream:
        stream.write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", head)
                     + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))
    return reference(path)


def make_spec(folder):
    # The orange enamel disk straddles U=0. An ivory wave runs beneath it.
    base, cover, mask = bytearray(), bytearray(), bytearray()
    for y in range(HEIGHT):
        for x in range(WIDTH):
            dx = min(x + .5, WIDTH - x - .5)
            dy = y + .5 - HEIGHT / 2
            radius = math.hypot(dx, dy)
            line = abs(dy - 12 * math.sin(4 * math.pi * (x + .5) / WIDTH))
            base.extend((235, 217, 165) if line < 3 or 52 < abs(dy) < 55 else (22, 77, 82))
            cover.extend((255, 221, 139) if 22 < radius < 24 else (203, 68, 32))
            mask.append(255 if radius < 29 else 0)
    count = WIDTH * HEIGHT
    maps = dict(base_color=png(folder, "base_color", 3, base),
                metallic=png(folder, "metallic", 1, bytes(count)),
                normal=png(folder, "normal", 3, bytes([128, 128, 255]) * count),
                roughness=png(folder, "roughness", 1, bytes([150]) * count))
    layer = dict(id="disk", label="Orange disk", kind="cover", enabled=True,
                 mask=png(folder, "mask", 1, mask),
                 maps=dict(base_color=png(folder, "enamel", 3, cover),
                           roughness=png(folder, "gloss", 1, bytes([65]) * count)))
    recipe = dict(schema="surface.tile.v1", name="Enamel wave", mode="maps",
                  resolution=[WIDTH, HEIGHT], size_m=[.32, .16], params={}, maps=maps)
    return dict(recipe=recipe, seed=0, layers=[layer]), mask.count(255)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--exercise", action="store_true",
                        help="Also hide and restore the disk, checking both edges and the full map set.")
    args = parser.parse_args()
    work = ROOT / "runtime" / ("enamel-" + uuid.uuid4().hex[:12])
    work.mkdir(parents=True)
    print("Example directory:", work, flush=True)
    ps = Path(os.environ["ProgramFiles"]) / "PowerShell/7/pwsh.exe"

    def request(op, **fields):
        path = work / (uuid.uuid4().hex + ".json")
        with path.open("x", encoding="utf-8") as stream:
            json.dump(dict(schema="surface.tile.author.v1", op=op, **fields), stream)
        run = subprocess.run([str(ps), "-NoProfile", "-NonInteractive", "-File",
                              str(ROOT / "blenderctl.ps1"), "--compact", "--jobs-dir",
                              str(work / "jobs"), "--timeout", "600", "surface", "tile-author",
                              "--request", str(path), "--expected-sha256", digest(path)],
                             cwd=ROOT, capture_output=True, encoding="utf-8", errors="replace")
        if run.returncode:
            raise RuntimeError(run.stdout or run.stderr)
        response = json.loads(run.stdout)
        if not response["ok"]:
            raise RuntimeError(response["error"])
        return response["data"]

    def check(state):
        author, manifest = Path(state["author"]), Path(state["manifest"])
        if digest(author) != state["author_sha256"] or digest(manifest) != state["manifest_sha256"]:
            raise ValueError("Candidate or map manifest changed")
        maps = json.loads(manifest.read_bytes())["recipe"]["maps"]
        if (set(maps) != {"base_color", "roughness", "metallic", "normal"}
                or any(digest(manifest.parent / item["path"]) != item["sha256"]
                       for item in maps.values())):
            raise ValueError("Incomplete map set")
        if digest(manifest) not in manifest.with_name("USAGE.md").read_text("utf-8"):
            raise ValueError("Incorrect connection guide")
        return {"path": str(author), "sha256": state["author_sha256"]}

    def change(state, enabled):
        source = check(state)
        info = request("inspect", source=source)
        if not info["editable"] or info["gains"]:
            raise ValueError("Expected the unmodified example controls")
        sign = 1 if enabled else -1
        samples = [[x, 48, 0, 180 * sign] for x in (0, WIDTH - 1)]
        plan = request("plan", source=source, revision=info["record"]["revision"],
                       edit=dict(id="disk", enabled=enabled),
                       expect=dict(base_color=dict(min_pixels=area, samples=samples)))
        if (plan["channels"] != ["base_color", "roughness"]
                or digest(Path(plan["preview"])) != plan["selection_sha256"]):
            raise ValueError("Unexpected preview or editable channels")
        print("Selection:", plan["preview"], flush=True)
        result = request("build", plan=dict(path=plan["plan"], sha256=plan["plan_sha256"]))
        check(result)
        for key in ("base_color", "roughness"):
            data = result["checks"]["raw"][key]
            if data["changed"] != area or data["violations"]:
                raise ValueError(f"Incorrect result for {key}")
        return result

    spec, area = make_spec(work)
    original = request("create", spec=spec)
    check(original)
    print("Open this original author file:", original["author"], flush=True)
    print("Select Orange disk near either edge, then turn off its visibility.")
    if args.exercise:
        edited = change(original, False)
        restored = change(edited, True)
        check(original)
        if restored["manifest_sha256"] != original["manifest_sha256"]:
            raise ValueError("Restoring the disk changed the original maps")
        print("Edited:", edited["author"])
        print("Restored:", restored["author"])
        print(f"Matched both edges, {area} changed pixels per channel, full restoration.")


if __name__ == "__main__":
    main()
