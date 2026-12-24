# SPDX-License-Identifier: GPL-3.0-or-later
"""Single, explicitly registered Linux project mask; never loads executable project content."""
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import struct
import tempfile
import zlib

from .jobs import _pairs, encode, require
from .tiling.posix_variant import checked_at, directory, local, regular_at


def pinned(path, ext, key, cap):
    p=local(path,ext)
    with directory(p.parent) as fd:
        return checked_at(fd,p.name,key,cap)


def scalar_png(raw, row):
    """Bound actual scanline decode. No animated, palette, RGB, ICC, extra payloads or text."""
    require(raw[:8]==b"\x89PNG\r\n\x1a\n","Expected grayscale PNG")
    i=8; tags=[]; compressed=bytearray()
    while i+12<=len(raw):
        n,k=struct.unpack_from(">I4s",raw,i); end=i+n+12
        require(end<=len(raw) and len(tags)<8192 and k in (b"IHDR",b"IDAT",b"IEND"),"Unsupported mask chunk")
        part=memoryview(raw)[i+8:i+8+n]
        require(zlib.crc32(part,zlib.crc32(k))==struct.unpack_from(">I",raw,i+8+n)[0],"Mask PNG CRC mismatch")
        if not tags:
            require(k==b"IHDR" and n==13,"Expected PNG header")
            w,h,bits,col,cmp,flt,inter=struct.unpack(">IIBBBBB",part)
            require([w,h]==row["size_px"] and all(type(x) is int and 1<=x<=4096 for x in row["size_px"])
                    and bits==row["bits"] and bits in (8,16) and (col,cmp,flt,inter)==(0,0,0,0),
                    "Expected declared 8/16-bit grayscale dimensions, no alpha or interlace")
        elif k==b"IDAT":
            require(tags[-1] in (b"IHDR",b"IDAT"),"Invalid PNG chunk order")
            compressed.extend(part)
        else:
            require(k==b"IEND" and n==0 and tags[-1]==b"IDAT","Invalid PNG ending")
        i=end; tags.append(k)
    require(i==len(raw) and tags and tags[-1]==b"IEND","Incomplete mask PNG")
    limit=h*(1+w*bits//8)
    dec=zlib.decompressobj()
    try: pixels=dec.decompress(compressed,limit+1)
    except zlib.error as err: raise ValueError("Invalid mask compression") from err
    require(len(pixels)==limit and dec.eof and not dec.unused_data and not dec.unconsumed_tail
            and max(pixels[::1+w*bits//8])<=4,"Mask scanline length/filter mismatch")


def binding(req):
    edit=req["edit"]; bundle=edit["layers"]; spec=bundle["recipe"]
    require(set(edit)=={"op","name","layers"} and edit["op"]=="compose" and
            set(bundle)=={"op","paths","recipe"} and bundle["op"]=="layers.prepare" and
            req["schema"]=="surface.request.v2" and spec["schema"]=="surface.layers.v1",
            "Expected original native Compose v2 layer recipe")
    ll=spec["layers"]; imgs=spec["images"]; uv=spec["uv"]
    require(len(ll)==2 and [x["kind"] for x in ll]==["base","over"] and len(imgs)==1 and not spec.get("unbound"),
            "Only one coverage PNG on a single ordinary overlay is supported")
    im=imgs[0]; k=im["id"]; port=ll[1]["id"]+".coverage"
    require(isinstance(k,str) and re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_-]{0,47}",k) and set(bundle["paths"])=={k}
            and im["role"]=="Non-Color" and im["bindings"]==[{"port":port,"component":"R"}]
            and im["uv"]==uv and im["registration"]==spec["registration"],
            "Mask must register exactly one Non-Color R component to the designated UV/coverage")
    sources=[(p["port"],p["channel"],p["source"]) for l in ll for p in l["inputs"] if p["source"]["kind"]=="image"]
    require(sources==[(port,"coverage",{"kind":"image","image":k,"component":"R"})],
            "Mask cannot drive any port except the designated overlay coverage")
    require(isinstance(im["sha256"],str) and re.fullmatch(r"[a-f0-9]{64}",im["sha256"]),
            "Expected fixed mask SHA-256")
    return im,bundle["paths"]


def intake(path,key):
    req=json.loads(pinned(path,".json",key,1<<20).decode("utf-8-sig"),object_pairs_hook=_pairs)
    encode(req)  # no NaN/Infinity or ambiguous serialization
    from .linux_compose import direct
    direct(req["source"],".blend")
    im,paths=binding(req)
    src=local(paths[im["id"]],".png")
    with directory(src.parent) as fd, regular_at(fd,src.name,40<<20) as (f,n):
        meta=os.fstat(f.fileno())
        require(meta.st_uid==os.geteuid() and meta.st_nlink==1,"Use your own direct, unlinked regular PNG")
        raw=f.read((40<<20)+1)
        require(0<len(raw)==n and hashlib.sha256(raw).hexdigest()==im["sha256"],"Input mask changed","CONFLICT")
    scalar_png(raw,im)
    return req,raw


def cache_path(root, key):
    return root/"surface"/"registered-mask-inputs"/("request-"+key)


def registered(req,root):
    im,paths=binding(req); p=Path(paths[im["id"]]); sub=p.parent
    require(root is not None and sub.parent==root/"surface"/"registered-mask-inputs" and
            re.fullmatch("request-[0-9a-f]{64}",sub.name) and p.name=="mask.png","Foreign mask snapshot")
    # Compare both files. A digest for the PNG is not a permit for a different request.
    for f,data in ((sub/"request.json",encode(req)),(p,None)):
        info=f.lstat()
        require(stat.S_ISREG(info.st_mode) and info.st_uid==os.geteuid() and info.st_nlink==1
                and stat.S_IMODE(info.st_mode)==0o400,"Expected read-only private mask snapshot")
        key=im["sha256"] if data is None else hashlib.sha256(data).hexdigest()
        pinned(f,".png" if data is None else ".json",key,(40 if data is None else 1)<<20)
    return True


def register(root,key,req,raw):
    """Publish only a complete directory; allow concurrent duplicate registration without overwriting."""
    from .jobs import lock
    im,paths=binding(req); dest=cache_path(root,key)
    paths[im["id"]]=str(dest/"mask.png"); cooked=encode(req)
    parent=dest.parent; parent.mkdir(mode=0o700,exist_ok=True,parents=True)
    with lock(parent/"register.lock"):
        if not dest.exists():
            with tempfile.TemporaryDirectory(prefix=".input-stage-",dir=parent) as tmp:
                # Keep tmp owned by TemporaryDirectory when its child is moved.
                stage=Path(tmp)/"complete";stage.mkdir(mode=0o700)
                for name,b in (("mask.png",raw),("request.json",cooked)):
                    f=stage/name
                    with f.open("xb") as out:
                        out.write(b);out.flush();os.fsync(out.fileno())
                    f.chmod(0o400)
                stage.rename(dest)
        registered(req,root)
    return dest/"request.json"
