# SPDX-License-Identifier: GPL-3.0-or-later
"""Read the supported static project state; every old slot except one is frozen."""
import hashlib, math
import bpy
import numpy as np
from surface_workflow.jobs import digest,require
from surface_workflow.host.isolation import check_target
from surface_workflow import builtin_library
from surface_workflow.tiling import controls

def scalar(x):
    if x is None or type(x) in (bool,int,str):return x
    if isinstance(x,float):require(math.isfinite(x),"Nonfinite project property");return x
    if isinstance(x,bpy.types.ID):return [x.id_type,x.name]
    if hasattr(x,"to_dict"):return {str(k):scalar(v) for k,v in x.to_dict().items()}
    if isinstance(x,dict):return {str(k):scalar(v) for k,v in x.items()}
    if isinstance(x,set):return sorted(scalar(v) for v in x)
    return [scalar(v) for v in x]

def properties(x,skip=()):
    data={}
    for p in x.bl_rna.properties:
        k=p.identifier
        if p.is_readonly or k in skip or p.type not in {"BOOLEAN","INT","FLOAT","STRING","ENUM"}:continue
        data[k]=scalar(getattr(x,k))
    return data

def custom(x):
    return {k:scalar(x[k]) for k in sorted(x.keys())} if hasattr(x,"keys") else {}

def fields(items,key,width=1,dtype=np.int32):
    a=np.empty(len(items)*width,dtype=dtype)
    if a.size:items.foreach_get(key,a)
    if np.issubdtype(a.dtype,np.floating):require(np.isfinite(a).all(),"Nonfinite geometry")
    return dict(count=len(items),width=width,sha256=hashlib.sha256(a.tobytes()).hexdigest())

def mesh_hash(m):
    attrs={}
    kinds={"FLOAT":("value",1,np.float32),"INT":("value",1,np.int32),"INT8":("value",1,np.int32),
           "BOOLEAN":("value",1,np.bool_),"INT32_2D":("value",2,np.int32),"INT16_2D":("value",2,np.int32),"FLOAT_VECTOR":("vector",3,np.float32),"FLOAT2":("vector",2,np.float32),
           "FLOAT_COLOR":("color",4,np.float32),"BYTE_COLOR":("color",4,np.float32)}
    for attr in m.attributes:
        require(attr.data_type in kinds,"Unsupported mesh attribute: "+attr.name)
        key,width,typ=kinds[attr.data_type]
        attrs[attr.name]=dict(domain=attr.domain,type=attr.data_type,value=fields(attr.data,key,width,typ))
    return dict(vertices=fields(m.vertices,"co",3,np.float32),edge_vertices=fields(m.edges,"vertices",2),
        edge_seams=fields(m.edges,"use_seam",dtype=np.bool_),edge_sharp=fields(m.edges,"use_edge_sharp",dtype=np.bool_),
        loop_vertex=fields(m.loops,"vertex_index"),loop_edge=fields(m.loops,"edge_index"),
        face_start=fields(m.polygons,"loop_start"),face_len=fields(m.polygons,"loop_total"),
        face_slot=fields(m.polygons,"material_index"),face_smooth=fields(m.polygons,"use_smooth",dtype=np.bool_),
        normals=fields(m.corner_normals,"vector",3,np.float32),custom_normals=m.has_custom_normals,
        uv={q.name:dict(values=fields(q.uv,"vector",2,np.float32),active=q.active,render=q.active_render,clone=q.active_clone)
            for q in m.uv_layers},attributes=attrs,custom=custom(m))

# Supported existing, ordinary Blender shader trees (excluding arbitrary groups,
# scripts, animated nodes, and nodes with complex external data).
NODE_TYPES={"BSDF_PRINCIPLED","OUTPUT_MATERIAL","BACKGROUND","OUTPUT_WORLD","EMISSION","OUTPUT_LIGHT","TEX_IMAGE","TEX_COORD",
            "UVMAP","MAPPING","NORMAL_MAP","BUMP","VALUE","RGB","MATH","VECT_MATH","MIX_RGB","MIX",
            "SEPARATE_COLOR","COMBINE_COLOR","REROUTE","FRAME","TEX_NOISE","TEX_CHECKER","TEX_GRADIENT"}
