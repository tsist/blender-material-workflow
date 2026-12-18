"""Two work copies of 38-game.blend. Authored topology provenance, never nearest-texel guesses."""
from math import atan2, degrees
import bpy

from . import IDENTITY, compose
from .host import contract, write_log, save_new
from .. import studio
from ..jobs import require, write, digest, sha, encode

SOURCE = "Assist grip"
WIDE = "Assist grip wide"
SLOT = 1
POINTS = dict(added=(-28,88), erased=(28,88), overlap=(-56,72), guard=(-28,101),
              contact=(2,88), protected=(25,62), feather=(4,66), full=(59,88))


def probes(wide):
    return [[int((.5+(-1 if wide else 1)*angle/380)*512),int((z-56)/55*320)]
            for angle,z in POINTS.values()]


def spec(name, wide):
    fields = {k:"grip."+k for k in ("add","erase","contact","guard","coverage")}
    return dict(uv="GripUV", size=[512,320], bindings=fields, anchor="band.exclusion.v1",
                anchors=[dict(id="band.exclusion.v1", object=name, slot=SLOT,
                              attribute=fields["guard"], order=-1)],
                mode="linked", probes=probes(wide), parameters=dict(strength=1,falloff=3))


def recipe():
    ports = [dict(channel=k, port="base."+k, source=dict(kind="constant",value=v))
             for k,v in dict(base_color=[.018,.092,.124],roughness=.58,metallic=0).items()]
    return dict(schema="surface.layers.v1", id="overmold", registration="aux.handle",
                images=[], unbound=[], uv="GripUV", revision=1,
                layers=[dict(id="base",kind="base",inputs=ports,enabled=True,strength=1)])


