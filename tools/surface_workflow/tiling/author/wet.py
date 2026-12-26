"""Bounded wet finish for a registered dry height field, in bottom-up UV order.

Only use check_scale on complete +Y normals made from that exact height band.
The local film is an appearance model, not a conserved water simulation.
"""
from math import ceil, isfinite, sqrt
from pathlib import Path

import numpy as np

from ...jobs import require
from ..contract import number
from ..cycles_png import write_png
from ..relief import filter_periodic, reconstruction_stats, residual_normal


_AXES = ((1, 0), (0, 1), (1, 1), (1, -1))
_ROW_BLOCK = 64


def radii(settings):
    """Maximum wrapped offsets per axis, including diagonals, in output texels."""
    require(type(settings) is dict and set(settings) == {"film_m", "radius_px", "sigma_px"},
            "expected film_m, radius_px, sigma_px")
    r = settings["radius_px"]
    require(type(r) is int and 1 <= r <= 12 and number(settings["sigma_px"], .5, 4)
            and number(settings["film_m"], 0, .001), "wet film settings out of range")
    f = r if settings["film_m"] else 0
    # Gaussian is truncated at 3 sigma on each axis. Normal evaluation reads
    # the two adjacent samples, including when evaluating the displaced frame.
    low = f + ceil(3 * settings["sigma_px"])
    return dict(base_color=f, roughness=f, metallic=0, coat_weight=f, coat_roughness=f,
                ao=f + r, height=f, normal=f + 1, displacement=low, detail_normal=low + 1)


def _span(size_m, height):
    require(isinstance(size_m, (list, tuple)) and len(size_m) == 2 and
            all(number(v, 1e-5, 1e4) for v in size_m), "invalid wet tile size_m")
    require(type(height) is dict and set(height) == {"scale_m", "zero"}
            and number(height["scale_m"], 1e-9, 1e3) and number(height["zero"], 0, 1),
            "invalid wet height calibration")
    return height["scale_m"]


def _check_plane(key, a, shape, height=None):
    require(isinstance(a, np.ndarray) and a.dtype.kind == "f" and a.shape == shape,
            "invalid wet input " + key)
    # Factory sRGB decoding of white can be a few ULPs over one.
    if float(a.min()) >= 0 and float(a.max()) <= (1.00003 if key == "base_color" else 1.):
        return
    if key == "height":
        bad = ~np.isfinite(a) | (a < 0) | (a > 1)
        y, x = np.unravel_index(int(bad.argmax()), a.shape)
        metres = (float(a[y, x]) - height["zero"]) * height["scale_m"]
        require(False, f"invalid dry height at xy_from_bottom=({x},{y}): {metres:.9g} m")
    require(False, "nonfinite or out-of-range wet input " + key)


def _grid(z, height):
    require(isinstance(z, np.ndarray) and z.ndim == 2 and 1 <= min(z.shape)
            and max(z.shape) <= 8192 and z.size <= 8192*4096, "invalid wet tile dimensions")
    _check_plane("height", z, z.shape, height)
    return z.shape


def _rows(h):
    for start in range(0, h, _ROW_BLOCK):
        yield slice(start, min(start + _ROW_BLOCK, h))


def _vertical(z, rows, offset):
    return z[(np.arange(rows.start, rows.stop) + offset) % len(z)]


def _sample(z, rows, dx, dy):
    block = _vertical(z, rows, dy) if dy else z[rows]
    return np.roll(block, -dx, axis=1) if dx else block


def _film(z, size_m, scale, settings):
    """Average opposing rises, in metres, weighted by inverse distance.

    Equal and opposite slopes cancel on a planar incline. A thin residual
    film on flats grows in hollows and vanishes on convex ridges.
    """
    h, w = z.shape
    cap = settings["film_m"]
    depth = np.zeros_like(z, dtype=np.float32)
    if not cap:
        return depth
    taps = []
    for dx, dy in _AXES:
        pitch = sqrt((dx * size_m[0] / w)**2 + (dy * size_m[1] / h)**2)
        for k in range(1, settings["radius_px"] + 1):
            taps.append((k * dx, k * dy, 1. / (k * pitch)))
    gain = .5 * scale / sum(weight for _, _, weight in taps)
    for rows in _rows(h):
        bowl = depth[rows]
        for dx, dy, weight in taps:
            rise = _sample(z, rows, dx, dy) - z[rows]
            rise += _sample(z, rows, -dx, -dy) - z[rows]
            bowl += rise * (weight * gain)
        np.clip(.06 * cap + .85 * bowl, 0, cap, out=bowl)
    return depth


