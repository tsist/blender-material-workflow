# SPDX-License-Identifier: GPL-3.0-or-later
"""Exact native grip/corner rebind qualification. New isolated Linux work only.

The original Windows ledger/Runtime are not invoked. Native binaries are
explicit, fixed, checksum-pinned, and every Blender process is offline.
"""
import hashlib,json,sys,subprocess,uuid
from pathlib import Path
from copy import deepcopy
import bpy
HERE=Path(__file__).resolve().parent;sys.dont_write_bytecode=True;sys.path[:0]=[str(HERE),str(HERE.parents[1]/"tools")]
from surface_workflow import studio,layers,rebind
from surface_workflow.rebind import host
from surface_workflow.jobs import require,sha,encode,digest,read,write
from surface_workflow.host.isolation import check_target

require(bpy.app.version==(5,3,0) and bpy.app.build_hash==b"02f0899d78e3" and bpy.app.background
    and not bpy.app.online_access and not bpy.context.preferences.filepaths.use_scripts_auto_execute,"Exact offline Blender required")
mode,work,core,core_sha,rebind_exe,rebind_sha=sys.argv[sys.argv.index("--")+1:]
d=Path(work);core=Path(core);rebind_exe=Path(rebind_exe)
MAPS=("contact","guard","coverage","baseline","weight","add","erase")
def binary(p,k):
    require(p.is_absolute() and p.resolve()==p and p.is_file() and sha(p)==k,
        "Native binary changed")
    with p.open("rb") as f:require(f.read(4)==b"\x7fELF","Expected Linux ELF")
binary(core,core_sha);binary(rebind_exe,rebind_sha)
class Native:
    def native(self,op,**payload):
        binary(core,core_sha)
        p=subprocess.run([str(core)],input=encode(dict(op=op,**payload)),capture_output=True,cwd=core.parent,timeout=90)
        require(p.returncode==0,"Actual native "+op+" failed")
        out=json.loads(p.stdout);require(out.get("ok"),"Actual native "+op+" rejected: "+str(out.get("error")))
        return out["data"]
rt=Native()
def newdir(p):p.mkdir(mode=0o700);return p
def opened(path,key=None):
    require(path.is_file() and (key is None or sha(path)==key),"Wrong project input")
    require(bpy.ops.wm.open_mainfile(filepath=str(path),load_ui=False,use_scripts=False)=={"FINISHED"},"Open failed")
    bpy.context.view_layer.update()
def raw_uv():
    from array import array
    out={}
    for m in bpy.data.meshes:
        h=hashlib.sha256()
        for seq,k,w,t in ((m.vertices,"co",3,"f"),(m.edges,"vertices",2,"i"),(m.loops,"vertex_index",1,"i"),
                          (m.polygons,"loop_start",1,"i"),(m.polygons,"loop_total",1,"i"),(m.polygons,"material_index",1,"i")):
            v=array(t,[0])*(len(seq)*w);seq.foreach_get(k,v);h.update(v.tobytes())
        uv=[]
        for u in m.uv_layers:
            v=array("f",[0])*(len(u.uv)*2);u.uv.foreach_get("vector",v)
            uv.append([u.name,u.active,u.active_render,hashlib.sha256(v).hexdigest()])
        out[m.name]=dict(geo=h.hexdigest(),active=m.uv_layers.active_index,uv=uv,
            seams=digest([e.use_seam for e in m.edges]),smooth=digest([p.use_smooth for p in m.polygons]))
    return dict(meshes=out,world={o.name:[list(r) for r in o.matrix_world] for o in bpy.context.scene.objects})
def compile_material(obj,slot,request,root,filename):
    check_target(obj,slot)
    state=raw_uv();other=host.other_slots(obj,slot)
    intent=uuid.uuid4().hex;instance=uuid.uuid4().hex
    summary,record,binding=studio._compile(rt,obj,slot,request,root,intent)
    mat=layers.build_material(request["edit"]["name"],binding["recipe"],binding["paths"],instance,face_gate=summary["gate"])
    record["layer_sha256"]=layers.inspect_material(mat)["edit_sha256"]
    text=bpy.data.texts.new(mat.name+" · Surface");text.use_fake_user=False;text.write(studio._portable(record))
    mat[studio.EDIT]=text;mat[studio.HASH]=digest(record)
    obj.material_slots[slot].material=mat
    bpy.context.view_layer.update()
    actual=studio._actual(rt,obj,slot)
    require(actual["others"]==summary["others"] and raw_uv()==state and host.other_slots(obj,slot)==other,
            "Actual writing changed protected geometry, UV or other slot")
    out=root/filename;host.save_new(out)
    return dict(candidate=str(out),candidate_sha256=sha(out),actual=actual,instance=instance,
                native_family=record["family"]["record_sha256"],uv=state)
