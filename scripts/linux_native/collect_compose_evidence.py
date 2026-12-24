# SPDX-License-Identifier: GPL-3.0-or-later
"""Export a fixed allowlist of non-private synthetic CI outputs, after verifying the receipts."""
import hashlib
import json
from pathlib import Path
import shutil
import sys

def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f,"sha256").hexdigest()

def main(root,out):
    root=root.resolve(strict=True)
    state=root/"run/surface/requests/id-first/state.json"
    def read(path):
        return json.loads(path.read_bytes())
    s=read(state)
    assert s["phase"]=="accepted" and s["generation"]==0
    receipt=state.parent/s["receipt_file"]
    assert sha(receipt)==s["receipt_sha256"]
    record=read(receipt)
    head=read(root/"run/surface/heads/branch-coating.json")
    candidate=Path(record["candidate"]).resolve(strict=True)
    assert head["generation"]==1 and head["candidate"]==str(candidate)
    assert sha(candidate)==head["sha256"]==record["candidate_sha256"]
    assert candidate.parent.parent==state.parent and candidate.name=="candidate.blend"
    assert record["report"]["independent_reopen"] and record["report"]["protected_instances"]==1
    view_id,view_sha=next(iter(s["observations"].items()))
    assert len(s["observations"])==1
    view_dir=state.parent/view_id; view_file=view_dir/"view.json"
    assert sha(view_file)==view_sha
    view=read(view_file)
    assert view["receipt_sha256"]==s["receipt_sha256"]
    layers=s["base"]["request"]["edit"]["layers"]["recipe"]["layers"]
    diagnostic="weight.png" if len(layers)>1 else "base_color.png"
    names={"front.png","left.png","right.png","roughness.png",diagnostic}
    assert {Path(x["path"]).name for x in view["images"]}==names and len(view["images"])==5
    src=root/"Hand off.blend"
    assert sha(src)==read(root/"request.json")["expected_sha256"]
    out.mkdir(mode=0o700)
    shutil.copyfile(src,out/"source.blend");shutil.copyfile(candidate,out/"candidate.blend")
    checks={}
    for x in view["images"]:
        image=Path(x["path"]).resolve(strict=True)
        assert image.parent==view_dir and sha(image)==x["sha256"]
        shutil.copyfile(image,out/image.name);checks[image.name]=x["sha256"]
    (out/"checks.json").write_text(json.dumps(dict(source=sha(src),candidate=sha(candidate),images=checks,
        untouched_objects=record["report"]["protected_instances"],generation=head["generation"],
        synthetic_fixture=True,artistic_approval=False,fifth_diagnostic=diagnostic),indent=2),encoding="utf8")
if __name__=="__main__":
    main(Path(sys.argv[1]),Path(sys.argv[2]))
