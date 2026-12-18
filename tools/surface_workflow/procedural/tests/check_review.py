"""Test review registration plus live, cold slot verification."""
from contextlib import ExitStack
from pathlib import Path
from demo import ROOT, host, write
from surface_workflow.jobs import Failure, read, digest
from surface_workflow.transfer.frozen import Frozen
from surface_workflow.procedural.review import bind

refs = {}
for label in ("patch","image","reuse"):
    result = read(ROOT/(label+".result.json"))
    path = Path(result["receipt"])
    candidate = Path(result["candidate"])
    key = result["receipt_sha256"]
    with ExitStack() as stack:
        files = Frozen(stack)
        proof = files.json(path,key)
        sources, targets = bind(files,path,key,proof,candidate)
        refs[label] = dict(sources=sources,targets=targets,candidate=str(candidate),
                           sha256=result["candidate_sha256"])
        fake = dict(proof,accepted=True)
        try:
            bind(files,path,digest(fake),fake,candidate)
        except Failure:
            pass
        else:
            raise AssertionError("forged review")
write(ROOT/"review-targets.json",refs)
host("review_host.py",ROOT/"review",ROOT/"review-targets.json")
print(read(ROOT/"review"/"slots.json"))
