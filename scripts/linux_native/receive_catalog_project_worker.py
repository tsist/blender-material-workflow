# SPDX-License-Identifier: GPL-3.0-or-later
"""Two isolated offline Blender invocations; no UI, no original path opened."""
import hashlib,json,sys
from pathlib import Path
import bpy

HERE=Path(__file__).resolve().parent
sys.dont_write_bytecode=True
sys.path[:0]=[str(HERE),str(HERE.parents[1]/"tools")]
from surface_workflow import builtin_library
from surface_workflow.jobs import require,sha,encode,digest
from surface_workflow.tiling import controls
from receive_catalog_project_state import snapshot,target

require(bpy.app.version==(5,3,0) and bpy.app.build_hash==b"02f0899d78e3" and bpy.app.background
        and not bpy.app.online_access and not bpy.context.preferences.filepaths.use_scripts_auto_execute,"Exact offline Blender 5.3.0 required")
mode,folder=sys.argv[sys.argv.index("--")+1:];d=Path(folder);pack=d/"pack";file=d/"receiver.blend"
spec=json.loads((d/"selected.json").read_bytes());row=spec["row"]

def read_asset(mat):
    require(mat and mat.asset_data and not mat.library and mat.get("surface_builtin_id")==row["id"]
            and mat.get("surface_builtin_sha256")==row["sha256"],"Wrong appended library material")
    builtin_library._validate(mat)
    require(controls.META in mat,"Selected material lacks native Surface finish controls")
    recipe,gains=controls.state(mat)
    maps={}
    for k,info in recipe["maps"].items():
        im=mat.node_tree.nodes[k].image
        require(im and im.packed_file and len(im.packed_files)==1,"Missing appended packed "+k)
        key=hashlib.sha256(im.packed_file.data).hexdigest()
        require(key==info["sha256"] and im.colorspace_settings.name==("sRGB" if k=="base_color" else "Non-Color"),
                "Wrong packed bytes or color role: "+k)
        maps[k]=key
    # Native graph fingerprint and exact channel roles come from controls.state.
    # The temporary editability check intentionally does not save any changes.
    for k,old in gains.items():
        pin=mat.node_tree.nodes[controls.CONTROL+k].inputs[1]; now=.25 if old!=.25 else .5
        pin.default_value=now;require(controls.state(mat)[1][k]==now,"Material control not editable");pin.default_value=old
    require(controls.state(mat)==(recipe,gains),"Controls did not restore")
    return dict(name=mat.name,asset_id=row["id"],asset_sha256=row["sha256"],recipe_sha256=digest(recipe),
        maps=maps,controls=gains,linked=False)

def compare(before,after,where):
    def first(a,b,path):
        if type(a)!=type(b):return path+" (type)"
        if isinstance(a,dict):
            if set(a)!=set(b):return path+" (keys)"
            for k in sorted(a):
                if a[k]!=b[k]:return first(a[k],b[k],path+"."+k)
        elif isinstance(a,list):
            if len(a)!=len(b):return path+" (length)"
            for i,(x,y) in enumerate(zip(a,b)):
                if x!=y:return first(x,y,path+"["+str(i)+"]")
        return path
    require(before==after,"Protected project changed "+where+": "+first(before,after,"state"))

def inspect_append_provenance():
    # A local append can leave the temporary source Library ID during this
    # process, even when every imported datablock is native/local. The original
    # source was proven library/text/action-free before the append.
    user_map=bpy.data.user_map()
    all_ids=set(user_map)
    for owners in user_map.values():all_ids.update(owners)
    all_ids.update(bpy.data.materials);all_ids.update(bpy.data.images);all_ids.update(bpy.data.node_groups)
    foreign=[(b.id_type,b.name) for b in all_ids if b.library or b.override_library]
    texts=[dict(name=t.name,users=t.users,module=t.use_module,external=bool(t.filepath)) for t in bpy.data.texts]
    actions=[dict(name=t.name,users=t.users) for t in bpy.data.actions]
    libraries=list(bpy.data.libraries)
    require(not texts and not actions and not foreign and len(libraries)<=1,
        "Unexpected append dependencies: "+str(dict(texts=texts,actions=actions,linked_ids=foreign,
            library_count=len(libraries))))
    profile=(d/"profile-assign").resolve()
    reports=[]
    for lib in libraries:
        path=Path(bpy.path.abspath(lib.filepath)).resolve()
        owners=sorted((u.id_type,u.name) for u in user_map.get(lib,()))
        safe_staging=(path.name=="material.blend" and path.parent.parent==profile
                      and path.parent.name.startswith("surface-library-") and not path.exists())
        direct=sorted((u.id_type,u.name) for u in lib.users_id)
        archive=bool(lib.is_archive or lib.archive_libraries or lib.archive_parent_library)
        packed=lib.packed_file is not None
        data=dict(name=lib.name,users=lib.users,actual_owners=owners,library_users_id=direct,
                  fake=lib.use_fake_user,parent=lib.parent is not None,archive=archive,
                  packed=packed,verified_disposed_stage=safe_staging)
        # Exact Blender 5.3 source: readfile.cc calls id_us_ensure_real when
        # allocating a Library, and lib_id.cc makes the empty runtime count
        # one. writefile.cc omits a normal unused, unpacked library on save.
        # Do not remove an ID, change its users or force any unlink. The
        # independently reopened candidate must actually have no Library.
        require(safe_staging and lib.users==1 and not owners and not direct and not archive and
                not packed and not lib.use_fake_user and lib.parent is None,
                "Unexpected live/foreign append library: "+str(data))
        data["disposition"]="normal save, then strict independent no-library verification"
        reports.append(data)
    return tuple(libraries),reports

