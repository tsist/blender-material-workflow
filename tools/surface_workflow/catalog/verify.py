"""Read back a finished catalog trial, its public receipts, detached host evidence and current files."""
from pathlib import Path
import sys
import argparse

from trial import AUDIT, HEAD, B2, catalog, read, write, sha, digest, require, checked
from surface_workflow.catalog.resolve import compose_request


def verify(folder):
    require(folder.parent == AUDIT and folder.resolve() == folder, "not a catalog trial")
    proof = read(folder/"passed.json")
    source = read(folder/"source.json")
    original = catalog.accepted(B2,HEAD)
    require(proof["source"] == source["provenance"] == original["source"],"working head changed")
    for f in (source["fixture"]["candidate"], source["master"]["candidate"]):
        checked(f)
    require(read(folder/"negatives.json")==proof["checks"] and
            set(proof["checks"]) == {"unlicensed","wrong-head","wrong-manifest","missing-role","missing-file",
            "no-guard","traversal","replacement","stale-lookup","replacement-source","duplicate-guard",
            "missing-guard","foreign-origin","changed-guard","native-unresolved","bundle-unresolved"},
            "incomplete controls")

    def log(name):
        return read(folder/"logs"/(name+".json"))["data"]

    def host(name):
        return read(folder/"host"/name/"result.json")

    ids, paths, snapshots = set(),set(),{}
    for kind in ("native","bundle"):
        record = read(folder/(kind+".json"))
        context = record["context"]
        stages = record["stages"]
        for stage in stages:
            checked(stage["candidate"])
        require(len(stages)==5 and stages[-1]["rows"]==record["rows"], "incomplete acquisition")
        result = proof["results"][kind]
        for key in ("candidate","only","preview"):
            checked(result[key])
        for suffix in ("offline","render","single","append"):
            obs=host(kind+"-"+suffix)
            require(not obs["surface_imported"] and set(obs["absent"])==
                    {str(folder/d) for d in ("bundle","original-package","library","work-copy.blend")},
                    "incomplete offline evidence")
        require(host(kind+"-offline")["rows"] == record["rows"] and
                host(kind+"-revise-cold")["rows"] == result["rows"] and
                host(kind+"-render")["render"] == result["preview"] and
                host(kind+"-single")["row"]["pixels"] == result["rows"]["C"]["pixels"],
                "wrong detached material")

        for i,obj in zip((0,1,3),"ABC",strict=True):
            label=kind+"-"+obj.lower()
            row=stages[i]["rows"][obj]
            rc=log(label)["receipt"]
            require(sha(rc["candidate"])==rc["candidate_sha256"] and
                    digest(rc)==stages[i]["receipt_sha256"]==row["trace"]["receipt_sha256"] and
                    rc["report"]["instance"] == row["instance"] and rc["report"]["independent_reopen"] and
                    row["mode"]==["independent","independent"] and row["owner"]==obj,
                    "receipt or binding mismatch")
            require(row["instance"] not in ids and row["path"] not in paths, "duplicate instance or image")
            ids.add(row["instance"])
            paths.add(row["path"])
            for key in ("pixels","packed","graph","recipe","first"):
                require(source["master"]["row"][key]==row[key], "wrong source "+key)
            if kind=="native":
                placement=log("place-"+obj)
                checked(placement["candidate"])
                require(digest(placement)==row["trace"]["placement_sha256"] and
                        placement["reuse"]==(obj!="A") and placement["asset"]==context["origin"]["asset"]
                        ==log("find-"+obj)["items"][0]["placement"]["asset"] and
                        placement["runtime"]["pid"] != placement["independent_reopen"]["pid"],
                        "invalid placement proof")
            else:
                request=read(folder/"logs"/(label+".request.json"))
                target=read(folder/"logs"/(label+".target.json"))
                require(request==compose_request(folder/"bundle",source["package_sha256"],target,
                        request["source"],request["expected_sha256"],label), "standalone recipe mismatch")
        require(stages[2]["rows"]["A"]==stages[3]["rows"]["A"]==result["rows"]["A"] and
                stages[1]["rows"]["B"]==stages[3]["rows"]["B"] and stages[4]["rows"]["B"]==result["rows"]["B"],
                "local edits were lost or leaked")
        if kind=="native":
            require(all(s["rows"]["S"]==context["anchor"] for s in stages)
                    and result["rows"]["S"]==context["anchor"],"source anchor drift")
        else:
            require(all("S" not in s["rows"] for s in stages), "unexpected anchor")
        for i,key in ((2,"A"),(4,"B")):
            for field in ("graph","studio","layer","packed","pixels"):
                require(stages[i]["rows"][key][field]!=stages[i-1]["rows"][key][field],
                        "missing edit "+field)
        revised = result["rows"]["C"]
        require(abs(revised["target"]-.09)<1e-6 and
                revised["trace"]["parent"]==record["rows"]["C"]["instance"] and
                revised["trace"]["receipt_sha256"]==digest(log(kind+"-revise")["receipt"]),
                "missing local revision")
        snapshots[kind]=dict(source=context["definition"]["sha256"],solo=result["only"],
                             final=result["candidate"],preview=result["preview"],
                             rows={k:{field:v[field] for field in ("instance","roughness","first","target","graph","pixels")}
                                   for k,v in result["rows"].items()})
    return dict(trial=str(folder),proof_sha256=sha(folder/"passed.json"),instances=len(ids),
                controls=len(proof["checks"]),render_pixels_equal=(
                    snapshots["native"]["preview"]["pixels"]==snapshots["bundle"]["preview"]["pixels"]),
                receipts=snapshots)


if __name__ == "__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--run",required=True)
    trial=AUDIT/p.parse_args().run
    result=verify(trial)
    path=trial/"readback.json"
    if path.exists():
        require(read(path)==result,"existing readback differs")
    else:
        write(path,result)
    print("Readback complete",trial/"readback.json")
