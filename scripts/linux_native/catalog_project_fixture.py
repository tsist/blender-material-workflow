# SPDX-License-Identifier: GPL-3.0-or-later
"""Public multi-object static fixture and independent direct native readback."""
import sys,json,hashlib
from pathlib import Path
import bpy

def need(ok,why):
    if not ok:raise RuntimeError(why)

def h(raw):return hashlib.sha256(raw).hexdigest()
def digest(v):return h(json.dumps(v,sort_keys=True,allow_nan=False).encode())
def file_sha(p):return h(p.read_bytes())
def write(p,v):p.write_text(json.dumps(v,ensure_ascii=False,indent=2),encoding="utf8")

def witness(repeat=False):
    """Intentionally different from the implementation's snapshot."""
    sc=bpy.context.scene
    result=dict(camera=sc.camera.name,world=sc.world.name,root=[],objects={},images={},
        original_materials={},render=[sc.render.engine,sc.render.resolution_x,sc.render.resolution_y,sc.unit_settings.scale_length])
    for o in sc.objects:
        v=dict(type=o.type,pos=[list(x) for x in o.matrix_world],parent=o.parent.name if o.parent else None,
               collections=sorted(c.name for c in o.users_collection))
        if o.type=="MESH":
            m=o.data
            v["mesh"]=digest(dict(points=[list(v.co) for v in m.vertices],edges=[list(e.vertices) for e in m.edges],
                    polygons=[list(q.vertices) for q in m.polygons],face_material=[q.material_index for q in m.polygons],
                    seams=[e.use_seam for e in m.edges],uv={u.name:[list(q.vector) for q in u.uv] for u in m.uv_layers},
                    active=m.uv_layers.active.name,render=[u.name for u in m.uv_layers if u.active_render]))
            v["slots"]=[{"link":s.link,"material":s.material.name if s.material else None,
                **({"backing":m.materials[i].name if m.materials[i] else None} if s.link=="OBJECT" else {})}
                for i,s in enumerate(o.material_slots)]
            if o.name=="Timber specimen":v["slots"][1]["material"]="CHOSEN"
            if repeat and o.name=="Protected frame":v["slots"][0]["material"]="SECOND"
            v["active_slot"]=o.active_material_index
        elif o.type=="LIGHT":
            v["energy"]=o.data.energy
            t=o.data.node_tree
            if t:
                e=next(n for n in t.nodes if n.type=="EMISSION")
                v["light_nodes"]=dict(nodes=sorted((n.name,n.type) for n in t.nodes),
                    color=list(e.inputs["Color"].default_value),strength=e.inputs["Strength"].default_value,
                    links=sorted((l.from_node.name,l.from_socket.identifier,l.to_node.name,l.to_socket.identifier) for l in t.links))
        elif o.type=="CAMERA":v["lens"]=o.data.lens
        result["objects"][o.name]=v
    result["root"]=sorted(c.name for c in sc.collection.children)
    for key in ("Original finish","Original panel paint"):
        m=bpy.data.materials[key];n=next(q for q in m.node_tree.nodes if q.type=="BSDF_PRINCIPLED")
        result["original_materials"][m.name]=[list(n.inputs["Base Color"].default_value),n.inputs["Roughness"].default_value,
            m.use_fake_user,sorted((l.from_node.name,l.from_socket.identifier,l.to_node.name,l.to_socket.identifier) for l in m.node_tree.links)]
    im=bpy.data.images["Existing packed paint"];result["images"][im.name]=h(im.packed_file.data)
    return result

