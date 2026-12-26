"""Write a prediction of each edit's support BEFORE composing the candidate."""
import struct
import zlib

import numpy as np

from ...jobs import sha, require
from ..cycles_png import _chunk


def _png(path, data):
    h,w=data.shape[:2]
    with path.open("xb") as out:
        out.write(b"\x89PNG\r\n\x1a\n")
        _chunk(out,b"IHDR",struct.pack(">IIBBBBB",w,h,8,0 if data.ndim==2 else 2,0,0,0))
        writer=zlib.compressobj(3)
        for y in range(0,h,64):
            arr=data[y:y+64]
            row=np.zeros((len(arr),1+arr[0].size),np.uint8)
            row[:,1:]=arr.reshape(len(arr),-1)
            chunk=writer.compress(row)
            if chunk:
                _chunk(out,b"IDAT",chunk)
        _chunk(out,b"IDAT",writer.flush())
        _chunk(out,b"IEND",b"")
    return sha(path)


def dilate(mask, radius):
    """Separable bounded max filter on a rectangular torus, L-infinity distance."""
    result=mask
    for axis in (0,1):
        remaining=radius
        covered=0
        while remaining:
            step=min(remaining,2*covered+1)
            result=result | np.roll(result,step,axis) | np.roll(result,-step,axis)
            covered+=step
            remaining-=step
    return result


def visible(spec, layer, radii, read_mask):
    """Compute visible support for each signal group before any local filters."""
    layers = spec["layers"]
    above = [item for item in layers[layers.index(layer)+1:]
             if item["kind"]=="cover" and item["enabled"]]
    by_cover={}
    for key in sorted(radii):
        # Wet covers always replace the four dry inputs as a unit.
        overlap=tuple(i for i,item in enumerate(above) if "wet" in spec or key in item["maps"])
        by_cover.setdefault(overlap,[]).append(key)
    target=read_mask(layer)
    require(target.any() and not target.all(),"missing target or no protected area")
    union=np.zeros_like(target)
    groups=[]
    for covering,keys in by_cover.items():
        remain=target.copy()
        for i in covering:
            remain &= ~read_mask(above[i])
        if remain.any():
            groups.append((keys,remain))
            union |= remain
    require(groups, "part completely hidden by higher layers")
    return groups,union


def influence(root, groups, radii):
    allowed={}
    for i,(keys,binary) in enumerate(groups):
        for px in sorted({radii[k] for k in keys}):
            area=dilate(binary,px)
            pixels=int(area.sum())
            require(0<pixels<area.size,"edit would cover the entire period; use a full rebuild")
            path=root/("allow-%d-%d.png"%(i,px))
            item=dict(radius_px=px, pixels=pixels, name=path.name,
                      sha256=_png(path,area.astype(np.uint8)*255))
            allowed.update((k,item) for k in keys if radii[k]==px)
    return allowed


def thumbnail(root, rgb, mask):
    """Conservative mask downsampling. Right-hand 3x3 makes cross-edge continuity visible."""
    h,w=mask.shape
    factor=max(1,(w+767)//768,(h+639)//640)
    high=np.maximum.reduceat(np.maximum.reduceat(mask,np.arange(0,h,factor),axis=0),
                             np.arange(0,w,factor),axis=1)
    color=np.clip(rgb[::factor,::factor],0,1)
    color=np.where(color<=.0031308,12.92*color,1.055*color**(1/2.4)-.055)
    color*=.72
    color[high]=[1.,.42,.05]
    small=np.maximum.reduceat(np.maximum.reduceat(high,np.arange(0,len(high),3),axis=0),
                              np.arange(0,high.shape[1],3),axis=1)
    tile=color[::3,::3].copy()
    tile[small]=[1.,.42,.05]
    repeated=np.tile(tile,(3,3,1))[:len(high),:high.shape[1]]
    strip=np.concatenate((color,np.full((len(high),5,3),.075),repeated),axis=1)
    return _png(root/"selection.png",np.rint(strip*255).astype(np.uint8))
