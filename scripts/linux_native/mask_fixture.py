# SPDX-License-Identifier: GPL-3.0-or-later
"""Create a small, deliberately asymmetric, entirely public grayscale PNG & authored coating recipe."""
import hashlib
import struct
import zlib


def pixel(u,v,bits):
    # V=0 at the bottom of the image. Separate values in each quadrant plus an offset narrow stripe.
    val=([.12,.82,.38,.62][int(u>=.5)+2*int(v>=.5)] if not(.18<=u<.23 and .27<=v<.87) else .96)
    return round(val*((1<<bits)-1))


def build(request,path,bits,width=64,height=32):
    def chunk(t,d):return struct.pack(">I",len(d))+t+d+struct.pack(">I",zlib.crc32(d,zlib.crc32(t)))
    rows=b"".join(b"\0"+b"".join(pixel((x+.5)/width,1-(y+.5)/height,bits).to_bytes(bits//8,"big")
                                  for x in range(width)) for y in range(height))
    raw=b"\x89PNG\r\n\x1a\n"+chunk(b"IHDR",struct.pack(">IIBBBBB",width,height,bits,0,0,0,0))+chunk(b"IDAT",zlib.compress(rows))+chunk(b"IEND",b"")
    path.write_bytes(raw)
    img=dict(id="mask",role="Non-Color",bits=bits,size_px=[width,height],
             sha256=hashlib.sha256(raw).hexdigest(),bindings=[dict(port="weathered.coverage",component="R")])
    group=request["edit"]["layers"];spec=group["recipe"]
    img.update(uv=spec["uv"],registration=spec["registration"],landmarks=[
        dict(x=x,y=y,codes=[pixel((x+.5)/width,(y+.5)/height,bits)]) for x,y in [(1,1),(58,2),(2,24),(52,27),(13,17)]])
    spec["images"]=[img];group["paths"]={"mask":str(path)}
    spec["layers"][-1]["inputs"][0]["source"]=dict(kind="image",image="mask",component="R")
    return img