def node_tree(tree,extra=()):
    if not tree:return None
    require(not tree.library and not tree.animation_data,"Linked/animated original nodes")
    rows={}
    for n in tree.nodes:
        require(n.type in NODE_TYPES or n.type in extra,"Unsupported protected node: "+n.type)
        def sockets(seq):
            return [[q.identifier,q.name,q.type,scalar(getattr(q,"default_value",None))] for q in seq]
        # Runtime state (selected node, calculated dimensions) may be rebuilt on
        # headless open. Node configuration, placement and all socket values are not.
        row=dict(type=n.bl_idname,props=properties(n,{"select","dimensions","location_absolute"}),custom=custom(n),
                 parent=n.parent.name if n.parent else None,inputs=sockets(n.inputs),outputs=sockets(n.outputs))
        for k in ("image","object"):
            if hasattr(n,k):row[k]=scalar(getattr(n,k))
        for k in ("texture_mapping","color_mapping","image_user"):
            if hasattr(n,k):
                inner=getattr(n,k)
                row[k]=properties(inner)
                # A non-default colour ramp is not silently omitted.
                if hasattr(inner,"use_color_ramp"):require(not inner.use_color_ramp,"Unsupported original color ramp")
        rows[n.name]=row
    links=sorted([l.from_node.name,l.from_socket.identifier,l.to_node.name,l.to_socket.identifier,l.is_muted,l.is_valid] for l in tree.links)
    return dict(nodes=rows,links=links,custom=custom(tree))

def material(m):
    # The previous invocation's exact native editable Surface graph can be
    # protected on the next invocation. Only this validated subset gets
    # additional native Surface node kinds; arbitrary node groups and
    # arbitrary third-party node types remain rejected.
    surface=None;extra=()
    if m.get(controls.META):
        builtin_library._validate(m);recipe,gains=controls.state(m)
        channels={}
        for k,row in recipe["maps"].items():
            im=m.node_tree.nodes[k].image
            require(im and im.packed_file and len(im.packed_files)==1,"Previous Surface map not packed")
            h=hashlib.sha256(im.packed_file.data).hexdigest()
            require(h==row["sha256"] and im.colorspace_settings.name==("sRGB" if k=="base_color" else "Non-Color"),
                "Previous Surface map bytes or role changed")
            channels[k]=h
        surface=dict(recipe=recipe,gains=gains,maps=channels)
        extra=("TANGENT","DISPLACEMENT","MAP_RANGE")
    state=dict(props=properties(m,{"use_fake_user","use_extra_user","name"}),fake=m.use_fake_user,
               custom=custom(m),tree=node_tree(m.node_tree,extra))
    if surface is not None:state["surface"]=surface
    return digest(state)

def image(im):
    require(im.source=="FILE" and len(im.packed_files)==1 and im.packed_file and im.packed_file.size>0 and not im.is_dirty,
            "Original image must be packed FILE: "+im.name)
    return dict(digest=hashlib.sha256(im.packed_file.data).hexdigest(),path=im.filepath,packed_path=im.packed_files[0].filepath,
        interpretation=im.colorspace_settings.name,props=properties(im,{"name","use_fake_user","use_extra_user"}),
        fake=im.use_fake_user,custom=custom(im))

def name_or_none(v):return v.name if v else None

def sequence_state(sc):
    ed=sc.sequence_editor
    if ed is None:return None
    require(not ed.strips_all and not ed.meta_stack and ed.active_strip is None,"Unsupported populated sequence timeline")
    return dict(props=properties(ed),channels=[properties(c) for c in ed.channels])

def scene_state(sc):
    return dict(name=sc.name,props=properties(sc,{"name","frame_current"}),frame=sc.frame_current,
        camera=name_or_none(sc.camera),world=name_or_none(sc.world),unit=properties(sc.unit_settings),empty_sequence=sequence_state(sc),
        render=properties(sc.render),image_settings=properties(sc.render.image_settings),
        cycles={k:scalar(getattr(sc.cycles,k)) for k in ("samples","device")},view=properties(sc.view_settings),custom=custom(sc),
        layers={v.name:dict(props=properties(v),override=name_or_none(v.material_override)) for v in sc.view_layers})

def eligible():
    sc=bpy.context.scene
    require(len(bpy.data.scenes)==1 and len(sc.view_layers)==1 and not sc.render.use_simplify
        and not any(v.material_override for v in sc.view_layers),"Supported one static scene without material override")
    forbidden=("libraries","texts","actions","node_groups","movieclips","sounds","volumes","armatures","curves",
               "particles","lattices","metaballs","grease_pencils")
    occupied={name:len(getattr(bpy.data,name,())) for name in forbidden if len(getattr(bpy.data,name,()))}
    require(not occupied,"Unsupported linked, animated or non-static project data: "+str(occupied))
    # Blender's ordinary empty startup workspaces may manufacture an Editing
    # container with default channels, without a single VSE strip. Preserve
    # that empty container and its settings; still reject all actual strips.
    sequence_state(sc)
    require(not sc.compositor_effects,"Unsupported populated compositor effects")
    require(len(bpy.data.objects)<=256 and len(bpy.data.materials)<=128 and len(bpy.data.images)<=64,
        "Static project exceeds supported object/material/image limit")
    require(sum(len(m.vertices)+len(m.loops) for m in bpy.data.meshes)<=4_000_000,"Static mesh budget exceeded")
    for id in bpy.data.user_map():
        require(not id.library and not id.override_library and not getattr(id,"animation_data",None),
            "Linked, overridden or animated data")
    for o in bpy.data.objects:
        require(o.type in {"MESH","EMPTY","CAMERA","LIGHT"} and o.instance_type=="NONE" and not o.instance_collection
                and not o.constraints and not o.modifiers and not o.particle_systems and o.mode=="OBJECT",
                "Unsupported dynamic or instanced object: "+o.name)
        if o.type=="MESH":require(not o.data.shape_keys,"Unsupported shape keys")

