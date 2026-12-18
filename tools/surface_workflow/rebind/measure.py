"""Independent packing, positional and raw Cycles checks on the trial images."""
from math import floor
from hashlib import sha256
from pathlib import Path
from PIL import Image

from surface_workflow.jobs import read, write, require, sha

LABELS = ("added","erased","overlap","guard","contact","protected","feather","full")


def byte(f):
    return floor(f*255+.5)


def verify(out):
    results={}
    for label,case in read(out/"cold.json")["cases"].items():
        root=out/"renders"/label
        native=read(root/"native.json")
        snap=read(Path(case["snapshot"]))
        maps=snap["grip"]["maps"]
        raw=Image.open(root/"fields.png").convert("RGB")
        require(raw.size==(420,600) and native["assigned_uv"]=="GripUV" and
                native["masks"]["png_sha256"]==maps["weight"]["sha256"] and
                native["masks"]["pixels"]==maps["weight"]["raw_sha256"] and
                native["data_space"]=="Non-Color","native graph or weight drift")
        images={}
        for k,row in maps.items():
            if "path" not in row:
                continue
            im=Image.open(row["path"]).transpose(Image.Transpose.FLIP_TOP_BOTTOM)
            require(im.mode=="L" and sha(row["path"])==row["sha256"] and
                    sha256(im.tobytes()).hexdigest()==row["raw_sha256"],"plane drift")
            images[k]=im
        probes={tuple(p["xy"]):p for p in snap["grip"]["probes"]}
        named={}
        for role,xy in zip(LABELS,snap["body"]["probes"],strict=True):
            p=probes[tuple(xy)]
            x,y,z=p["world_mm"]
            v=p["values"]
            pixels={k:im.getpixel(tuple(xy)) for k,im in images.items()}
            require(all(byte(v[k])==val for k,val in pixels.items()),"plane sample drift")
            strength=snap["author"]["family"]["strength"]
            w=strength*max(v["baseline"],v["add"])*(1-v["erase"])*v["contact"]*(1-v["guard"])
            require(byte(w)==pixels["weight"],"weight equation drift")
            r=native["base"]+(native["roughness_target"]-native["base"])*byte(w)/255
            predicted=[byte(r),byte(w),byte(v["guard"])]
            uv=[int(210+(y+92.5)*600/82),int(300-(z-83)*600/82)]
            measured=list(raw.getpixel(tuple(uv)))
            error=max(abs(a-b) for a,b in zip(predicted,measured))
            interior=role not in ("overlap","feather")
            if interior:
                require(error<=2,f"{label} {role} {uv} {measured} vs {predicted}")
            if role=="feather":
                require(error<=3, "unexpected error on smooth boundary")
            named[role]=dict(xy=xy,world_mm=[x,y,z],face=p["face"],triangle=p["triangle"],
                bary=p["bary"],uv=p["uv"],raw=pixels,roughness=r,screen=uv,expected=predicted,
                measured=measured,max_error=error,interior=interior)
            if role=="overlap":
                spot=list(Image.open(root/"spot.png").convert("RGB").getpixel((23,23)))
                require(native["spot_mm"]==p["world_mm"] and
                        max(abs(a-b) for a,b in zip(predicted,spot))<=2, "failed centred spot")
                named[role]["spot"]=spot
        require(named["added"]["raw"]["add"]==255 and named["erased"]["raw"]["erase"]==255
                and named["guard"]["raw"]["add"]==named["guard"]["raw"]["guard"]==255
                and named["guard"]["raw"]["weight"]==named["protected"]["raw"]["weight"]==0
                and named["contact"]["raw"]["coverage"]==(128 if label=="original" else 159)
                and named["added"]["raw"]["weight"]==byte(strength),"physical sample mismatch")
        results[label]=named
    require(results["original"]["added"]["xy"]==results["release"]["erased"]["xy"]
            and results["original"]["erased"]["xy"]==results["release"]["added"]["xy"],
            "mirror counterexample not exercised")
    write(out/"measurements.json",results)
    # Precision control on the affine mirror. A 1-code tolerance allows
    # float32 centroid storage followed by R8 rounding at a half-code tie.
    comparison={}
    for plane in ("add","erase","contact","guard","coverage","baseline"):
        left=Image.open(out/("builds/donor/maps/"+plane+".png"))
        right=Image.open(out/("receiver/resumed/maps/"+plane+".png"))
        a,b=left.transpose(Image.Transpose.FLIP_LEFT_RIGHT).tobytes(),right.tobytes()
        diff=[abs(x-y) for x,y in zip(a,b,strict=True)]
        comparison[plane]=dict(count=len(diff),different=sum(x>0 for x in diff),max_abs=max(diff))
        if plane in ("add","erase","contact","guard"):
            require(max(diff)<=1,"mirror correspondence failed")
        else:
            require(max(diff)>1,"target field was not recomputed")
    write(out/"mirror-diff.json",comparison)
    print("Verified held and detached edits, mirror counterexample, raw planes and Cycles probes.")
