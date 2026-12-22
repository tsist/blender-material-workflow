"""Advisory repeat checks on linear, bottom-up RGB samples, before filtering.

The two texel centres either side of a repeat are one step apart. Compare
that step with real steps just inside the texture, never with exact equality.
"""
import numpy as np
from .contract import NORMALS


_DEPTH = 8
_LENGTH_ERROR = 0.1


def _validate(pixels, normal):
    if (not isinstance(pixels, np.ndarray) or pixels.ndim != 3 or
            pixels.shape[2] != 3 or not pixels.size or pixels.dtype.kind != "f"):
        raise ValueError("expected a nonempty floating-point H x W x 3 array")
    # Limit temporary allocations even for a noncontiguous 4K RGB view of RGBA.
    low, high, off, zero, back = 2., 0., 0, 0, 0
    for start in range(0, len(pixels), 64):
        block = pixels[start:start + 64]
        if not (block.min() >= 0 and block.max() <= 1):
            raise ValueError("expected finite linear RGB samples in [0, 1]")
        if normal:
            vectors = block.astype(np.float64) * 2 - 1
            length = np.sqrt(np.einsum("...i,...i->...", vectors, vectors))
            low = min(low, float(length.min()))
            high = max(high, float(length.max()))
            off += int(np.count_nonzero(abs(length - 1) > _LENGTH_ERROR))
            zero += int(np.count_nonzero(length == 0))
            # Allow a byte's rounding around the tangent plane.
            back += int(np.count_nonzero(vectors[...,2] < -1.01/255))
    if normal:
        return dict(min=low, max=high, tolerance=_LENGTH_ERROR, outside_tolerance=off,
                    zero_vectors=zero, backfacing=back, samples=pixels.shape[0] * pixels.shape[1])


def _distance(a, b, normal):
    if not normal:
        return np.max(abs(a - b), axis=-1)
    left, right = a * 2 - 1, b * 2 - 1
    dot = np.sum(left * right, axis=-1)
    scale = np.linalg.norm(left, axis=-1) * np.linalg.norm(right, axis=-1)
    cosine = np.divide(dot, scale, out=np.full_like(dot, np.nan), where=scale > 0)
    return np.degrees(np.arccos(np.clip(cosine, -1., 1.)))


def _stats(values):
    valid = values[np.isfinite(values)]
    if not valid.size:
        return dict(samples=0, mean=None, p95=None, peak=None)
    return dict(samples=int(valid.size), mean=float(valid.mean()),
                p95=float(np.percentile(valid, 95)), peak=float(valid.max()))