def _visibility(z, size_m, scale, radius):
    """Four opposing horizon pairs, corrected for a tilted local plane.

    Cosine-weighted visibility of the open angle in each vertical section.
    Output is a separate auxiliary map, never multiplied into albedo.
    """
    h, w = z.shape
    ao = np.zeros_like(z, dtype=np.float32)
    for rows in _rows(h):
        for dx, dy in _AXES:
            pitch = sqrt((dx * size_m[0] / w)**2 + (dy * size_m[1] / h)**2)
            horizons = []
            for sign in (1, -1):
                peak = np.full_like(z[rows], -np.inf)
                for k in range(1, radius + 1):
                    other = _sample(z, rows, sign * k * dx, sign * k * dy)
                    np.maximum(peak, (other - z[rows]) * (scale / (k * pitch)), out=peak)
                horizons.append(np.arctan(peak))
            angle = .5 * np.maximum(horizons[0] + horizons[1], 0.)
            ao[rows] += .25 * np.cos(angle)**2
    return ao


def _quantize(a):
    """In-place round trip to samples represented by cycles_png.write_png."""
    np.multiply(a, 65535., out=a)
    np.rint(a, out=a)
    a /= 65535.
    return a


def _full_normal(z, size_m, scale):
    h, w = z.shape
    normal = np.empty((h, w, 3), dtype=np.float32)
    for rows in _rows(h):
        v = normal[rows]
        v[..., 0] = (np.roll(z[rows], 1, 1) - np.roll(z[rows], -1, 1)) * (scale*w/(2*size_m[0]))
        v[..., 1] = (_vertical(z, rows, -1) - _vertical(z, rows, 1)) * (scale*h/(2*size_m[1]))
        v[..., 2] = 1.
        v *= (.5 / np.linalg.norm(v, axis=2))[..., None]
        v += .5
    return _quantize(normal)


def check_scale(height_normalized, full_normal_encoded, size_m, height, anchor=None):
    """Compare co-sampled RGBA-free RGB16 +Y normals to exact height gradients.

    Optional independent anchor = {xy_from_bottom: [x,y], z_m, tolerance_m}.
    The zero plane cannot be inferred from any gradient. Flat directions have
    no meaningful polarity or slope ratio. Never call on residual/art normals.
    """
    scale = _span(size_m, height)
    z = height_normalized
    h, w = _grid(z, height)
    _check_plane("normal", full_normal_encoded, (h, w, 3))
    zero = "unknown"
    offset = None
    if anchor is not None:
        require(type(anchor) is dict and set(anchor) == {"xy_from_bottom", "z_m", "tolerance_m"},
                "invalid scale anchor")
        xy = anchor["xy_from_bottom"]
        require(type(xy) in (list, tuple) and len(xy) == 2 and
                all(type(v) is int and 0 <= v < n for v, n in zip(xy, (w, h))) and
                all(type(v) in (float, int) and isfinite(v)
                    for v in (anchor["z_m"], anchor["tolerance_m"])) and anchor["tolerance_m"] >= 0,
                "invalid scale anchor coordinates or values")
        offset = (float(z[xy[1], xy[0]]) - height["zero"]) * scale - anchor["z_m"]
        zero = "match" if abs(offset) <= anchor["tolerance_m"] else "mismatch"

    # Independent double-precision stencil and an absolute decoded-vector
    # bound. Avoid relying solely on the correlation of two unit vectors.
    sums = np.zeros((2, 3), dtype=np.float64)
    invalid = mismatch = 0
    for rows in _rows(h):
        block = np.pad(z[rows].astype(np.float64), ((0, 0), (1, 1)), mode="wrap")
        dx = (block[:, 2:] - block[:, :-2]) / (2 * size_m[0] / (scale*w))
        v = z[np.arange(rows.start - 1, rows.stop + 1) % h].astype(np.float64)
        dy = (v[2:] - v[:-2]) / (2 * size_m[1] / (scale*h))
        expected = np.stack((-dx, -dy, np.ones_like(dx)), axis=2)
        expected /= np.linalg.norm(expected, axis=2)[..., None]
        got = full_normal_encoded[rows].astype(np.float64) * 2 - 1
        mismatch += int(np.count_nonzero(np.max(np.abs(expected - got), axis=2) > 4/65535))
        good = got[..., 2] > 0.
        invalid += int(np.count_nonzero(~good))
        for i, direction in enumerate((dx, dy)):
            a = direction[good]
            b = -got[..., i][good] / got[..., 2][good]
            sums[i] += [(a*a).sum(), (b*b).sum(), (a*b).sum()]

    def stats(terms):
        n = max(z.size - invalid, 1)
        aa, bb, ab = map(float, terms)
        meaningful = min(aa, bb) > n * (4/65535)**2
        return dict(height_rms=sqrt(aa/n), normal_rms=sqrt(bb/n),
                    direction_cosine=ab/sqrt(aa*bb) if meaningful else None,
                    slope_ratio=sqrt(aa/bb) if meaningful else None)

    return dict(x=stats(sums[0]), y=stats(sums[1]), invalid=invalid, mismatched=mismatch,
                zero=zero, anchor_error_m=offset, samples=int(z.size),
                consistent=not (invalid or mismatch or zero == "mismatch"))