def explicit_recipe():
    ports=[dict(channel=k,port="base."+k,source=dict(kind="constant",value=v))
           for k,v in dict(base_color=[.018,.092,.124],roughness=.58,metallic=0).items()]
    return dict(schema="surface.layers.v1",id="overmold",registration="public.handle",
        images=[],unbound=[],uv="GripUV",revision=1,layers=[dict(id="base",kind="base",inputs=ports,enabled=True,strength=1)])
def grip_spec(name,target):
    bind={k:"grip."+k for k in ("add","erase","contact","guard","coverage")}
    return dict(uv="GripUV",size=[96,64] if target else [64,64],bindings=bind,
        anchor="public.band.guard",anchors=[dict(id="public.band.guard",object=name,slot=1,attribute=bind["guard"],order=-1)],
        mode="linked",parameters=dict(strength=.85,falloff=3))
def create_geometry(target):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.context.scene.unit_settings.system="METRIC";bpy.context.scene.unit_settings.scale_length=1
    verts=[(i*.03125,j*.03125,0.) for j in range(3) for i in range(4)]
    faces=[]
    for j in range(2):
        for i in range(3):
            a=j*4+i;faces.extend([(a,a+1,a+5),(a,a+5,a+4)])
    uv0=[(round(i/3,10),j/2) for j in range(3) for i in range(4)]
    # Keep actual binary32 UV endpoints and centroids within the original
    # native correspondence tolerance, not reprojecting old texel addresses.
    import struct
    uv0=[tuple(struct.unpack("<f",struct.pack("<f",x))[0] for x in u) for u in uv0]
    vs=[(2*x,y+.015625,z) if target else (x,y,z) for x,y,z in verts]
    uv=[(1-u,v) if target else (u,v) for u,v in uv0]
    actual_faces=[];face_uv=[];pairs=[];parents=[]
    for n,f in enumerate(faces):
        if target:
            xyz=tuple(sum(vs[i][j] for i in f)/3 for j in range(3));center=len(vs);vs.append(xyz)
            uv.append(tuple(sum(uv[i][j] for i in f)/3 for j in range(2)))
            for k in range(3):
                actual_faces.append((f[k],f[(k+1)%3],center));face_uv.append([uv[i] for i in actual_faces[-1]])
                pairs.append(dict(from_=n,to=len(actual_faces)-1,corners=[k,(k+1)%3,3]));parents.append(n)
        else:
            actual_faces.append(f);face_uv.append([uv[i] for i in f]);parents.append(n)
    # A real protected slot on another triangle of this same mesh.
    start=len(vs);vs.extend([(0.,.125,0.),(.03125,.125,0.),(0.,.15625,0.)]);actual_faces.append((start,start+1,start+2))
    face_uv.append([(0,0),(.2,0),(0,.2)])
    name="Recipient panel" if target else "Donor panel";m=bpy.data.meshes.new(name+".mesh")
    m.from_pydata(vs,[],actual_faces);m.update()
    o=bpy.data.objects.new(name,m);bpy.context.scene.collection.objects.link(o)
    trim=bpy.data.materials.new("Protected trim");trim.diffuse_color=(.45,.2,.1,1)
    m.materials.append(trim);m.materials.append(None)
    for i,p in enumerate(m.polygons):p.material_index=1 if i<len(parents) else 0
    spec=grip_spec(name,target)
    a=m.uv_layers.new(name="GripUV");b=m.uv_layers.new(name="GuideUV")
    for p,corners in zip(m.polygons,face_uv):
        for i,(u,v) in zip(p.loop_indices,corners):
            a.uv[i].vector=(u,v);b.uv[i].vector=(u,1-v)
    m.uv_layers.active=b;b.active_render=True
    for k,n in spec["bindings"].items():m.attributes.new(n,"FLOAT","CORNER" if k in ("add","erase") else "FACE")
    fields={k:m.attributes[n] for k,n in spec["bindings"].items()}
    for i,parent in enumerate(parents):
        fields["contact"].data[i].value=float(parent not in (0,1))
        fields["guard"].data[i].value=float(parent in (10,11))
        fields["coverage"].data[i].value=(.625 if target else .25) if parent%3 else 1.
    events=[dict(id="polish-first",op="add",faces=[dict(face=2,values=[.25,.5,.75]),dict(face=3,values=[.5,1,.25]),dict(face=10,values=[1.,1.,1.])]),
        dict(id="restore-second",op="erase",faces=[dict(face=3,values=[.25,.75,.5]),dict(face=5,values=[.5,.25,0.])]),
        dict(id="polish-third",op="add",faces=[dict(face=3,values=[0.,.75,1.]),dict(face=5,values=[1.,.5,.25])])]
    if not target:
        for e in events:
            for f in e["faces"]:
                for idx,value in zip(m.polygons[f["face"]].loop_indices,f["values"]):
                    fields[e["op"]].data[idx].value=value
    m.update();bpy.context.view_layer.update()
    o[rebind.IDENTITY]=encode(host.contract(o,1,spec)).decode()
    body=host._profile(o,1,spec)
    if not target:host.write_log(o,body,events,dict(origin="public authored corner values",method="ordered add erase then add"))
    # No old receipt is fabricated; each subsequently saved source is produced
    # via the actual native prepare/layer constructor and checked.
    chart=dict(world_mm=[[2,0,0,0],[0,1,0,15.625],[0,0,1,0]],uv=[[-1,0,1],[0,1,0]],
        pairs=[{"from":p["from_"],"to":p["to"],"corners":p["corners"]} for p in pairs])
    return o,spec,body,chart
