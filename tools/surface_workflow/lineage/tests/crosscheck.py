"""Read-only checks of the persisted evidence from host_cases.py."""
import hashlib
import json
from pathlib import Path
import sys


def audit(root):
    def read(name):
        return json.loads((root/(name+".json")).read_bytes())

    manifest = read("passed")
    assert len(manifest["stages"]) == 22 and len(set(manifest["stages"])) == 22
    for filename,digest in manifest["files"].items():
        assert Path(filename).name == filename
        assert hashlib.sha256((root/filename).read_bytes()).hexdigest() == digest
    assert manifest["source"] == manifest["files"]["input.blend"]
    for task in manifest["stages"]:
        ctx = read(task)["context"]
        assert not ctx["autoexec"] and not ctx["online"] and ctx["build"] == "02f0899d78e3"
    summary = {}
    for flags in ("00","01","10","11"):
        cold = read("cold"+flags)["result"]
        second = read("recold"+flags)["result"]
        fresh = read("build"+flags)["result"]
        rev = [int(x)+1 for x in flags]
        assert cold["record"] == fresh["final"]["record"]
        assert cold["revisions"] == rev and cold["routes"] == 14 and cold["seen"] == 0
        assert cold["origins"] == [read("receipts")[kind+"-"+str(v)]["sha256"]
                                   for kind,v in zip(["material","mask"],rev)]
        assert cold["event_ids"] == ["thumb","margin","back","again","next"]
        assert cold["active"] == ["thumb","margin","next"]
        assert cold["local_layers"] == ["local.touchup"]
        assert cold["mask_values"] == [240,0,180,128 if flags[1]=="1" else 255,
                                       64 if flags[1]=="1" else 128,0]
        assert fresh["first"] == second["first"]
        assert second["continued"]["mask_values"][-1] == 151 and second["twin"]["mask_values"][-1] == 0
        assert second["continued"]["seen"] == 0.5 and second["twin"]["seen"] == 0
        summary[flags] = dict(versions=rev, zero=cold["seen"], values=cold["mask_values"],
                              continuation=second["continued"]["seen"])
    conflict = read("build11")["result"]["blocked"]
    assert conflict["can_apply"] is False and not {"effective","record"}.intersection(conflict)
    assert conflict["issues"][0]["reason"] == "FIELD_CONFLICT"
    assert not (root/"transfer.blend").exists()
    assert not read("native")["result"]["references"]["required"]
    assert len(read("reject")["result"]) == 7
    for key in ("plain","curve"):
        result = read(key+"check")["result"]
        assert result["final"] == read(key)["result"]["final"]
        assert result["channels"]["exr"] == manifest["files"][key+"-channels.exr"]
        samples = result["channels"]["samples"]
        assert len(samples) == 6
        delta = [p["raw_roughness"]-p["consumer"] for p in samples]
        assert (max(map(abs,delta)) < 1e-5 if key == "plain" else min(delta) > 0.05)
        summary[key] = dict(delta=[min(delta),max(delta)], strength=result["final"]["seen"])
    states = read("reuseCheck")["result"]["instances"]
    assert len(set(x["mask_sha"] for x in states.values())) == 3
    assert [states[c]["seen"] for c in "ABC"] == [0,0.25,0.75]
    assert states["C"]["event_ids"] == [] and states["A"]["local_layers"] == ["local.touchup"]
    assert read("reuseCheck")["result"]["receipt"] == read("reuseAB")["result"]["receipt"]
    return dict(cases=summary,stages=len(manifest["stages"]),files=len(manifest["files"]))


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("run without -O")
    print(json.dumps(audit(Path(sys.argv[1])),indent=2))
