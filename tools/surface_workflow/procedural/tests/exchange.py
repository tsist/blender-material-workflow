"""Use actual Surface assembly export and stock receiver, no mocks."""
from demo import ROOT, BLENDER, TESTS, ref, write
import json
from surface_workflow.exchange import assembly_export, assembly_receive

assert assembly_export.HERE.parent.parent == TESTS.parent.parent


def params(label,stem):
    result = json.loads((ROOT/(label+".result.json")).read_text(encoding="utf8"))
    white = ref(stem)
    return dict(file=result["candidate"],expected_sha256=result["candidate_sha256"],
                white=white["source"],white_sha256=white["expected_sha256"],
                targets=[dict(object=white["object"],slot=0,uv="UVMap")],resolution=512)


def run():
    kwargs = dict(blender=BLENDER,jobs_dir=ROOT/"jobs")
    for label,stem in (("pure","A"),("reuse","B")):
        req = params(label,stem)
        write(ROOT/(label+"-export.request.json"),req)
        try:
            assembly_export.execute(req,**kwargs)
        except ValueError as e:
            assert "UV" in str(e), str(e)
            write(ROOT/(label+"-export.result.json"),dict(ok=False,error=str(e)))
        else:
            raise AssertionError("undeclared UV accepted for exchange")
    req = params("image","B")
    write(ROOT/"export.request.json",req)
    result = assembly_export.execute(req,**kwargs)
    write(ROOT/"export.result.json",result)
    receive = dict(white=req["white"],white_sha256=req["white_sha256"],manifest=result["manifest"],
                   expected_sha256=result["manifest_sha256"])
    write(ROOT/"receive.request.json",receive)
    response = assembly_receive.execute(receive,**kwargs)
    write(ROOT/"receive.result.json",response)
    print(result["manifest"],response["blend"],response["independent_reopen"])


if __name__ == "__main__":
    run()