def fixture():
    source=Path(d/"source");source.mkdir()
    obj,spec,body,_=create_geometry(False)
    init=source/"authored.blend";host.save_new(init)
    request=rebind.compose(init,obj.name,1,"Local donor base",explicit_recipe(),spec,{"mask":"linked","material":"linked"},.14,"public-donor")
    result=compile_material(obj,1,request,newdir(source/"donor-base"),"base.blend")
    # Actual native revision: protected physical strokes and explicit zero
    # falloff, a nonzero strength and roughness pin, and updated linked values.
    old=studio._load(obj.material_slots[1].material)["family"]
    edits=[dict(op="pin",site="mask",id="falloff",value=0.,origin="operator"),
        dict(op="pin",site="mask",id="strength",value=.75,origin="operator"),
        dict(op="pin",site="material",id="roughness",value=.21,origin="operator")]
    upgrades=dict(mask=dict(revision=2,values=dict(strength=.9,falloff=4)),material=dict(revision=2,values=dict(roughness=.12)))
    # A simultaneous local pin plus changed incoming baseline correctly
    # creates a lineage conflict. Author the actual linked upgrade first,
    # then author the explicit local pins in a separate native revision.
    req=dict(schema="surface.request.v2",branch="public-donor-upgrade",generation=0,source=result["candidate"],
        expected_sha256=result["candidate_sha256"],object=obj.name,slot=1,expected_material="Local donor base",
        edit=dict(op="revise",name="Local donor upgraded",expected_record=old["record_sha256"],edits=[],upgrades=upgrades))
    upgraded=compile_material(obj,1,req,newdir(source/"donor-upgraded"),"upgraded.blend")
    old=studio._load(obj.material_slots[1].material)["family"]
    req=dict(schema="surface.request.v2",branch="public-donor-pin",generation=0,source=upgraded["candidate"],
        expected_sha256=upgraded["candidate_sha256"],object=obj.name,slot=1,expected_material="Local donor upgraded",
        edit=dict(op="revise",name="Local donor final",expected_record=old["record_sha256"],edits=edits,upgrades={}))
    final=compile_material(obj,1,req,newdir(source/"donor-final"),"donor.blend")
    obj,spec,body,chart=create_geometry(True)
    target_file=source/"target.blend";host.save_new(target_file)
    data=dict(donor=dict(path=final["candidate"],sha256=final["candidate_sha256"],object="Donor panel",slot=1,
        actual=final["actual"]),target=dict(source=str(target_file),sha256=sha(target_file),object=obj.name,slot=1,
        grip=spec,geometry=digest(body["geometry"]),fields=digest(body["fields"])),chart=chart)
    write(d/"inputs.json",data)
