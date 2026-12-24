# SPDX-License-Identifier: GPL-3.0-or-later
"""Create a NEW packed material sample from explicitly pinned, ordinary UV maps."""
import json
import os
from pathlib import Path

from surface_workflow.jobs import encode, _pairs, require
from surface_workflow.tiling.contract import validate, check_map_header, map_dimensions

WORKER=Path(__file__).with_name("maps_new_worker.py")


def build(args, work, request, host, fs):
    import zlib
    import struct
    p=validate(json.loads(request.decode("utf-8-sig"),object_pairs_hook=_pairs))
    require(p["mode"]=="maps" and not set(p)&{"studio","relief","micro","end_projection","tangent","mapping"},
            "Only ordinary active-UV maps; no existing project, studio proof, coordinate change or relief")
    dest=fs.local(args.output,".blend")
    require(args.blender.is_absolute() and args.blender.is_file(),"Specify a trusted Blender 5.3.0 binary")
    binary=args.blender.resolve(strict=True)
    width,height=map_dimensions("normal",p["resolution"])
    require(max(width,height)<=4096 and width*height*len(p["maps"])<=20*1024**2,
            "Image budget: at most 4096 per edge and 20 Mi texels across all inputs","RESOURCE_LIMIT")
    total=0
    with fs.directory(dest.parent) as dfd:
        info=os.fstat(dfd)
        require(info.st_uid==os.geteuid() and not info.st_mode&0o022,"Use a private output directory")
        try:
            os.stat(dest.name,dir_fd=dfd,follow_symlinks=False)
        except FileNotFoundError:
            pass
        else:
            require(False,"Existing destination","CONFLICT")
        for key,ref in p["maps"].items():
            require(isinstance(ref,dict) and set(ref)=={"path","sha256"},"Expected pinned map","INVALID_REQUEST")
            path=fs.local(ref["path"],".png")
            with fs.directory(path.parent) as fd:
                raw=fs.checked_at(fd,path.name,ref["sha256"],min(64<<20,(160<<20)-total))
            total+=len(raw)
            check_map_header(raw[:29],key,p["resolution"],None)
            require(raw[26:29]==bytes(3),"Noninterlaced static PNG required")
            # Narrow to ordinary image data + standard colour/physical-size metadata;
            # in particular don't let huge compressed text/ICC profiles reach Blender.
            i=8; tags=[]; packed=bytearray()
            while i+12<=len(raw):
                n,tag=struct.unpack_from(">I4s",raw,i); end=i+12+n
                require(end<=len(raw) and len(tags)<8192 and tag in
                        {b"IHDR",b"IDAT",b"IEND",b"sRGB",b"gAMA",b"cHRM",b"pHYs"},"Unsupported PNG chunk")
                view=memoryview(raw)[i+8:i+8+n]
                require(zlib.crc32(view,zlib.crc32(tag))==struct.unpack_from(">I",raw,i+8+n)[0],"PNG CRC mismatch")
                if tag==b"IDAT":
                    require(not tags or tags[-1]==b"IDAT" or b"IDAT" not in tags,"Nonconsecutive IDAT")
                    packed.extend(view)
                else:
                    require(n=={b"IHDR":13,b"IEND":0,b"sRGB":1,b"gAMA":4,b"cHRM":32,b"pHYs":9}[tag]
                            and tag not in tags and (b"IDAT" not in tags or tag==b"IEND"),"Invalid PNG metadata")
                tags.append(tag); i=end
            require(tags and tags[0]==b"IHDR" and tags[-1]==b"IEND" and b"IDAT" in tags and i==len(raw),
                    "Incomplete PNG data")
            stride=1+width*(raw[24]//8)*(3 if raw[25]==2 else 1)
            decoder=zlib.decompressobj()
            try: pixels=decoder.decompress(packed,height*stride+1)
            except zlib.error as exc: raise ValueError("Invalid PNG compressed data") from exc
            require(len(pixels)==height*stride and decoder.eof and not decoder.unused_data and
                    not decoder.unconsumed_tail and max(pixels[::stride])<=4,"PNG scanline mismatch")
            del pixels,packed
            (work/(key+".png")).write_bytes(raw); del raw
            ref["path"]=key+".png"
        (work/"recipe.json").write_bytes(encode(p))
        env={k:v for k,v in os.environ.items() if not k.startswith(("BLENDER_","PYTHON","XDG_"))}
        env.update(HOME=str(work),TMPDIR=str(work),BLENDER_USER_RESOURCES=str(work/"profile"),
                   XDG_CONFIG_HOME=str(work/"config"), XDG_DATA_HOME=str(work/"data"),
                   XDG_CACHE_HOME=str(work/"cache"),PYTHONDONTWRITEBYTECODE="1",OMP_NUM_THREADS="1")
        for mode in ("create","reopen"):
            host.checked([str(binary),"-b","-t","1","--factory-startup","--disable-autoexec","--offline-mode",
                          "--python-exit-code","3","--python",str(WORKER),"--",mode,str(work)],env=env,cwd=work)
            if mode=="create":
                for key in p["maps"]:
                    (work/(key+".png")).unlink()
        result=json.loads((work/"verified.json").read_bytes())
        require(result["maps"]=={k:v["sha256"] for k,v in p["maps"].items()},"Packed map set changed")
        host.publish(work/"sample.blend",dfd,dest.name)
        return dict(output=str(dest),request_sha256=args.expected_sha256,**result)
