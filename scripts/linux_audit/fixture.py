# SPDX-License-Identifier: GPL-3.0-or-later
"""Developer fixture, run only by smoke.py inside a fresh Blender process."""
import struct
import sys
import zlib
from pathlib import Path

import bpy
from bl_ext.user_default.surface_workflow import host
from bl_ext.user_default.surface_workflow.host._inspect import ROUTES


def chunk(kind, data):
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))


def image(path, bits, channel):
    width = height = 4
    value = bytes([channel, 0]) if bits == 16 else bytes([channel])
    row = bytes(1) + value * 3 * width
    raw = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, bits, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(row * height)) + chunk(b"IEND", b""))
    path.write_bytes(raw)


def main(folder):
    rows, paths = [], {}
    for i, (key, routes) in enumerate(ROUTES.items()):
        bits = 16 if key == "pH" else 8
        path = folder / (key + ".png")
        image(path, bits, 64 + i * 11)
        paths[key] = path
        rows.append(dict(id=key, routes=routes, bits=bits,
                         role="sRGB" if key in ("pC", "sC") else "Non-Color"))
    recipe = dict(sampling=dict(uv="UVMap", size_px=[4, 4], tile=1001, filter="linear", extension="extend"),
                  normal=dict(basis_uv="UVMap", green="+Y", space="tangent"),
                  height=dict(zero=0.5, metres_per_unit=0.0004, mode="bump_once"), images=rows)
    mat = host.build_material("Linux audit 材质", recipe, paths, "linux-audit-fixture", 0.6)
    bpy.context.active_object.data.materials.append(mat)
    bpy.ops.wm.save_as_mainfile(filepath=str(folder / "good.blend"))
    mat["surface_edit"].clear()
    bpy.ops.wm.save_as_mainfile(filepath=str(folder / "damaged.blend"))


main(Path(sys.argv[sys.argv.index("--") + 1]))