def bounded(o,body,events=()):
    # Only a small static, local Mesh scene; no unverified cameras/lights,
    # animation, other linked dependencies, modifiers or shape-key workflows.
    require(len(bpy.data.scenes)==1 and 1<=len(bpy.context.scene.objects)<=64 and
        all(a.type=="MESH" and not a.animation_data and not a.constraints and not a.modifiers and
            not getattr(a.data,"animation_data",None) and not a.data.shape_keys and not a.library and not a.data.library
            for a in bpy.context.scene.objects) and
        sum(len(m.vertices) for m in bpy.data.meshes)<=32768 and
        sum(len(m.polygons) for m in bpy.data.meshes)<=16384,
        "Only a bounded static local Mesh scene is supported")
    # Match the actual native source and target geometry, not the asserted chart.
    require(len(o.data.vertices)<=8192 and len(o.data.polygons)<=4096 and len(events)<=128,
        "Bounded local grip geometry and history required")
    size=body["size"]
    require(len(size)==2 and all(type(n)is int and 1<=n<=512 for n in size)
        and sum(len(e["faces"]) for e in events)<=8192,
        "Bounded local grip size and replay history required")

def donor_snapshot():
    inp=read(d/"inputs.json");src=inp["donor"];p=Path(src["path"]);opened(p,src["sha256"])
    o=host._object(p,src["sha256"],src["object"],src["slot"]);slot=src["slot"]
    curr=studio._actual(rt,o,slot)
    if "actual" in src:require(curr==src["actual"],"Donor actual cold source differs")
    if "expected_record" in src:require(curr["family"]["record_sha256"]==src["expected_record"],"Donor author record differs")
    m=o.material_slots[slot].material;author=studio._load(m)
    recipe=author["base"]
    require(not recipe["images"] and not recipe["unbound"] and len(recipe["layers"])==1
        and all(x["source"]["kind"]=="constant" for x in recipe["layers"][0]["inputs"]),
        "Only a real constant-base plus grip donor")
    spec=author["grip"];body=host._profile(o,slot,spec);log=host.read_log(o,body)
    bounded(o,body,log["events"])
    require(log["events"],"Missing authored brush history")
    root=newdir(d/"donor-snapshot")
    raw=studio._old_sources(m,author,root)
    studio._validate_prior(rt,o,slot,raw,author,curr["surface"],root)
    grip=host._grip(rt,body,root/"maps")
    require(grip["local"]["mapping"]==author["family"]["record"]["binding"]["mapping_sha256"],"Donor mapping differs")
    require(set(k for k,v in grip["maps"].items() if "path" in v)==set(MAPS),"Source seven map files missing")
    require(all(sha(Path(grip["maps"][k]["path"]))==grip["maps"][k]["sha256"] for k in MAPS),"Invalid real source map")
    write(root/"snapshot.json",dict(author=author,journal=log,body=body,grip=grip,source=src,uv=raw_uv(),
        others=host.other_slots(o,slot),actual=curr))
def prepare_target():
    # This mode reads only the pinned source snapshots and native records. It
    # never writes corrections, changes material assignment or saves a .blend.
    inp=read(d/"inputs.json");old=read(d/"donor-snapshot/snapshot.json")
    t=deepcopy(inp["target"]);p=Path(t["source"])
    opened(p,t["sha256"]);o=host._object(p,t["sha256"],t["object"],t["slot"])
    before=raw_uv();others=host.other_slots(o,t["slot"]);body=host._profile(o,t["slot"],t["grip"])
    bounded(o,body);require(rebind.INHERITED_MATERIAL not in bpy.data.materials,"Inherited name already used")
    t.update(geometry=digest(body["geometry"]),fields=digest(body["fields"]))
    binary(rebind_exe,rebind_sha)
    projected,mapped,expected,evidence,copies=host._correspond(rt,rebind_exe,old,o,t["slot"],t,inp["chart"])
    require(encode(raw_uv())==encode(before) and encode(host.other_slots(o,t["slot"]))==encode(others)
        and host._profile(o,t["slot"],t["grip"])==body and rebind.LOG not in o,
        "Read-only preparation changed recipient or protected fields")
    require(sha(p)==t["sha256"] and sha(Path(old["source"]["path"]))==old["source"]["sha256"],
        "Pinned original snapshot changed")
    write(d/"prepared-identity.json",dict(donor_record=old["actual"]["family"]["record_sha256"],
        donor_geometry=digest(old["body"]["geometry"]),donor_fields=digest(old["body"]["fields"]),
        target_geometry=t["geometry"],target_fields=t["fields"],chart_sha256=digest(inp["chart"]),
        parents=mapped["parents"],children=mapped["children"],events=len(old["journal"]["events"]),
        mapping_sha256=evidence["to"],maps={k:v["raw_sha256"] for k,v in expected["maps"].items()},
        source_size=old["body"]["size"],target_size=body["size"],read_only=True,verified_native_chart=True))