def target(spec):
    o=bpy.context.scene.objects.get(spec["object"])
    i=spec["slot"]
    require(o is not None and o.type=="MESH" and 0<=i<len(o.material_slots),"Target object/slot missing")
    check_target(o,i)
    uv=o.data.uv_layers.active
    require(uv and any(v.active_render for v in o.data.uv_layers),"Target needs active render UV")
    require(uv.active_render,"Active and render UV must match for the library")
    o.data.calc_loop_triangles();count=0
    for tri in o.data.loop_triangles:
        if o.data.polygons[tri.polygon_index].material_index!=i:continue
        count+=1;a,b,c=[uv.uv[x].vector for x in tri.loops]
        require(abs((b.x-a.x)*(c.y-a.y)-(b.y-a.y)*(c.x-a.x))>1e-12,"Degenerate target UV")
    require(count>0,"Target has no UV triangles")
    return o,o.material_slots[i]

def snapshot(spec,original=None,verified_transient_libraries=()):
    bpy.context.view_layer.update()
    if original is None:
        require(not verified_transient_libraries,"No pre-existing transient libraries allowed")
        eligible()
    else:
        # Same restrictions except new library images/groups permitted. Old
        # IDs are fully compared; appended asset is checked independently.
        require(set(bpy.data.libraries)==set(verified_transient_libraries) and not bpy.data.texts and not bpy.data.actions,
                "Unexpected library, text or action after assignment/reopen")
    o,slot=target(spec)
    old_mats=set(m.name for m in bpy.data.materials) if original is None else set(original["materials"])
    old_ims=set(im.name for im in bpy.data.images) if original is None else set(original["images"])
    require(old_mats<=set(bpy.data.materials.keys()) and old_ims<=set(bpy.data.images.keys()),"Lost protected material/image")
    objs={}
    for obj in bpy.data.objects:
        v=dict(type=obj.type,data=name_or_none(obj.data),parent=name_or_none(obj.parent),parent_type=obj.parent_type,
            collections=sorted(c.name for c in obj.users_collection),world=[list(r) for r in obj.matrix_world],
            basis=[list(r) for r in obj.matrix_basis],parent_inverse=[list(r) for r in obj.matrix_parent_inverse],
            props=properties(obj,{"name","active_material_index"}),active_slot=obj.active_material_index,custom=custom(obj))
        if obj.type=="MESH":
            v["groups"]={g.name:dict(index=g.index,lock=g.lock_weight) for g in obj.vertex_groups}
            v["weights"]=digest([[vert.index,[(g.group,g.weight) for g in vert.groups]] for vert in obj.data.vertices if vert.groups])
            v["slots"]=[]
            for j,ref in enumerate(obj.material_slots):
                r=dict(link=ref.link)
                if not (obj==o and j==spec["slot"]):r["material"]=name_or_none(ref.material)
                if ref.link=="OBJECT":r["data_backing"]=name_or_none(obj.data.materials[j])
                v["slots"].append(r)
        elif obj.data:
            v["data_props"]=dict(props=properties(obj.data,{"name"}),custom=custom(obj.data))
            if obj.type=="CAMERA":
                v["data_props"]["dof"]=dict(props=properties(obj.data.dof),focus=name_or_none(obj.data.dof.focus_object))
            if obj.type=="LIGHT":
                tree=obj.data.node_tree
                # Blender 5.3 always uses nodes for its ordinary native lights.
                # Preserve and inspect the actual default light graph instead
                # of testing the deprecated always-true use_nodes property.
                require(not tree or all(n.type in {"EMISSION","OUTPUT_LIGHT"} for n in tree.nodes),
                        "Unsupported complex original light node tree")
                v["data_props"]["tree"]=node_tree(tree)
        objs[obj.name]=v
    collections={c.name:dict(objects=sorted(o.name for o in c.objects),children=sorted(a.name for a in c.children),
        props=properties(c,{"name"}),custom=custom(c)) for c in bpy.data.collections}
    master=bpy.context.scene.collection
    collections["__scene_master__"]=dict(objects=sorted(o.name for o in master.objects),children=sorted(c.name for c in master.children),custom=custom(master))
    result=dict(scene=scene_state(bpy.context.scene),objects=objs,collections=collections,
        meshes={m.name:mesh_hash(m) for m in bpy.data.meshes},
        materials={k:material(bpy.data.materials[k]) for k in sorted(old_mats)},
        images={k:image(bpy.data.images[k]) for k in sorted(old_ims)},
        worlds={w.name:dict(props=properties(w,{"name"}),tree=node_tree(w.node_tree),custom=custom(w)) for w in bpy.data.worlds})
    return result
