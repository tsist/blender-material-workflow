"""Regression proof: existing image compose, Rust compare, and independent reopening."""
from demo import ROOT, BLENDER, create, ref, write
from surface_workflow import api
from surface_workflow.jobs import require
from surface_workflow.transfer.runtime import Private


class Regression(Private):
    def host(self, mode, source, expected, **args):
        data = self.invoke(self.root/mode, mode, source, expected, uv="UVMap", **args)
        if self.uv is None:
            self.uv = data["uv"]
        require(self.uv == data["uv"], "legacy UV drift")
        return data["observation"]


body = create(True)
recipe = body["recipe"]
recipe.pop("fields")
recipe.pop("masks")
recipe.update(schema="surface.layers.v1",layers=recipe["layers"][:2])
for p in recipe["layers"][0]["inputs"]:
    if p["source"]["kind"]=="noise":
        p["source"] = dict(kind="constant",value=p["source"]["low"])
layers = dict(op="layers.prepare",recipe=recipe,paths=body["paths"])
request = dict(schema="surface.request.v2",branch="legacy",generation=0,**ref("B"),
               edit=dict(op="compose",name="Original compose",layers=layers))
file = ROOT/"legacy.request.json"
write(file,request)
rt = Regression(BLENDER,ROOT/"legacy",600,"b8")
result = api.dispatch(rt,"run",dict(request_id="legacy",request=str(file)))
write(ROOT/"legacy.result.json",result)
assert result["phase"]=="verified" and result["receipt"]["report"]["independent_reopen"]
print(result["phase"])