def map_target():
    inp=read(d/"inputs.json");old=read(d/"donor-snapshot/snapshot.json");t=inp["target"];p=Path(t["source"])
    require(all(sha(Path(old["grip"]["maps"][k]["path"]))==old["grip"]["maps"][k]["sha256"] for k in MAPS),"Donor files changed")
    opened(p,t["sha256"]);o=host._object(p,t["sha256"],t["object"],t["slot"]);before=raw_uv();others=host.other_slots(o,t["slot"])
    bounded(o,host._profile(o,t["slot"],t["grip"]))
    require(rebind.INHERITED_MATERIAL not in bpy.data.materials,"Inherited name already used")
    # Qualification-only negative charts. Real candidates use the explicit request unchanged.
    negative={}
    for label,mutation in (() if "actual" not in inp["donor"] else (("incomplete",lambda c:c["pairs"].pop()),("shifted_uv",lambda c:c["uv"][0].__setitem__(2,1.03)),
                           ("wrong_corner",lambda c:c["pairs"][0].update(corners=[3,1,0])))):
        chart=deepcopy(inp["chart"]);mutation(chart)
        try:host._correspond(rt,rebind_exe,old,o,t["slot"],t,chart)
        except Exception as exc:negative[label]=str(exc)
        else:raise ValueError("Native rebind accepted "+label)
    require(before==raw_uv() and others==host.other_slots(o,t["slot"]) and rebind.LOG not in o,"Negative changed target")
    binary(rebind_exe,rebind_sha)
    body,mapped,expected,evidence,copies=host._correspond(rt,rebind_exe,old,o,t["slot"],t,inp["chart"])
    require(mapped["parents"]==len(old["body"]["geometry"]["triangles"]) and mapped["children"]==len(body["geometry"]["triangles"]),"Incomplete true topology mapping")
    spec=deepcopy(t["grip"]);spec["parameters"]=body["parameters"]
    for k in ("add","erase"):
        attr=o.data.attributes[spec["bindings"][k]]
        for tri,vals in zip(body["geometry"]["triangles"],mapped["fields"][k],strict=True):
            for j,v in zip(o.data.polygons[tri["face"]].loop_indices,vals,strict=True):attr.data[j].value=v
    o.data.update()
    actual=host._profile(o,t["slot"],spec);require(actual==body,"Stored projected corner values differ")
    stage=newdir(d/"mapped");grip=host._grip(rt,actual,stage/"maps")
    require(all(row["raw_sha256"]==grip["maps"][k]["raw_sha256"] for k,row in expected["maps"].items()),"Actual recipient map differs")
    j=host.write_log(o,actual,mapped["events"],evidence)
    require(raw_uv()==before and host.other_slots(o,t["slot"])==others,"Mapping altered UV/other assignments")
    out=stage/"prepared.blend";host.save_new(out)
    recipe=deepcopy(old["author"]["base"]);recipe["uv"]=spec["uv"]
    vals=copies["values"];spec["parameters"].update(strength=vals["strength"],falloff=vals["falloff"])
    req=rebind.compose(out,o.name,t["slot"],rebind.INHERITED_MATERIAL,recipe,spec,copies["modes"],vals["roughness"],"local-inheritance")
    write(stage/"compose.request.json",req)
    write(stage/"proof.json",dict(candidate=str(out),candidate_sha256=sha(out),expected=expected,
        events=mapped["events"],evidence=evidence,log=j,uv=before,others=others,revisions=copies,
        geometry=digest(actual["geometry"]),fields=digest(actual["fields"]),negative=negative))
def compose_target():
    s=read(d/"mapped/proof.json");req=read(d/"mapped/compose.request.json")
    opened(Path(s["candidate"]),s["candidate_sha256"]);o=bpy.context.scene.objects[req["object"]]
    q=compile_material(o,req["slot"],req,newdir(d/"composed"),"composed.blend")
    write(d/"composed/proof.json",q)
