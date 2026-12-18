"""Sequential stock probes. Usage: python -B visuals.py BLENDER DEMO_FOLDER [LABEL ...]"""
import json
import shutil
import sys
from demo import ROOT, host, sha

for label in sys.argv[3:] or ("patch","mixed","pure","adopt","return","refresh","reuse","local","image","copy","seed","receiver"):
    print(label,flush=True)
    if label == "receiver":
        result = json.loads((ROOT/"receive.result.json").read_text(encoding="utf8"))
        receipt = dict(candidate=result["blend"],candidate_sha256=result["blend_sha256"])
    else:
        receipt = json.loads((ROOT/(label+".result.json")).read_text(encoding="utf8"))
    (ROOT/"relocated").mkdir(exist_ok=True)
    candidate = ROOT/"relocated"/(label+".blend")
    if not candidate.exists():
        shutil.copyfile(receipt["candidate"],candidate)
    assert sha(candidate)==receipt["candidate_sha256"]
    host("render.py", ROOT/("render-"+label), candidate,label)