def setup(root, wide):
    obj = bpy.context.scene.objects[SOURCE]
    original = obj.data
    require(original.users==1 and len(obj.material_slots)==1 and not obj.modifiers
            and not original.uv_layers and len(original.polygons)==10366
            and all(p.loop_total==3 and p.material_index==0 for p in original.polygons),
            "wrong drill source")
    porcelain = original.materials[0]
    require(porcelain.name=="Porcelain - study" and porcelain.users==59, "changed shared material")
    # Select the actual cylindrical sleeve from the flared base through the upper bevel.
    def band(p):
        return all(58.59 < original.vertices[i].co.z*1000 < 108.63 for i in p.vertices)
    selected = {p.index for p in original.polygons if band(p)}
    require(len(selected)==640, f"unexpected ring selection: {len(selected)}")
    scale = 1.12
    pairs = []
    # For this derived part construction identifies every parent and child while
    # splitting. The resulting chart is later checked against both frozen meshes.
    if wide:
        obj.name = WIDE
        vertices = [v.co.copy() for v in original.vertices]
        for v in vertices:
            q = min(1.,max(0.,(113-v.z*1000)/4.))
            v.x *= 1+(scale-1)*q
            v.y *= 1+(scale-1)*q
        normals = [n.vector.copy() for n in original.corner_normals]
        faces, out_n, smooth = [], [], []
        for p in original.polygons:
            if p.index in selected:
                continue
            faces.append(tuple(p.vertices))
            out_n.extend(normals[k] for k in p.loop_indices)
            smooth.append(p.use_smooth)
        for i in sorted(selected, reverse=True):
            p = original.polygons[i]
            a,b,c = p.vertices
            center = len(vertices)
            vertices.append((vertices[a]+vertices[b]+vertices[c])/3)
            n = [normals[j] for j in p.loop_indices]
            n.append((n[0]+n[1]+n[2]).normalized())
            for j in range(3):
                corners = [3,j,(j+1)%3]
                pairs.append({"from":i,"to":len(faces),"corners":corners})
                faces.append((center,p.vertices[j],p.vertices[(j+1)%3]))
                out_n.extend(n[k] for k in corners)
                smooth.append(p.use_smooth)
        mesh = bpy.data.meshes.new("Wide sleeve 112")
        mesh.from_pydata(vertices,[],faces)
        mesh.materials.append(porcelain)
        mesh.polygons.foreach_set("use_smooth",smooth)
        mesh.normals_split_custom_set(out_n)
        obj.data = mesh
        mesh.materials.append(porcelain)
        obj.material_slots[SLOT].link = "OBJECT"
        obj.material_slots[SLOT].material = None
        polygons = [(p["from"],p["to"],p["corners"]) for p in pairs]
    else:
        mesh = original
        mesh.materials.append(None)
        polygons = [(i,i,[0,1,2]) for i in sorted(selected)]
    bpy.context.view_layer.update()
    request = spec(obj.name,wide)
    mesh.uv_layers.new(name="GripUV", do_init=False)
    mesh.uv_layers.new(name="GuideUV", do_init=False)
    mesh.uv_layers.active_index = 1
    mesh.uv_layers["GuideUV"].active_render = True
    for k,name in request["bindings"].items():
        domain = "CORNER" if k in ("add","erase") else "FACE"
        mesh.attributes.new(name,"FLOAT",domain)
    fields = {k:mesh.attributes[name] for k,name in request["bindings"].items()}
    events = [dict(id=id_,op=op,faces=[]) for id_,op in
              [("finger.polish","add"),("restore.grain","erase"),("under.collar","add")]]
    for parent,i,corners in polygons:
        p = mesh.polygons[i]
        p.material_index = SLOT
        old = original.polygons[parent]
        xyz = [original.vertices[j].co for j in old.vertices]
        z = sum(v.z for v in xyz)*1000/3
        angles = [degrees(atan2(v.y,v.x)) for v in xyz]
        if max(angles)-min(angles)>180:
            angles = [t+360 if t<0 else t for t in angles]
        angle = sum(angles)/3
        uv = [(.5+t/380,(v.z*1000-56)/55) for t,v in zip(angles,xyz)]
        uv.append(tuple(sum(c)/3 for c in zip(*uv)))
        for j,k in zip(p.loop_indices,corners):
            u,v = uv[k]
            mesh.uv_layers["GripUV"].uv[j].vector = (1-u if wide else u,v)
            mesh.uv_layers["GuideUV"].uv[j].vector = (u,1-v)
        fields["contact"].data[i].value = int(z>65)
        fields["guard"].data[i].value = int(z>97)
        fields["coverage"].data[i].value = 1 if angle>50 else (.625 if wide else .5)
        if not wide:
            # Author actual surface strokes, with a partly overlapping erase dab
            # and a full-pressure dab on a deliberately protected ring.
            for event,test in zip(events,[
                79<z<97 and -46<angle<-14 or 65<z<79 and -69<angle<-43,
                79<z<97 and 14<angle<46 or 65<z<79 and -69<angle<-43,
                z>97 and -45<angle<-14]):
                if not test:
                    continue
                values = ([.25,.5,.75] if z<79 and event["op"]=="erase" else [1.,1.,1.])
                event["faces"].append(dict(face=i,values=values))
                for j,value in zip(p.loop_indices,values):
                    fields[event["op"]].data[j].value = value
    mesh.update()
    obj[IDENTITY] = encode(contract(obj,SLOT,request)).decode()
    bpy.context.view_layer.update()
    body = studio._extract(obj,SLOT,request)
    if not wide:
        write_log(obj,body,events,dict(origin="authored on drill", method="replace corner triples"))
    path = root / ("wide.blend" if wide else "initial.blend")
    save_new(path)
    if not wide:
        write(root/"apply.request.json",compose(path,obj.name,SLOT,"Grip initial",recipe(),request,
              dict(mask="linked",material="linked"),.14,"drill"))
    else:
        y = obj.matrix_world.translation.y*1000
        chart = dict(pairs=pairs,world_mm=[[scale,0,0,0],[0,scale,0,(1-scale)*y],[0,0,1,0]],
                     uv=[[-1,0,1],[0,1,0]])
        write(root/"chart.json",chart)
    write(root/("wide.json" if wide else "initial.json"),
          dict(source=str(path),sha256=sha(path),object=obj.name,slot=SLOT,grip=request,
               geometry=digest(body["geometry"]),fields=digest(body["fields"]),
               protected_polygons=len(mesh.polygons)-len(polygons),
               active_uv=mesh.uv_layers.active.name,
               orientation=obj.matrix_world.to_3x3().determinant()))