def restore_target():
    s=read(d/"mapped/proof.json");a=read(d/"composed/proof.json")
    t=read(d/"inputs.json")["target"];opened(Path(a["candidate"]),a["candidate_sha256"])
    o=bpy.context.scene.objects[t["object"]];old=studio._load(o.material_slots[t["slot"]].material)["family"]
    req=dict(schema="surface.request.v2",branch="local-restore",generation=0,source=a["candidate"],expected_sha256=a["candidate_sha256"],
        object=o.name,slot=t["slot"],expected_material=rebind.INHERITED_MATERIAL,
        edit=dict(op="revise",name=read(d/"inputs.json").get("material_name","Recipient rebound grip"),expected_record=old["record_sha256"],edits=s["revisions"]["edits"],upgrades=s["revisions"]["upgrades"]))
    result=compile_material(o,t["slot"],req,newdir(d/"restored"),"recipient.blend")
    write(d/"restored/proof.json",result)
def cold():
    # The host gives only final project plus the expected numeric proofs and
    # removes original and loose stage paths before this separate invocation.
    iso=d/"independent";q=read(iso/"expected.json");final=iso/"recipient.blend"
    opened(final,q["restored"]["candidate_sha256"])
    t=q["target"];o=bpy.context.scene.objects[t["object"]];slot=t["slot"]
    require(not bpy.data.libraries and not any(i.source=="FILE" and not i.packed_file for i in bpy.data.images)
        and not any(t.library or t.filepath or t.use_module for t in bpy.data.texts),
        "External or executable dependency in final project")
    curr=studio._actual(rt,o,slot);require(curr==q["restored"]["actual"],"Native independent final material differs")
    mat=o.material_slots[slot].material;author=studio._load(mat);spec=author["grip"]
    body=host._profile(o,slot,spec);journal=host.read_log(o,body);old=q["donor"];stage=q["mapped"]
    require(encode(raw_uv())==encode(stage["uv"]),"Recipient protected geometry, UV, or transform changed")
    actual_other=host.other_slots(o,slot)
    require(encode(actual_other)==encode(stage["others"]),
        "Recipient protected material slots or nodes changed: "+str({k:(digest(actual_other.get(k)),digest(stage["others"].get(k))) for k in set(actual_other)|set(stage["others"]) if encode(actual_other.get(k))!=encode(stage["others"].get(k))}))
    require(digest(body["geometry"])==stage["geometry"] and digest(body["fields"])==stage["fields"] and
        journal["events"]==stage["events"] and digest(journal)==stage["log"] and journal["provenance"]==stage["evidence"],
        "Cold target corner/log correspondence changed")
    for side in ("mask","material"):
        require(author["family"]["record"][side]==old["author"]["family"]["record"][side],"Pinned/upgraded family mismatch")
    require(author["family"]["record"]["instance_id"]!=old["author"]["family"]["record"]["instance_id"]
        and author["family"]["record"]["binding"]==stage["evidence"]["lineage"]["binding"]
        and all(author["family"][k]==old["author"]["family"][k] for k in ("falloff","strength","roughness")) ,
        "Wrong actual new family or fixed values")
    base=deepcopy(old["author"]["base"]);base["uv"]=spec["uv"]
    require(base==author["base"] and author["gate"]==old["author"]["gate"],"Independent base material differs")
    root=newdir(iso/"verify-maps");raw=studio._old_sources(mat,author,root)
    studio._validate_prior(rt,o,slot,raw,author,curr["surface"],root)
    actual=host._grip(rt,body,root/"seven")
    require(actual["geometry"]["protected_violations"]==0 and actual["maps"]["weight"]["nonzero"]>0,"Missing grip result or guard violation")
    require(all(actual["maps"][k]["raw_sha256"]==stage["expected"]["maps"][k]["raw_sha256"] and
        sha(Path(actual["maps"][k]["path"]))==actual["maps"][k]["sha256"] for k in MAPS),"Cold seven real maps differ")
    require(author["map_hashes"]=={k:v["raw_sha256"] for k,v in actual["maps"].items()},"Packed final graph map source mismatch")
    write(iso/"verified.json",dict(actual=curr,seven={k:actual["maps"][k] for k in MAPS},
        parents=stage["evidence"]["parents"],children=stage["evidence"]["children"],events=[e["id"] for e in journal["events"]],
        pins=author["family"]["record"]["mask"]["pins"],protected_violations=actual["geometry"]["protected_violations"],
        family_restored=True,independent_reopen=True,actual_source_size=old["body"]["size"],actual_target_size=body["size"],
        original_target_uv_and_slots=True,negative=stage["negative"],candidate_sha256=sha(final)))

{"fixture":fixture,"donor":donor_snapshot,"prepare-target":prepare_target,"map":map_target,"compose":compose_target,"restore":restore_target,"cold":cold}[mode]()