def generate(root):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc=bpy.context.scene;sc.unit_settings.system="METRIC";sc.unit_settings.scale_length=1.0
    sc.render.engine="CYCLES";sc.render.resolution_x=640;sc.render.resolution_y=360
    world=bpy.data.worlds.new("Protected world");world.use_nodes=True;sc.world=world
    timber=bpy.data.collections.new("Facade assembly");sc.collection.children.link(timber)
    root_obj=bpy.data.objects.new("Facade placement",None);timber.objects.link(root_obj);root_obj.location=(.1,.5,.2)
    def paint(name,color,rough):
        m=bpy.data.materials.new(name);m.use_nodes=True;m.use_fake_user=True
        n=next(z for z in m.node_tree.nodes if z.type=="BSDF_PRINCIPLED")
        n.inputs["Base Color"].default_value=(*color,1);n.inputs["Roughness"].default_value=rough
        return m,n
    original,_=paint("Original finish",(.13,.31,.52),.7)
    other,n=paint("Original panel paint",(.43,.08,.04),.38)
    path=root/"paint-original.png"
    im=bpy.data.images.new("Temporary PNG",width=4,height=4)
    im.pixels=[.4,.2,.1,1.]*16;im.file_format="PNG";im.filepath_raw=str(path);im.save();bpy.data.images.remove(im)
    im=bpy.data.images.load(str(path),check_existing=False);im.name="Existing packed paint";im.pack()
    im.use_fake_user=True
    tex=other.node_tree.nodes.new("ShaderNodeTexImage");tex.image=im
    other.node_tree.links.new(tex.outputs["Color"],n.inputs["Base Color"])
    def block(name,location,scale):
        bpy.ops.mesh.primitive_cube_add(size=1,location=location);o=bpy.context.object;o.name=name
        for c in list(o.users_collection):c.objects.unlink(o)
        timber.objects.link(o);o.parent=root_obj;o.scale=scale
        uv=o.data.uv_layers.active;uv.name="Coating UV";detail=o.data.uv_layers.new(name="Detail UV")
        detail.uv[0].vector=(.15,.35);o.data.uv_layers.active=uv;uv.active_render=True
        o.data.edges[0].use_seam=True
        return o
    target=block("Timber specimen",(.35,.8,1.2),(.9,.08,.6))
    target["witness"]="preserve target data"
    target.data.materials.append(other);target.data.materials.append(original)
    for i,q in enumerate(target.data.polygons):q.material_index=i%2
    target.active_material_index=0
    vg=target.vertex_groups.new(name="Preserved weights");vg.add([0,2],.41,"REPLACE")
    attr=target.data.attributes.new("Witness wear","FLOAT","POINT");attr.data[0].value=.37
    sibling=block("Protected frame",(1.6,-.4,.5),(.2,.4,.7));sibling.data.materials.append(original)
    sibling.data.materials.append(other)
    for i,q in enumerate(sibling.data.polygons):q.material_index=i%2
    bpy.ops.object.camera_add(location=(3,-4,2));sc.camera=bpy.context.object;sc.camera.name="Protected camera";sc.camera.data.lens=55
    bpy.ops.object.light_add(type="AREA",location=(2,1,3));bpy.context.object.name="Protected area";bpy.context.object.data.energy=225
    bpy.context.view_layer.update()
    def save(name):
        p=root/name
        need(bpy.ops.wm.save_as_mainfile(filepath=str(p),compress=True,copy=True,relative_remap=False)=={"FINISHED"},"Save fixture")
    bpy.context.preferences.filepaths.save_version=0
    write(root/"expected.json",witness());save("source.blend")
    slot=target.material_slots[1];slot.link="OBJECT";slot.material=original
    write(root/"expected-object.json",witness());save("source-object.blend")
    slot=target.material_slots[1];slot.link="DATA";slot.material=None
    write(root/"expected-empty.json",witness());save("source-empty.blend")
    slot.material=original
    shared=target.copy();shared.name="Shared reject";timber.objects.link(shared);save("shared.blend");bpy.data.objects.remove(shared,do_unlink=True)
    before=[q.material_index for q in target.data.polygons]
    for q in target.data.polygons:q.material_index=0
    save("unused.blend")
    for q,i in zip(target.data.polygons,before):q.material_index=i
    editor=sc.sequence_editor or sc.sequence_editor_create()
    strip=editor.strips.new_effect("Actual unsupported sequence",type="COLOR",channel=1,frame_start=1,length=12)
    need(len(editor.strips_all)==1,"Negative fixture lacks actual strip")
    save("timeline.blend");editor.strips.remove(strip)
    im.unpack(method="REMOVE");save("loose.blend")

def make_library(root):
    """Use the actual Cycles maps, then the official editable finish builder."""
    HERE=Path(__file__).resolve().parents[2]
    sys.dont_write_bytecode=True;sys.path.insert(0,str(HERE/"tools"))
    from surface_workflow.tiling.worker import _build
    from surface_workflow.tiling import controls
    from surface_workflow import builtin_library
    bpy.ops.wm.read_factory_settings(use_empty=True)
    src=root/"real-pbr-maps";recipe=json.loads((src/"manifest.json").read_bytes())["recipe"]
    mat=_build(recipe,src);controls.equip(mat,recipe)
    builtin_library._validate(mat);actual,gains=controls.state(mat)
    need(actual==recipe and set(gains)=={"roughness","metallic"} and all(v==1 for v in gains.values()),
         "Expected actual editable fixture")
    maps={k:h(mat.node_tree.nodes[k].image.packed_file.data) for k in recipe["maps"]}
    need(maps=={k:v["sha256"] for k,v in recipe["maps"].items()},"Real projected maps changed")
    lib=root/"library"/"material.blend"
    bpy.data.libraries.write(str(lib),{mat},fake_user=True,path_remap="NONE",compress=True)
    write(root/"library"/"index.json",dict(schema=builtin_library.SCHEMA,items=[
        dict(id="periodic-fixture",name=mat.name,material=mat.name,file=lib.name,version="1",category="public-fixture",sha256=file_sha(lib))]))
    write(root/"library-proof.json",dict(maps=maps,gains=gains,library_sha256=file_sha(lib),
        source_manifest_sha256=file_sha(src/"manifest.json"),operator="official _build + controls.equip"))