def negatives(root, plan):
    """One fresh host, no candidate on any of the deliberately invalid inputs."""
    from copy import deepcopy
    from . import host
    from .. import lineage
    from ..jobs import read
    from pathlib import Path
    old = read(Path(plan["snapshot"]),plan["snapshot_sha256"])
    target = plan["target"]
    slot = target["slot"]
    obj = bpy.context.scene.objects[target["object"]]
    rt = host._native(root)
    original = host._profile(obj,slot,target["grip"])
    # GuideUV mirrors V on the same geometry. Its parity is identical to the
    # intended U mirror. Verify actual sample coordinates in addition to parity.
    alt=studio._extract(obj,slot,dict(target["grip"],uv="GuideUV"))
    from . import project
    from ..jobs import Failure
    binary=Path(__file__).resolve().parents[3]/"runtime/audit/material-b3-rebind-20261217/target/release/surface-rebind.exe"
    require(sha(binary)==plan["engine_sha256"],"unexpected rebind executable")
    try:
        project(binary,old["body"],alt,old["journal"]["events"],plan["chart"])
    except Failure as error:
        require(str(error)=="UV anchor drift","unexpected V mirror diagnostic")
        write(root/"mirror-v.json",dict(reason=str(error),uv="GuideUV",samples=alt["geometry"]["triangles"][:3]))
    else:
        raise RuntimeError("V mirror was accepted as U")
    prior = old["grip"]["local"]
    # Show a naive preset replay is possible, but cannot provide a prior binding.
    plain = host._grip(rt,original)
    refused = rt.native("grip",body=dict(original,instance=prior["instance"],prior=prior))
    require(refused["state"]=="blocked" and refused["retain"]==prior and
            set(refused["pending"])=={"add","erase"} and refused["writes"]==0,
            "prior should have been retained")
    f=old["author"]["family"]
    binding=deepcopy(f["record"]["binding"])
    binding.update(target=studio.family._id(obj.name),mapping_sha256=plain["local"]["mapping"])
    trial=rt.native("lineage",body=lineage.apply_request(f,edits=[
        dict(op="rebind",binding=binding,verified={})]))
    require(trial["state"]=="blocked" and all(row["reason"]=="REBIND_REQUIRED"
            for row in trial["issues"]), "lineage missing evidence not rejected")
    write(root/"preset-only.json",dict(plain=plain,unmapped=refused,lineage=trial))
    tests={
        "missing":lambda p:p.pop("chart"),
        "partial":lambda p:p["chart"]["pairs"].pop(),
        "duplicate":lambda p:p["chart"]["pairs"].append(p["chart"]["pairs"][0]),
        "wrong-direction":lambda p:p["chart"].update(uv=[[1,0,0],[0,1,0]]),
        "shifted":lambda p:p["chart"].update(uv=[[-1,0,1.05],[0,1,0]]),
        "slot-swap":lambda p:p["target"].update(slot=0),
        "absent-slot":lambda p:p["target"].update(slot=8),
        "active-uv":lambda p:p["target"]["grip"].update(uv="GuideUV"),
        "anchor-impostor":lambda p:p["target"]["grip"].update(anchor="band.exclusion.v2"),
        "wrong-corner":lambda p:p["chart"]["pairs"][0].update(corners=[3,1,0]),
        "world-drift":lambda p:p["chart"]["world_mm"][0].__setitem__(3,1.0),
        "missing-contact":lambda p:p["target"]["grip"]["bindings"].pop("contact"),
    }
    summary={}
    for name,mutate in tests.items():
        folder=root/name
        folder.mkdir()
        p=deepcopy(plan)
        mutate(p)
        p["chart_sha256"]=digest(p.get("chart"))
        write(folder/"plan.json",p)
        result=host.transfer(folder,p)
        require(result["state"]=="blocked" and result["writes"]==0 and
                result["retain"]["sha256"]==plan["snapshot_sha256"] and
                [e["id"] for e in result["pending"]]==[e["id"] for e in old["journal"]["events"]]
                and sorted(x.name for x in folder.iterdir())==["pending.json","plan.json"],
                "negative produced a request: "+name)
        summary[name]=result["reason"]
    require(original==host._profile(obj,slot,target["grip"]) and host.LOG not in obj,
            "blocked test mutated recipient")
    # Both required inputs absent at once must be listed before a write.
    sparse=deepcopy(original)
    sparse["fields"].pop("contact")
    sparse["anchors"]=[]
    absent=rt.native("grip",body=sparse)
    require(absent["state"]=="blocked" and {x["at"] for x in absent["issues"]}=={"contact","guard"},
            "missing inputs did not aggregate")
    write(root/"checks.json",dict(reasons=summary,missing=absent,recipient_unchanged=True))
