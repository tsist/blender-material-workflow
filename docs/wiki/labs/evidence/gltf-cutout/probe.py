"""Validate the pinned Khronos alpha sample; emulate only a simple box mip."""
import argparse
import copy
from fractions import Fraction
import hashlib
import io
import json
from pathlib import Path
import struct

EXPECTED_SHA = "37c3577d143071b42dd46e9d942b157837eb25c6340112171d7faecaa987b14e"
CASES = {
    "MatOpaque": ("OPAQUE", None),
    "MatBlend": ("BLEND", None),
    "MatCutoff25": ("MASK", 0.25),
    "MatCutoffDefault": ("MASK", 0.5),
    "MatCutoff75": ("MASK", 0.75),
}


def parse_glb(data):
    magic, version, size = struct.unpack_from("<4sII", data)
    assert (magic, version, size) == (b"glTF", 2, len(data))
    json_size, kind = struct.unpack_from("<I4s", data, 12)
    assert kind == b"JSON"
    end = 20 + json_size
    bin_size, bin_kind = struct.unpack_from("<I4s", data, end)
    assert bin_kind == b"BIN\x00" and end + 8 + bin_size == size
    return json.loads(data[20:end]), data[end + 8:]


def material_rows(doc):
    rows = {}
    for material in doc["materials"]:
        name = material["name"]
        if name not in CASES:
            continue
        assert name not in rows
        mode = material.get("alphaMode", "OPAQUE")
        cutoff = material.get("alphaCutoff", 0.5) if mode == "MASK" else None
        pbr = material["pbrMetallicRoughness"]
        texture = pbr["baseColorTexture"]
        index = texture["index"]
        image = doc["textures"][index]["source"]
        rows[name] = dict(mode=mode, cutoff=cutoff,
                          cutoff_explicit="alphaCutoff" in material,
                          texture=index, image=image,
                          uv=texture.get("texCoord", 0),
                          factor_alpha=pbr.get("baseColorFactor", [1] * 4)[3])
    assert set(rows) == set(CASES)
    return rows


def check_ab(rows):
    anchor = rows["MatOpaque"]
    faults = {}
    for name, (mode, cutoff) in CASES.items():
        row = rows[name]
        bad = [key for key, value in (("mode", mode), ("cutoff", cutoff))
               if row[key] != value]
        bad += [key for key in ("texture", "image", "uv") if row[key] != anchor[key]]
        if row["factor_alpha"] != 1:
            bad.append("factor_alpha")
        if bad:
            faults[name] = bad
    return faults


def main():
    from PIL import Image, ImageDraw

    parser = argparse.ArgumentParser()
    parser.add_argument("glb", type=Path)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    raw = args.glb.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    assert digest == EXPECTED_SHA, "Unexpected upstream fixture bytes"
    doc, binary = parse_glb(raw)
    rows = material_rows(doc)
    assert not check_ab(rows)
    assert not rows["MatCutoffDefault"]["cutoff_explicit"]
    image = doc["images"][rows["MatOpaque"]["image"]]
    assert image["mimeType"] == "image/png"
    bv = doc["bufferViews"][image["bufferView"]]
    assert bv["buffer"] == 0
    begin = bv.get("byteOffset", 0)
    embedded = binary[begin:begin + bv["byteLength"]]
    assert len(embedded) == bv["byteLength"]
    with Image.open(io.BytesIO(embedded)) as decoded:
        assert "A" in decoded.getbands()
        width, height = decoded.size
        min_alpha, max_alpha = decoded.getchannel("A").getextrema()
        assert min_alpha < 128 <= max_alpha

    negatives = {}
    for label, name, field, value in [
        ("cutoff_omitted", "MatCutoff75", "alphaCutoff", None),
        ("factor_halved", "MatCutoff25", "baseColorFactor", [1, 1, 1, 0.5]),
        ("wrong_uv", "MatCutoffDefault", "texCoord", 1),
    ]:
        trial = copy.deepcopy(doc)
        mat = next(m for m in trial["materials"] if m["name"] == name)
        if field == "alphaCutoff":
            mat.pop(field)
        elif field == "baseColorFactor":
            mat["pbrMetallicRoughness"][field] = value
        else:
            mat["pbrMetallicRoughness"]["baseColorTexture"][field] = value
        negatives[label] = check_ab(material_rows(trial))
    assert negatives == {
        "cutoff_omitted": {"MatCutoff75": ["cutoff"]},
        "factor_halved": {"MatCutoff25": ["factor_alpha"]},
        "wrong_uv": {"MatCutoffDefault": ["uv"]},
    }

    alpha = [32, 96, 160, 224]
    thresholds = [Fraction(1, 4), Fraction(1, 2), Fraction(3, 4)]
    flags = [[Fraction(byte, 255) >= t for byte in alpha] for t in thresholds]
    assert [sum(row) for row in flags] == [3, 2, 1]
    assert Fraction(1, 2) >= thresholds[1]
    near = [1, 0, 0, 0]
    mip = Fraction(sum(near), len(near))
    assert mip == Fraction(1, 4) and mip < thresholds[1]

    args.out.mkdir(parents=True, exist_ok=True)
    report = dict(fixture_sha256=digest, materials=rows, intentional_failures=negatives,
                  image=dict(width=width, height=height, alpha_extrema=[min_alpha, max_alpha],
                             sha256=hashlib.sha256(embedded).hexdigest()),
                  alpha_sentinels=alpha, visible=flags, box_mip=str(mip),
                  scope="GLB payload and CPU arithmetic; no renderer or Blender export")
    (args.out / "results.json").write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    panel = Image.new("RGB", (430, 182), "#191c23")
    draw = ImageDraw.Draw(panel)
    draw.text((14, 10), "GLTF MASK | CPU diagnostic (not a render)", fill="white")
    for col, byte in enumerate(alpha):
        draw.text((130 + 66 * col, 37), str(byte), fill="white")
    for row, threshold in enumerate(thresholds):
        y = 54 + 29 * row
        draw.text((15, y + 5), f"Cutoff {float(threshold):.2f}", fill="white")
        for col, visible in enumerate(flags[row]):
            x = 113 + 66 * col
            draw.rectangle((x, y, x + 52, y + 20), fill="#66d1a1" if visible else "#3a414e")
    draw.text((14, 151), "Box mip: [1,0,0,0] -> 0.25 -> hidden at 0.50", fill="white")
    panel.save(args.out / "cutout-panel.png")
    print("PASS: pinned GLB; 3 targeted negatives; 3/2/1 bands")


if __name__ == "__main__":
    main()
