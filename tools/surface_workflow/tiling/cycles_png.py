"""Encode scene-linear bake buffers without applying a display look or dithering."""
import struct
import zlib

import numpy as np

from ..jobs import require
from .contract import NORMALS


def _chunk(stream, tag, data):
    stream.write(struct.pack(">I", len(data)))
    stream.write(tag)
    stream.write(data)
    stream.write(struct.pack(">I", zlib.crc32(data, zlib.crc32(tag))))


def write_png(path, key, rgba):
    """RGB16 for color/normal. Scalar maps contain one linear 16-bit component."""
    height, width, _ = rgba.shape
    rgb = rgba[..., :3]
    color = key == "base_color"
    scalar = not color and key not in NORMALS
    lo, hi = float(rgb.min()), float(rgb.max())
    # Blender's factory sRGB decode can place white just above 1.
    # Cycles tangent-space normalization can overshoot by < 1 PNG16 code.
    epsilon = 1 / 65535 if key in NORMALS else 1e-6
    require(lo >= -epsilon and hi <= (1.00003 if color else 1 + epsilon),
            f"BAKE_RANGE {key} [{lo}, {hi}]")
    with path.open("xb") as stream:
        stream.write(b"\x89PNG\r\n\x1a\n")
        _chunk(stream, b"IHDR", struct.pack(">IIBBBBB", width, height, 16,
                                            0 if scalar else 2, 0, 0, 0))
        if color:
            _chunk(stream, b"sRGB", b"\0")
        compressor = zlib.compressobj(4)
        # Blender rows start at the bottom. Bound conversion memory for 4K.
        for y in range(0, height, 64):
            block = rgb[::-1][y:y+64]
            if scalar:
                require(np.max(np.ptp(block, axis=2)) <= 1e-6, "NON_SCALAR " + key)
                block = block[..., :1]
            data = np.clip(block, 0, 1)
            if color:
                data = np.where(data <= 0.0031308, 12.92*data, 1.055*data**(1/2.4)-0.055)
            samples = np.rint(data * 65535).astype(">u2")
            rows = np.empty((len(block), width*samples.shape[2]*2+1), dtype=np.uint8)
            rows[:, 0] = 0
            rows[:, 1:] = samples.view(np.uint8).reshape(len(block), -1)
            payload = compressor.compress(rows)
            if payload:
                _chunk(stream, b"IDAT", payload)
        _chunk(stream, b"IDAT", compressor.flush())
        _chunk(stream, b"IEND", b"")
    return dict(bits=16, components=1 if scalar else 3, linear_range=[lo, hi],
                colorspace="sRGB" if color else "Non-Color")