def solve(inputs, size_m, height, settings, out_dir):
    """Resolve all output maps from a fresh composite without modifying inputs."""
    support = radii(settings)
    scale = _span(size_m, height)
    require(type(inputs) is dict and set(inputs) == {"base_color", "height", "roughness", "metallic"},
            "wet finish needs four dry signals")
    h, w = _grid(inputs["height"], height)
    for key in ("base_color", "roughness", "metallic"):
        _check_plane(key, inputs[key], (h, w, 3) if key == "base_color" else (h, w))
    out = Path(out_dir)
    require(out.is_dir() and not any(out.iterdir()), "wet finish needs an empty output folder")

    def save(key, data):
        # The encoder views an interleaved channel axis as bytes. A flipped
        # plane or a strided RGB view of a Blender RGBA buffer may not have it.
        data = np.ascontiguousarray(data)
        if data.ndim == 2:
            data = np.broadcast_to(data[..., None], (h, w, 3))
        write_png(out / (key + ".png"), key, data)

    def span(a):
        return [(float(fn(a)) - height["zero"]) * scale for fn in (np.min, np.max)]

    raw = np.asarray(inputs["height"], dtype=np.float32)
    depth = _film(raw, size_m, scale, settings)
    # Check available headroom before float32 addition and code quantization.
    # A positive film can round back to 1.0 on an already saturated texel.
    for rows in _rows(h):
        over = depth[rows] > (1. - inputs["height"][rows].astype(np.float64)) * scale
        if over.any():
            y, x = np.unravel_index(int(over.argmax()), over.shape)
            y += rows.start
            peak = (float(inputs["height"][y, x]) - height["zero"]) * scale + float(depth[y, x])
            require(False, f"wet height overflow at xy_from_bottom=({x},{y}): "
                           f"{peak:.12g} m exceeds {(1-height['zero'])*scale:.12g} m")
    z = raw + depth / scale
    _quantize(z)
    full = _full_normal(z, size_m, scale)
    slope = check_scale(z, full, size_m, height)
    require(slope["consistent"], "full normal inconsistent with encoded wet height")

    # Clear dielectric film leaves metal identity alone. Only porous regions
    # darken appreciably. 80 micrometres is the half-coverage optical scale.
    water = depth / (depth + 8e-5)
    film_range = [float(depth.min()), float(depth.max())]
    del depth
    metal = inputs["metallic"]
    save("metallic", metal)
    save("base_color", inputs["base_color"] * (1 - .28 * water * (1 - metal))[..., None])
    save("roughness", inputs["roughness"] * (1 - .18 * water))
    save("coat_weight", water)
    save("coat_roughness", .26 - .21 * water)
    del water
    save("height", z)
    save("normal", full)
    save("ao", _visibility(z, size_m, scale, settings["radius_px"]))

    low = _quantize(filter_periodic(z, settings["sigma_px"]))
    save("displacement", low)
    fine, folded = residual_normal(low, full, size_m, scale)
    _quantize(fine)
    save("detail_normal", fine)
    recomposed = reconstruction_stats(low, full, fine, size_m, scale)
    return dict(height_m=span(z), displacement_m=span(low), film_m=film_range,
                pixels=int(z.size), radii=support, scale_check=slope,
                clipped_backfaces=folded, reconstruction=recomposed)
