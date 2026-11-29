# SPDX-License-Identifier: GPL-3.0-or-later
"""Minimal host-only glTF scalar fixture; no renderer or plugin imports."""
import argparse
import json
from pathlib import Path

from PIL import Image, ImageDraw

# 2 x 2 synthetic source strip; rows are R=AO, G=roughness, B=metallic.
EXPECTED = [(255, 64, 0), (96, 192, 255), (30, 127, 50), (180, 220, 15)]


def srgb_as_linear_u8(n):
    c = n / 255
    return round(255 * (c / 12.92 if c <= .04045 else ((c + .055) / 1.055) ** 2.4))


def main(output):
    output.mkdir(parents=True, exist_ok=True)
    maps = []
    for channel in zip(*EXPECTED):
        im = Image.new("L", (2, 2))
        im.putdata(channel)
        maps.append(im)
    ao, roughness, metallic = maps
    glossiness = roughness.point(lambda x: 255 - x)
    srgb_wrong = roughness.point(srgb_as_linear_u8)
    cases = {
        "correct": Image.merge("RGB", (ao, roughness, metallic)),
        "swapped_g_b": Image.merge("RGB", (ao, metallic, roughness)),
        "gloss_as_roughness": Image.merge("RGB", (ao, glossiness, metallic)),
        "gamma_applied": Image.merge("RGB", (ao, srgb_wrong, metallic)),
    }
    result = {}
    expected_mismatches = {
        "correct": [0, 0, 0],
        "swapped_g_b": [0, 4, 4],
        "gloss_as_roughness": [0, 4, 0],
        "gamma_applied": [0, 4, 0],
    }
    board = Image.new("RGB", (590, 216), (24, 31, 44))
    draw = ImageDraw.Draw(board)
    draw.text((12, 10), "Packed glTF data texture | PNG decoded channel values (0..255)", fill="white")
    for j, (case, im) in enumerate(cases.items()):
        path = output / (case + ".png")
        im.save(path)
        with Image.open(path) as decoded:
            assert decoded.mode == "RGB" and decoded.size == (2, 2)
            values = [decoded.getpixel((x, y)) for y in range(2) for x in range(2)]
        mismatches = [sum(p[i] != q[i] for p, q in zip(values, EXPECTED)) for i in range(3)]
        assert mismatches == expected_mismatches[case], (case, mismatches)
        if case == "correct":
            assert values == EXPECTED
        result[case] = {"rgb": values, "mismatch_by_channel": mismatches}
        x0 = 12 + j * 144
        draw.text((x0, 35), case.replace("_", " "), fill="white")
        board.paste(im.resize((126, 126), Image.Resampling.NEAREST), (x0, 54))
        draw.text((x0, 190), "Wrong R/G/B: " + "/".join(map(str, mismatches)), fill="white")
    assert glossiness.point(lambda x: 255-x).tobytes() == roughness.tobytes()
    board.save(output / "orm-channel-readback.png")
    (output / "receipt.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    main(parser.parse_args().output)
