"""Compile frozen layers and compare a full period against a pre-approved support."""
from copy import deepcopy
from pathlib import Path
from shutil import copyfile

from ...jobs import CORE, HERE, require, digest, sha
from ...transfer.frozen import local, check_hash
from ..contract import check, validate, validate_maps, map_dimensions
from .contract import refs, cell_rect, wet_recipe


def implementation(files,rt):
    # api.engine() intentionally leaves tiling out. Do not invalidate unrelated old actions.
    modules = [HERE/"worker.py", HERE/"jobs.py", HERE/"transfer/frozen.py"]
    modules += [f for f in (HERE/"tiling").glob("*.py") if f.name != "author_ui.py"]
    modules += list((HERE/"tiling/author").glob("*.py"))
    return digest(dict(host=files.pin(Path(rt.blender)), native=files.pin(CORE),
                       modules={p.relative_to(HERE).as_posix():files.pin(p) for p in modules}))


def bind(rt, files, spec, embedded=None):
    table = {}
    for v in refs(spec):
        key = check_hash(v["sha256"])
        path = local(embedded/v["path"] if embedded else v["path"],".png")
        check(path.is_file() and path.stat().st_size <= (160 << 20), "missing or oversize source")
        files.pin(path, key)
        table[key] = str(path)
    check(sum(Path(v).stat().st_size for v in table.values()) <= (2 << 30),"packed input budget exceeded")
    r = spec["recipe"]
    def resolved(maps):
        return {k:resolve(v,table) for k,v in maps.items()}
    base = resolved(r["maps"])
    size=r["resolution"]
    validate_maps(base, size, files, r.get("micro"))
    def format_of(ref):
        with open(ref["path"],"rb") as f:
            return f.read(29)[24:29]
    if "wet" in spec:
        for k,v in base.items():
            fmt = format_of(v)
            check(fmt[1] == (2 if k=="base_color" else 0) and
                  (k!="height" or fmt[0]==16), "wet source needs RGB color, gray scalars and L16 height")
    for layer in spec["layers"]:
        rt.native("tile-author",body=dict(op="mask", size=size,mask=resolve(layer["mask"],table),
                                         cell=cell_rect(spec,layer["id"])))
        images=resolved(layer.get("maps",{}))
        validate_maps(images,size,files)
        for k,v in images.items():
            check(format_of(v)==format_of(base[k]),"layer differs in channel type or precision: "+k)
    return table


def resolve(v, table):
    return dict(path=table[v["sha256"]],sha256=v["sha256"])


def composite(rt, record, table, work, source, expected):
    spec = record["spec"]
    recipe = deepcopy(spec["recipe"])
    size = recipe["resolution"]
    wet = "wet" in spec
    folder = work/("dry" if wet else "raw")
    folder.mkdir()
    dry = {}
    for key,ref in recipe["maps"].items():
        layers = []
        for p in spec["layers"]:
            if p["kind"]=="tint":
                if key=="base_color" and p["gain"]!=[1,1,1]:
                    layers.append(dict(mask=resolve(p["mask"],table),gain=p["gain"]))
            elif p["enabled"] and key in p["maps"]:
                layers.append(dict(mask=resolve(p["mask"],table),image=resolve(p["maps"][key],table)))
        dest=folder/(key+".png")
        if layers:
            answer=rt.native("tile-author",body=dict(op="compose",size=size,key=key,base=resolve(ref,table),
                                                      layers=layers,dest=str(dest)))
            require(sha(dest)==answer["sha256"],"native composition changed")
        else:
            copyfile(table[ref["sha256"]],dest)
            require(sha(dest)==ref["sha256"],"original map changed")
        dry[key]=dict(path=str(dest),sha256=sha(dest))
    stats=None
    if wet:
        folder=work/"raw"
        folder.mkdir()
        stats=rt.host("author-wet",source,expected,inputs=dry,size=size,size_m=recipe["size_m"],
                      settings=spec["wet"],height=recipe["height"],folder=str(folder))
        recipe=wet_recipe(recipe,{})
    recipe["maps"] = {p.stem:dict(path=p.name,sha256=sha(p)) for p in sorted(folder.glob("*.png"))}
    validate(recipe)
    return recipe, stats


def expectations(value, allowed, recipe):
    """Optional predeclared positive controls in original sample codes (PNG, top left)."""
    check(type(value) is dict and set(value)<=set(allowed), "unknown or protected test channel")
    for key,rule in value.items():
        check(type(rule) is dict and set(rule)=={"min_pixels","samples"} and
              type(rule["min_pixels"]) is int and 1<=rule["min_pixels"]<=allowed[key]["pixels"]
              and type(rule["samples"]) is list and 1<=len(rule["samples"])<=256, "expected sample rule")
        w,h=map_dimensions(key,recipe["resolution"],recipe.get("micro"))
        for row in rule["samples"]:
            check(type(row) is list and len(row)==4 and all(type(v) is int for v in row) and
                  0<=row[0]<w and 0<=row[1]<h and 0<=row[2]<3 and abs(row[3])<=65535,
                  "sample must be [x,y,component,signed_minimum_delta]")
        check(any(row[3] for row in rule["samples"]), "need a nonzero expected change")
    return value


def compare(rt, prior, after, before_dir, after_dir, allowed, root, expect=None):
    """Reject even a one-code difference in protected samples. Never infer support from outputs."""
    require({k:v for k,v in prior.items() if k!="maps"}=={k:v for k,v in after.items() if k!="maps"}
            and set(prior["maps"])==set(after["maps"]), "changed sampling, dimensions or map set")
    report={}
    expect=expectations({} if expect is None else expect, allowed, after)
    for k, new_ref in after["maps"].items():
        old_ref=prior["maps"][k]
        a,b=before_dir/(k+".png"),after_dir/(k+".png")
        require(sha(a)==old_ref["sha256"] and sha(b)==new_ref["sha256"],"unexpected map content")
        if old_ref["sha256"]==new_ref["sha256"]:
            require(k not in expect, "expected a change: "+k)
            report[k]=dict(changed=0, violations=0, peak=0, first=None,first_violation=None)
            continue
        allow=allowed.get(k)
        mask=dict(path=str(root/allow["name"]),sha256=allow["sha256"]) if allow else None
        size=list(map_dimensions(k,after["resolution"],after.get("micro")))
        args=dict(op="compare", size=size, allow=mask,
                  before=dict(old_ref,path=str(a)),after=dict(new_ref,path=str(b)))
        if k in expect:
            args["samples"]=expect[k]["samples"]
        row=rt.native("tile-author", body=args)
        require(not row["violations"], f"{k}: protected pixel {row['first_violation']}, {row['violations']} outside")
        if k in expect:
            require(row["changed"]>=expect[k]["min_pixels"],"insufficient changed area: "+k)
            row["verified_samples"]=len(expect[k]["samples"])
        report[k]=row
    require(any(v["changed"]>=2 for v in report.values()),
            "edit has no meaningful change; check selection, clipping or occlusion")
    return report
