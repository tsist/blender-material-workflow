"""A tile's low-frequency surface and its tangent-space residual, in physical units.

All arrays use Blender's bottom-up convention. The residual is expressed in the
frame of the displaced sheet. The full normal is retained for game export.
"""
from math import ceil
import numpy as np

from ..jobs import require
from .cycles_png import write_png


def filter_periodic(height, sigma):
    """Separable wrapped Gaussian. Working memory is bounded on large tiles."""
    weights = np.exp(-.5*(np.arange(ceil(3*sigma)+1, dtype=np.float32)/sigma)**2)
    weights /= 2*weights.sum()-1
    src = np.ascontiguousarray(height, dtype=np.float32)
    for axis in (1, 0):
        dest = np.empty_like(src)
        for y in range(0, len(src), 96):
            rows = slice(y, y+96)
            block = dest[rows]
            np.multiply(src[rows], weights[0], out=block)
            iy = np.arange(y, y+len(block))
            for i, w in enumerate(weights[1:], 1):
                if axis:
                    both = np.roll(src[rows], i, axis) + np.roll(src[rows], -i, axis)
                else:
                    both = src[(iy+i) % len(src)] + src[(iy-i) % len(src)]
                block += w * both
        src = dest
    return src


def residual_normal(low, full, size_m, scale_m):
    """Rotate +Y full normals into the post-displacement UV frame."""
    h, w = low.shape
    require(full.shape == (h, w, 3), "normal and height dimensions differ")
    result = np.empty((h, w, 3), dtype=np.float32)
    folded = 0
    for y in range(0, h, 96):
        dst = result[y:y+96]
        z = low[y:y+96]
        iy = np.arange(y, y + len(z))
        du = (np.roll(z, -1, axis=1) - np.roll(z, 1, axis=1)) * (scale_m*w/(2*size_m[0]))
        dv = (low[(iy+1) % h] - low[(iy-1) % h]) * (scale_m*h/(2*size_m[1]))
        tangent = np.stack((np.ones_like(z), np.zeros_like(z), du), axis=-1)
        tangent /= np.sqrt(1 + du**2)[..., None]
        normal = np.stack((-du, -dv, np.ones_like(z)), axis=-1)
        normal /= np.sqrt(1 + du**2 + dv**2)[..., None]
        bitangent = np.cross(normal, tangent)
        vec = full[y:y+96]*2 - 1
        for i, base in enumerate((tangent, bitangent, normal)):
            dst[..., i] = np.einsum("ijk,ijk->ij", vec, base)
        folded += int(np.count_nonzero(dst[..., 2] < 0))
        np.maximum(dst[..., 2], .001, out=dst[..., 2])
        dst /= np.linalg.norm(dst, axis=2, keepdims=True)
        dst *= .5
        dst += .5
    return result, folded


def reconstruction_stats(low, full, detail, size_m, scale_m):
    """Independently compose raw fields at texel pitch, before artist gain.

    This is an advisory test on an ideal planar UV frame. It neither assumes
    perfect subdivision nor models a renderer's filtered normal sampling.
    """
    h,w = low.shape
    require(full.shape == detail.shape == (h,w,3), "relief signal dimensions differ")
    # Keep a single float32 per texel (128 MiB at the 32 Mi-texel limit).
    # A 0.01° histogram rounds the bulk of valid RGB16 errors to zero.
    angles = np.empty(h*w, dtype=np.float32)
    total,invalid,over3,over10 = 0.,0,0,0
    worst = -1.
    where = None
    for row in range(0,h,48):
        z=low[row:row+48]
        iy=np.arange(row,row+len(z))
        sx=(np.roll(z,-1,axis=1)-np.roll(z,1,axis=1))*(scale_m*w/(2*size_m[0]))
        sy=(low[(iy+1)%h]-low[(iy-1)%h])*(scale_m*h/(2*size_m[1]))
        # T=(1,0,sx)/t, B=(-sx*sy,1+sx^2,sy)/(t*n), N=(-sx,-sy,1)/n
        t=np.sqrt(1+sx*sx)
        n=np.sqrt(1+sx*sx+sy*sy)
        u,v,b=np.moveaxis(detail[row:row+48]*2-1,-1,0)
        actual=np.stack((u/t-v*sx*sy/(t*n)-b*sx/n,
                         v*t/n-b*sy/n, u*sx/t+v*sy/(t*n)+b/n),axis=2)
        ref=full[row:row+48]*2-1
        dot=np.einsum("ijk,ijk->ij",actual,ref)
        cross=np.linalg.norm(np.cross(actual,ref),axis=2)
        degrees=np.degrees(np.arctan2(cross,dot))
        bad=((dot==0)&(cross==0)) | ~np.isfinite(degrees)
        invalid+=int(bad.sum())
        degrees[bad]=180.
        over3+=int((degrees>3).sum())
        over10+=int((degrees>10).sum())
        total+=float(degrees.sum(dtype=np.float64))
        angles[row*w:(row+len(z))*w] = degrees.ravel()
        if float(degrees.max())>worst:
            y,x=np.unravel_index(degrees.argmax(),degrees.shape)
            worst,where=float(degrees[y,x]),[int(x),int(row+y)]
    ranks = {f"p{p}": (h*w*p+99)//100-1 for p in (50,95,99)}
    angles.partition(list(ranks.values()))
    return dict(metric="degrees, raw maps at unit strength, planar +Y tangent frame",
                samples=h*w,invalid=invalid,mean=total/(h*w),max=worst,
                worst_xy_from_bottom=where,over_3=over3,over_10=over10,
                percentile_method="nearest_rank_float32",
                **{key:float(angles[i]) for key,i in ranks.items()})


def split_maps(folder, request):
    """Run inside the offline Blender host after projecting or importing PNGs."""
    import bpy

    def samples(key):
        img = bpy.data.images.load(str(folder/(key+".png")), check_existing=False)
        try:
            img.colorspace_settings.name = "Non-Color"
            pixels = np.empty((img.size[1], img.size[0], 4), dtype=np.float32)
            img.pixels.foreach_get(pixels.reshape(-1))
            require(np.isfinite(pixels).all(), "nonfinite map " + key)
            return pixels
        finally:
            bpy.data.images.remove(img)

    spec = request["relief"]
    sigma = spec["split_sigma_px"]
    height = samples("height")[..., 0].copy()
    low = filter_periodic(height, sigma)
    del height
    write_png(folder/"displacement.png", "displacement", np.broadcast_to(low[...,None], (*low.shape,3)))
    quantized = np.rint(low*65535)/65535
    detail, folded = residual_normal(quantized, samples("normal")[..., :3], request["size_m"], spec["scale_m"])
    write_png(folder/"detail_normal.png", "detail_normal", detail)
    return dict(method="wrapped_gaussian_tangent_frame", sigma_px=sigma, clipped_backfaces=folded,
                pixels=int(low.size), displacement_m=[float((v-spec["zero"])*spec["scale_m"])
                                                      for v in (low.min(), low.max())])
