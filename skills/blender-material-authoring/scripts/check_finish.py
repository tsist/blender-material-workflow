"""Check a trusted, local Surface 0.9 tile-finish job. Never accepts artwork."""
import argparse
import hashlib
import json
import math
from pathlib import Path
import re
import struct
import sys


def require(ok, message):
    if not ok:
        raise ValueError(message)


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def verify(job, receipt_hash, engines):
    root = Path(job).resolve(strict=True)

    def local(relative, expected=None):
        path = root / relative
        require(path.is_file() and path.resolve() == path and path.is_relative_to(root),
                f"Missing or indirect job file: {relative}")
        if expected is not None:
            require(sha(path) == expected, f"File digest mismatch: {relative}")
        return path

    rec = read(local("receipt.json", receipt_hash))
    require(rec["schema"] == "surface.finish.receipt.v1" and rec["quick"] is False,
            "Use a full Surface finish job")
    require(Path(rec["job"]) == root, "Use the original job folder")
    times = rec["timings"]
    require([x["operation"] for x in times] == ["finish-build", "finish-reopen", "finish-rebuild"]
            and len({x["process"] for x in times}) == 3, "Expected three separate stages")
    cold, build = rec["cold"], rec["build"]
    require(cold["isolated"] and cold["restored"] and cold["meshes"] == cold["objects"] == 0
            and min(cold["preview"]) > 0, "Check append, preview and restoration")
    library = local("package/material.blend", build["sha256"])
    require(Path(rec["library"]) == library, "Wrong library")
    base = read(local("package/textures/manifest.json", build["manifest_sha256"]))
    require(base["schema"] == "surface.finish.maps.v1" and base["changed"] == []
            and all(x == 1 for x in base["gains"].values()), "Expected a default full export")
    maps = base["recipe"]["maps"]
    require(len(maps) == cold["images"] and maps, "Packed image count mismatch")
    expected = set()
    for key, row in maps.items():
        require(re.fullmatch("[a-z0-9_]+", key) and row["path"] == key + ".png",
                "Noncanonical map name")
        expected.add(row["path"])
        local("package/textures/" + row["path"], row["sha256"])
    require(expected == {p.name for p in (root / "package/textures").glob("*.png")},
            "Extra or missing default image")

    key, gain = cold["changed"], cold["gain"]
    delta = read(local("native/edit/manifest.json"))
    require(delta["schema"] == "surface.finish.delta.v1" and delta["changed"] == [key]
            and key in base["gains"] and math.isfinite(gain) and 0 <= gain <= 8 and gain != 1
            and delta["gains"] == {**base["gains"], key: struct.unpack("f", struct.pack("f", gain))[0]},
            "Unexpected gain change on a single-precision socket")
    edited = cold["edit_map"]
    require(edited["path"] == maps[key]["path"] and edited["sha256"] != maps[key]["sha256"],
            "Edited channel did not change")
    require(delta["recipe"] == {**base["recipe"], "maps": {**maps, key: edited}},
            "Unexpected change outside the selected map")
    local("native/edit/" + edited["path"], edited["sha256"])

    def images(stage, rows):
        found = {}
        for row in rows:
            engine, view = row["engine"], row["view"]
            require(engine in ("CYCLES", "BLENDER_EEVEE") and re.fullmatch("[a-z0-9_]+", view),
                    "Invalid view")
            ident = (engine, view)
            require(ident not in found, "Duplicate view")
            path = local(f"{stage}/{engine.lower()}_{view}.png", row["sha256"])
            require(path == Path(row["path"]), "View path mismatch")
            found[ident] = (path, row)
        return found

    original = images("native", cold["views"])
    rebuilt = images("maps", rec["rebuild"]["views"])
    pairs = rec["rebuild"]["pairs"]
    tested = {e for e, _ in original}
    require(tested >= set(engines), "Requested renderer missing")
    required = {"sphere", "relight", "sphere_near", "sphere_far", "repeat", "offset",
                "offset_u", "offset_v", "grazing", "tile_cross", "seam", "factory",
                "back", "north", "south"}
    if "relief" in base["recipe"]:
        required.update({"flat", "no_displacement", "macro_only"})
    for engine in tested:
        require(required <= {v for e, v in rebuilt if e == engine}, f"Incomplete views: {engine}")
        require(original[engine, "edit"][1]["sha256"] != original[engine, "sphere"][1]["sha256"],
                f"Look for an observable material change in {engine}")
    require(set(rebuilt) == {i for i in original if i[1] not in {"edit", "direction_a", "direction_b"}},
            "Original and rebuild views differ")
    require(len(pairs) == len(rebuilt) and {(p["engine"], p["view"]) for p in pairs} == set(rebuilt),
            "Pair coverage mismatch")
    for pair in pairs:
        ident = (pair["engine"], pair["view"])
        left, right = original[ident], rebuilt[ident]
        require((Path(pair["source"]), Path(pair["rebuilt"])) == (left[0], right[0]),
                "Wrong paired files")
        for field in ("size", "eye", "at", "samples", "filter_width"):
            require(left[1][field] == right[1][field], f"Different {field} at {ident}")
    return dict(material_sha256=build["sha256"], images=len(maps), gain={key: gain},
                pairs=len(pairs), engines=sorted(tested), files_consistent=True,
                visual_acceptance="not_assessed", edited_full_export="not_assessed")


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("job", type=Path)
    cli.add_argument("--receipt-sha256", required=True)
    cli.add_argument("--engine", action="append", choices=["CYCLES", "BLENDER_EEVEE"])
    args = cli.parse_args()
    try:
        result = verify(args.job, args.receipt_sha256, args.engine or ["CYCLES", "BLENDER_EEVEE"])
    except (KeyError, ValueError, OSError, TypeError, AttributeError, RuntimeError) as exc:
        print(f"Check failed: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