def _edge(rows, normal, limits):
    # Each row traverses the axis being checked. Store only the two end strips.
    depth = min(_DEPTH, rows.shape[1] // 2 - 1)
    first = rows[:, 0].astype(np.float64)
    last = rows[:, -1].astype(np.float64)
    seam = _distance(last, first, normal)
    result = dict(wrap=_stats(seam), undefined=int(np.isnan(seam).sum()),
                  steps_per_side=max(depth, 0), adjacent=None, reasons=[])
    if depth < 1:
        result["reference"] = "too_few_texels"
        return result
    left = rows[:, :depth + 1].astype(np.float64)
    right = rows[:, -depth - 1:].astype(np.float64)
    ref = np.concatenate([_distance(side[:, 1:], side[:, :-1], normal)
                          for side in (left, right)], axis=1)
    adjacent = result["adjacent"] = _stats(ref)
    if not adjacent["samples"] or not result["wrap"]["samples"]:
        result["reference"] = "undefined_vectors"
        return result
    mean_limit = limits["mean_factor"] * adjacent["mean"] + limits["mean_floor"]
    result["mean_limit"] = mean_limit
    if result["wrap"]["mean"] > mean_limit:
        result["reasons"].append("mean_jump")

    if not normal:
        # Random grain can dominate absolute steps. Average *before* taking
        # differences to expose a coherent colour shift shared across rows.
        avg_left, avg_right = left.mean(axis=0), right.mean(axis=0)
        bias = float(_distance(avg_left[0], avg_right[-1], False))
        baseline = float(np.mean([_distance(side[1:], side[:-1], False)
                                  for side in (avg_left, avg_right)]))
        limit = limits["mean_factor"] * baseline + limits["mean_floor"]
        result["bias"] = dict(jump=bias, adjacent=baseline, limit=limit)
        if bias > limit and "mean_jump" not in result["reasons"]:
            result["reasons"].append("coherent_shift")

    # A narrow defect can disappear in a full-edge average. Measure the local
    # background along the seam too. A single corrupted endpoint also spoils
    # one interior difference, so use percentiles instead of the maximum.
    radius = min(4, (len(ref) - 1) // 2)
    windows = np.lib.stride_tricks.sliding_window_view(
        np.pad(ref, ((radius, radius), (0, 0)), mode="wrap"), 2 * radius + 1, axis=0)
    valid = np.isfinite(windows).any(axis=(1, 2)) & np.isfinite(seam)
    if valid.any():
        percentile = np.percentile if np.isfinite(ref).all() else np.nanpercentile
        p95 = percentile(windows[valid], 95, axis=(1, 2), method="lower")
        local_limit = limits["local_factor"] * p95 + limits["local_floor"]
        excess = seam[valid] - local_limit
        index = int(np.argmax(excess))
        count = int(np.count_nonzero(excess > 0))
        result["local"] = dict(checked=int(valid.sum()), outliers=count,
                               worst_index=int(np.flatnonzero(valid)[index]),
                               jump=float(seam[valid][index]), limit=float(local_limit[index]))
        if count:
            result["reasons"].append("local_jump")
    return result


def _corners(pixels, normal, limits):
    # Opposing diagonals meet at the four-tile junction. Compare them with
    # interior diagonals of the same length. Also test the inward step so that
    # four identical damaged corner pixels cannot hide behind equal edges.
    depth = min(_DEPTH, min(pixels.shape[:2]) // 2 - 1)
    if depth < 2:
        return dict(reference="too_few_texels", reasons=[])
    patches = np.stack([pixels[::dy, ::dx][:depth + 1, :depth + 1]
                        for dy, dx in ((1, 1), (1, -1), (-1, 1), (-1, -1))]).astype(np.float64)
    tips = patches[:, 0, 0]
    wrap = _distance(tips[:2], tips[3:1:-1], normal)
    interior = _distance(patches[:, :-1, :-1], patches[:, 1:, 1:], normal)
    inward = interior[:, 0, 0]
    across = _distance(patches[:, 1:, :-1], patches[:, :-1, 1:], normal)
    ref = _stats(np.concatenate([interior.reshape(4, -1)[:, 1:], across.reshape(4, -1)], axis=1))
    result = dict(diagonal=_stats(wrap), inward=_stats(inward), adjacent=ref, reasons=[])
    if ref["samples"]:
        limit = limits["local_factor"] * ref["p95"] + limits["local_floor"]
        result["limit"] = limit
        names = ("bottom_left", "bottom_right", "top_left", "top_right")
        result["inward_outliers"] = [name for name, value in zip(names, inward) if value > limit]
        if (wrap > limit).any():
            result["reasons"].append("diagonal_jump")
        if result["inward_outliers"]:
            result["reasons"].append("inward_jump")
    return result


def analyze(pixels, channel):
    """Return JSON diagnostics. U indices count from the bottom, V from the left.

    Invalid numeric inputs raise ValueError. Non-unit normals flag a review,
    with undefined angles excluded and counted separately. Unflagged textures
    still need visual inspection of repetition, alignment and filtered shading.
    """
    if not isinstance(channel, str) or not channel.strip():
        raise ValueError("expected a channel name")
    normal = channel in NORMALS
    lengths = _validate(pixels, normal)
    thresholds = dict(mean_factor=2.5, mean_floor=2.0 if normal else .015,
                      local_factor=2., local_floor=6.0 if normal else .05)
    result = dict(channel=channel, metric="angle_degrees" if normal else "max_abs_rgb",
                  thresholds=thresholds, u=_edge(pixels, normal, thresholds),
                  v=_edge(pixels.swapaxes(0, 1), normal, thresholds),
                  corners=_corners(pixels, normal, thresholds))
    reasons = [key + "." + reason for key in ("u", "v", "corners")
               for reason in result[key]["reasons"]]
    if normal:
        result["normal_length"] = lengths
        if lengths["outside_tolerance"]:
            reasons.append("normal_length")
        if lengths["backfacing"]:
            reasons.append("normal_backfacing")
    return dict(result, flagged=bool(reasons), reasons=reasons)

def linearize_byte_color(rgb):
    """Blender byte buffers expose sRGB codes. Float buffers are already linear."""
    for start in range(0, len(rgb), 64):
        block = rgb[start:start+64]
        block[:] = np.where(block <= .04045, block/12.92, ((block+.055)/1.055)**2.4)


def band_profiles(rgb, key, *, candidates=False):
    """Low-frequency, axis-aligned modulation. Independent of edge validity."""
    if key in NORMALS or min(rgb.shape[:2]) < 32:
        return {}
    values = rgb[..., 0]
    if key == "base_color":
        values = rgb[..., 0]*.2126 + rgb[..., 1]*.7152 + rgb[..., 2]*.0722
    total = float(values.std(dtype=np.float64))
    if total < .01:
        return {}
    hits = {}
    for axis, direction in (("v", 1), ("u", 0)):
        line = values.mean(axis=direction, dtype=np.float64)
        # Keep at most four waves per repeat. Fine parallel grain is intentional.
        spec = np.fft.rfft(line)
        spec[5:] = 0
        slow = np.fft.irfft(spec, n=len(line))
        share = float(slow.std()/total)
        span = float(np.ptp(slow))
        if share >= (.25 if candidates else .8) and span >= .12:
            hits[axis] = dict(low_index=int(slow.argmin()), high_index=int(slow.argmax()),
                              samples=len(line), span=span, rms_ratio=share,
                              cycles=int(np.argmax(abs(spec[1:5])))+1,
                              check="compare repeat with constant channel under both lights")
    return hits


def triage(reviews, sheets):
    """Group evidence, never infer a common cause or accept a material."""
    groups = {}
    bands, common = {}, {}
    for key, review in reviews.items():
        if review.get("bands"):
            bands[key] = review["bands"]
        for axis, profile in review.get("profiles", {}).items():
            common.setdefault((axis, profile["cycles"]), {})[key] = profile
        for axis in ("u", "v"):
            edge = review[axis]
            for reason in edge["reasons"]:
                index = edge["local"]["worst_index"] if reason == "local_jump" else None
                groups.setdefault((axis, reason, index), []).append(key)
    return dict(origin="bottom-left, zero based. U seam: row; V seam: column",
                joint_bands=[dict(axis=a, cycles=n, profiles=p)
                             for (a,n),p in common.items()
                             if len(p) >= 2 and max(r["rms_ratio"] for r in p.values()) >= .5],
                crops={k:r["crops"] for k,r in reviews.items() if r.get("crops")},
                bands=bands, edges=[dict(axis=a, reason=r, index=i, channels=sorted(keys))
                                    for (a,r,i),keys in groups.items()],
                sheets={k:s["path"] for k,s in sheets.items()}, accepted=False)