def check(root,repeat=False):
    need({p.name for p in root.iterdir()}=={"receiver.blend","expected.json","maps.json"},"Independent reader received extra source")
    need(bpy.ops.wm.open_mainfile(filepath=str(root/"receiver.blend"),load_ui=False,use_scripts=False)=={"FINISHED"},"Reopen actual receiver")
    expected=json.loads((root/"expected.json").read_bytes())
    if repeat:expected["objects"]["Protected frame"]["slots"][0]["material"]="SECOND"
    # JSON round-trip both sides so tuple/list forms are unambiguous.
    need(json.loads(json.dumps(witness(repeat)))==expected,"Independent source geometry/placement/material witness changed")
    target=bpy.context.scene.objects["Timber specimen"];m=target.material_slots[1].material
    if target.material_slots[1].link=="OBJECT":
        need(target.data.materials[1].name=="Original finish","Original DATA backing changed")
    need(target.active_material_index==0 and m and m.asset_data and m.get("surface_builtin_id")=="periodic-fixture",
        "Wrong explicit target assignment")
    need(not bpy.data.libraries and not bpy.data.texts,"External library or script introduced")
    maps=json.loads((root/"maps.json").read_bytes())
    for k,key in maps.items():
        im=m.node_tree.nodes[k].image
        need(im and im.packed_file and h(im.packed_file.data)==key,"Wrong independently reopened library map: "+k)
        need(im.colorspace_settings.name==("sRGB" if k=="base_color" else "Non-Color"),"Wrong channel role")
    nn=next(n for n in m.node_tree.nodes if n.type=="NORMAL_MAP")
    need(nn.space=="TANGENT" and nn.convention=="OPENGL" and not m.node_tree.nodes["ao"].outputs[0].is_linked,
         "Actual normal or AO changed")
    two=None
    if repeat:
        second=bpy.context.scene.objects["Protected frame"].material_slots[0].material
        need(second and second!=m and second.asset_data and second.get("surface_builtin_id")=="periodic-fixture",
             "Second application did not create its own editable material")
        for k,h0 in maps.items():
            im=second.node_tree.nodes[k].image
            need(im and im.packed_file and h(im.packed_file.data)==h0 and
                im.colorspace_settings.name==("sRGB" if k=="base_color" else "Non-Color"),
                "Second material lost actual library map or role "+k)
        nn2=next(n for n in second.node_tree.nodes if n.type=="NORMAL_MAP")
        need(nn2.space=="TANGENT" and nn2.convention=="OPENGL" and not second.node_tree.nodes["ao"].outputs[0].is_linked,
             "Second material normal or AO changed")
        a=m.node_tree.nodes["Finish | roughness"].inputs[1];b=second.node_tree.nodes["Finish | roughness"].inputs[1]
        old_a,old_b=a.default_value,b.default_value
        need(old_a==old_b==1,"Original or new control value was changed")
        b.default_value=.37
        need(abs(b.default_value-.37)<1e-6 and a.default_value==old_a,"Second control changed first material")
        b.default_value=old_b
        two=dict(first=m.name,second=second.name,controls_independent=True,maps_second=maps)
    write(root/"verified.json",dict(actual_objects=len(bpy.context.scene.objects),maps=maps,
        independent_geometry_uv_material_scene_exact=True,target=target.name,slot=1,repeat=two,
        original_embedded_image=witness()["images"],source_library_absent=True))
    print("INDEPENDENT_CATALOG_PROJECT",json.dumps(json.loads((root/"verified.json").read_bytes())),flush=True)

need(bpy.app.version==(5,3,0) and bpy.app.build_hash==b"02f0899d78e3" and bpy.app.background
     and not bpy.app.online_access and not bpy.context.preferences.filepaths.use_scripts_auto_execute,"Wrong Blender")
mode,out=sys.argv[sys.argv.index("--")+1:]
if mode=="create":generate(Path(out))
elif mode=="check":check(Path(out))
elif mode=="check-repeat":check(Path(out),True)
elif mode=="library":make_library(Path(out))
else:raise ValueError("Invalid operation")
