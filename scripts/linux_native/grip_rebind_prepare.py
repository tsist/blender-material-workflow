# SPDX-License-Identifier: GPL-3.0-or-later
"""Read-only preparation for a new Linux grip rebind from two trusted native projects.

The chart is supplied, not inferred. Both objects must already carry verified
native grip identities, and the donor must have a genuine recorded brush history.
Only a new JSON request is published, never a Blender project or receipt.
"""
import argparse,copy,fcntl,hashlib,json,os,sys,tempfile
from pathlib import Path
from author import publish
from catalog_apply_new import copy_source
from grip_rebind_job import (chart,fields,name,hex_sha,local,directory,checked_at,encode,digest,owned,
    engine,run_worker,request,SCHEMA,Failure,require,read,_pairs,pair_resources)
SCHEMA_IN="surface.grip-local-prepare.v1"

def manifest(path,key):
    p=local(path,".json")
    with directory(p.parent) as fd:raw=checked_at(fd,p.name,key,1<<20)
    q=json.loads(raw.decode("utf-8-sig"),object_pairs_hook=_pairs);encode(q)
    require(fields(q,"schema donor target chart chart_sha256 material_name") and q["schema"]==SCHEMA_IN
        and name(q["material_name"]),"Invalid explicit preparation request")
    d,t=q["donor"],q["target"]
    require(fields(d,"path sha256 object slot") and fields(t,"source sha256 object slot grip"),
        "Expected two pre-existing, explicitly named source projects and grip profile")
    for x,k in ((d,"path"),(t,"source")):
        require(type(x[k])is str and hex_sha(x["sha256"]) and name(x["object"])
            and type(x["slot"])is int and 0<=x["slot"]<64,"Invalid source identity")
        local(x[k],".blend")
    require(hex_sha(q["chart_sha256"]) and digest(chart(q["chart"]))==q["chart_sha256"],"Wrong explicit chart digest")
    g=t["grip"]
    require(isinstance(g,dict) and set(g)<={"uv","size","bindings","anchor","anchors","parameters","site","mode","preset","probes"}
        and {"uv","size","bindings","anchor","anchors"}<=set(g) and name(g["uv"])
        and type(g["size"])is list and len(g["size"])==2 and all(type(v)is int and 1<=v<=512 for v in g["size"])
        and fields(g["bindings"],"add erase contact guard coverage") and all(name(v) for v in g["bindings"].values())
        and len(set(g["bindings"].values()))==5 and name(g["anchor"])
        and type(g["anchors"])is list and len(g["anchors"])==1,"Invalid fixed recipient grip")
    return q

def prepare(a):
    q=manifest(a.request,a.expected_sha256);e=engine(a);dest=local(a.output,".json")
    for t,k in ((q["donor"],"path"),(q["target"],"source")):
        require(owned(Path(t[k]))==t["sha256"],"Original project digest mismatch")
    with directory(dest.parent) as parent:
        meta=os.fstat(parent);require(meta.st_uid==os.geteuid() and not meta.st_mode&0o022,
            "Private owned output folder required")
        require(not os.path.lexists(dest),"Output already exists")
        pair_resources(dest.parent,512)
        with tempfile.TemporaryDirectory(prefix=".grip-prepare-",dir=dest.parent) as temp:
            d=Path(temp);inputs=copy.deepcopy(q)
            for tag,k in (("donor","path"),("target","source")):
                row=inputs[tag];out=d/(tag+".blend")
                copy_source(Path(row[k]),row["sha256"],out);out.chmod(0o400);row[k]=str(out)
            (d/"inputs.json").write_bytes(encode(inputs))
            with directory(d) as fd:
                fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
                for mode in ("donor","prepare-target"):run_worker(d,fd,mode,e)
            p=read(d/"prepared-identity.json")
            require(p["read_only"] is True and p["verified_native_chart"] is True and p["chart_sha256"]==q["chart_sha256"],
                "Wrong independent native read-only proof")
            for tag,k in (("donor","path"),("target","source")):
                require(owned(Path(inputs[tag][k]))==q[tag]["sha256"] and owned(Path(q[tag][k]))==q[tag]["sha256"],
                    "Original or source snapshot changed")
            ready=copy.deepcopy(q);ready["schema"]=SCHEMA
            ready["donor"]["expected_record"]=p["donor_record"]
            ready["target"].update(geometry=p["target_geometry"],fields=p["target_fields"])
            out=d/"ready.json";out.write_bytes(encode(ready));key=owned(out,1<<20)
            check,_=request(out,key);require(check==ready,"Generated request did not match the actual new-job schema")
            m=dest.parent.lstat();require((m.st_dev,m.st_ino)==(meta.st_dev,meta.st_ino),"Output parent changed")
            publish(out,parent,dest.name)
            require(owned(dest,1<<20)==key,"Published request changed")
            return dict(output=str(dest),expected_sha256=key,prepare_request_sha256=a.expected_sha256,request=ready,
                native_preflight=p,source_unchanged=True,original_windows_transfer=False,accepted=False,no_blender_output=True)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--request",type=Path,required=True);p.add_argument("--expected-sha256",required=True)
    p.add_argument("--output",type=Path,required=True)
    for k in ("blender","core","rebind"):
        p.add_argument("--"+k,type=Path,required=True);p.add_argument("--"+k+"-sha256",required=True)
    try:print(json.dumps(prepare(p.parse_args()),ensure_ascii=False,allow_nan=False))
    except (Failure,ValueError,TypeError,KeyError,OSError,RuntimeError) as exc:p.exit(1,str(exc)+"\n")
if __name__=="__main__":main()