def open_blend(p):
    require(bpy.ops.wm.open_mainfile(filepath=str(p),load_ui=False,use_scripts=False)=={"FINISHED"},"Blender project open failed")

if mode=="assign":
    source=d/"source.blend"
    require(sha(source)==spec["source_sha256"],"Project snapshot changed")
    open_blend(source)
    before=snapshot(spec);obj,slot=target(spec);old=slot.material;link=slot.link
    require((old.name if old else None)==spec["expected_material"],"Expected material slot changed")
    # A formerly assigned, non-fake-user material can disappear on native save
    # if it was used only by this slot. Refuse this rather than silently drop
    # or modify it. The operator may retain it in a separate trusted copy.
    require(not old or old.use_fake_user or old.users>1,"Old target material would become unretained on save")
    original=set(m.name for m in bpy.data.materials)
    mat=builtin_library.use_asset(row["id"],root=pack,obj=obj,slot=spec["slot"],
                                 reuse=False,expected_sha256=row["sha256"])
    slot=obj.material_slots[spec["slot"]]
    require(slot.link==link and slot.material==mat and mat.name not in original
            and set(bpy.data.materials.keys())-original=={mat.name},"Only one new exact asset may be appended")
    info=read_asset(mat)
    temporary,residue=inspect_append_provenance()
    require(read_asset(mat)==info,"Inspecting append origin altered actual asset")
    compare(before,snapshot(spec,before,temporary),"during assignment")
    require(sha(source)==spec["source_sha256"],"Project snapshot changed")
    (d/"before.json").write_bytes(encode(before))
    (d/"assigned.json").write_bytes(encode(dict(material=info,link=link,transient_append_libraries=residue)))
    bpy.context.preferences.filepaths.save_version=0
    require(bpy.ops.wm.save_as_mainfile(filepath=str(file),compress=True,relative_remap=False,copy=True)=={"FINISHED"},"Could not save new copy")
elif mode=="check":
    require(not(d/"source.blend").exists() and not(pack/"index.json").exists() and not(pack/row["file"]).exists(),
            "Loose staged source or library still available")
    before=json.loads((d/"before.json").read_bytes());expected=json.loads((d/"assigned.json").read_bytes())
    open_blend(file)
    obj,slot=target(spec)
    require(slot.link==expected["link"] and set(bpy.data.materials.keys())-set(before["materials"])=={expected["material"]["name"]},
            "Wrong independently reopened assignment")
    info=read_asset(slot.material)
    require(info==expected["material"],"Appended material or packed maps changed on independent reopen")
    actual=snapshot(spec,before)
    compare(before,actual,"on independent reopen")
    proof=dict(independent_reopen=True,protected_unchanged=True,source_sha256=spec["source_sha256"],
        candidate_sha256=sha(file),protected_state_sha256=digest(before),object=spec["object"],slot=spec["slot"],
        old_material=spec["expected_material"],slot_link=slot.link,new_material=info,
        protected_counts={k:len(before[k]) for k in ("objects","meshes","collections","materials","images","worlds")},
        active_uv=obj.data.uv_layers.active.name,assigned_faces=sum(p.material_index==spec["slot"] for p in obj.data.polygons),
        loose_stage_removed=True,transient_append_libraries=expected["transient_append_libraries"])
    (d/"verified.json").write_bytes(encode(proof))
else:raise ValueError("Invalid worker mode")
