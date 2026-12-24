# SPDX-License-Identifier: GPL-3.0-or-later
"""Fixed offline worker: project from the supplied high mesh onto the supplied UV low, not a generated plane."""
import hashlib,json,os,struct,sys
from pathlib import Path
import bpy,numpy as np
HERE=Path(__file__).resolve().parent;sys.path[:0]=[str(HERE),str(HERE.parents[1]/"tools")]
from mesh_pair_input import need,parse
from mesh_pair_uv_islands import SCHEMA,island_layout,expected_rows,certify
from surface_workflow.tiling.cycles import _pixels
from surface_workflow.tiling.cycles_png import write_png
from surface_workflow.tiling.cycles_signals import inspect
from surface_workflow.jobs import sha,encode
mode,rd=sys.argv[sys.argv.index("--")+1:];d=Path(rd)
need(bpy.app.version==(5,3,0) and bpy.app.build_hash==b"02f0899d78e3" and bpy.app.background and not bpy.app.online_access
     and not bpy.context.preferences.filepaths.use_scripts_auto_execute,"Expected exact offline Blender 5.3.0")
def geom(mesh,with_seams=False):
    import hashlib
    h=hashlib.sha256()
    for v in mesh.vertices:h.update(struct.pack("<3f",*v.co))
    for f in mesh.polygons:
        h.update(bytes((len(f.vertices),int(f.use_smooth))));h.update(struct.pack("<"+"I"*len(f.vertices),*f.vertices))
    layer=mesh.uv_layers.active
    if layer:
        for q in layer.uv:h.update(struct.pack("<2f",*q.vector))
    if with_seams:
        for edge in sorted(tuple(sorted(e.vertices[:])) for e in mesh.edges if e.use_seam):
            h.update(struct.pack("<2I",*edge))
    return h.hexdigest()
if mode=="bake":
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc=bpy.context.scene;sc.render.engine="CYCLES";sc.cycles.device="CPU";sc.cycles.seed=13
    req=json.loads((d/"request.json").read_bytes());n=req["resolution"];multi=req["schema"]==SCHEMA
    if multi:layout=json.loads((d/"uv-layout.json").read_bytes())
    sc.cycles.samples=req["samples"];sc.cycles.use_adaptive_sampling=False;sc.cycles.use_denoising=False
    objs={}
    for k in ("high","low"):
        v,t,f,ft=parse((d/(k+".obj")).read_bytes(),k=="low",rect_islands=multi and k=="low")
        if multi and k=="low":need(island_layout(v,t,f,ft,n,req["uv_padding_px"])==layout,"UV layout changed")
        me=bpy.data.meshes.new(k);me.from_pydata(v,[],f)
        need(not me.validate() and len(me.polygons)==len(f),"OBJ polygons changed on import")
        for poly in me.polygons:poly.use_smooth=True
        if k=="low":
            uv=me.uv_layers.new(name="BakeUV");uv.active_render=True
            for poly,indices in zip(me.polygons,ft,strict=True):
                for i,u in zip(poly.loop_indices,indices,strict=True):uv.uv[i].vector=t[u]
            if multi:
                seam_set={tuple(e) for e in layout["seam_edges"]}
                for e in me.edges:
                    e.use_seam=tuple(sorted(e.vertices[:])) in seam_set
                need(sum(e.use_seam for e in me.edges)==len(seam_set),"Could not mark real UV seams")
            me.calc_tangents(uvmap="BakeUV")
            need(all(abs(q.bitangent_sign)==1 and q.bitangent_sign>0 for q in me.loops),"Invalid or mirrored tangent basis")
            me.free_tangents()
        me.update();ob=bpy.data.objects.new(k,me);sc.collection.objects.link(ob);objs[k]=ob
        mat=bpy.data.materials.new(k+" material");mat.use_nodes=True;me.materials.append(mat)
    high,low=objs["high"],objs["low"];low.visible_shadow=False
    bpy.context.view_layer.update();high.select_set(True);low.select_set(True);bpy.context.view_layer.objects.active=low
    need(set(bpy.context.selected_objects)=={high,low},"Wrong projection selection")
    lowmat=low.data.materials[0];highmat=high.data.materials[0]
    r=dict(mode="projection",resolution=n,uv="BakeUV",margin=0,cage_extrusion=req["cage_m"],ray_distance=req["ray_distance_m"])
    routes=[inspect(highmat,{})];counts={};maps={}
    if multi:
        # Blender's actual margin-zero bake may conservatively rasterize a
        # boundary pixel. Independently calibrate only the selected low mesh's
        # footprint with the identical UV and an actual white EMIT bake, not
        # a generated UV mask or an inferred edge allowance.
        high.select_set(False)
        need(set(bpy.context.selected_objects)=={low},"Wrong standalone low footprint selection")
        footprint,kind=_pixels(dict(r,mode="material"),"coverage",lowmat,[inspect(lowmat,{})])
        need(kind=="EMIT","Low footprint must be an actual native EMIT pass")
        for row in footprint:
            need(not np.any((row[:,0]>.5)&(row[:,3]<=.5)),"Uncovered white low footprint pixel")
        # The last ndarray view would retain the complete previous native
        # bake buffer while the next pass allocates its own buffer.
        del row
        write_png(d/"native-footprint.png","coverage",footprint)
        maps["native-footprint.png"]=sha(d/"native-footprint.png")
        del footprint
        high.select_set(True)
        need(set(bpy.context.selected_objects)=={high,low},"Wrong high-to-low selection")
    for k in ("coverage","normal","ao"):
        rgba,kind=_pixels(r,k,lowmat,routes)
        if multi:
            # Check the actual active domain in rows; unoccupied samples in
            # normal and AO remain untouched. Raw high coverage is preserved.
            hit=0 if k=="coverage" else hit
            missing=0
            for y,wanted in enumerate(expected_rows(layout)):
                row=rgba[y];need(np.isfinite(row).all(),"Nonfinite "+k)
                chosen=np.frombuffer(wanted,dtype=np.uint8).astype(bool)
                if k=="coverage":
                    white=row[:,0]>.5
                    need(not np.any(white&(row[:,3]<=.5)),"Uncovered white high projection pixel")
                    actual=white&(row[:,3]>.5)
                    hit+=int(np.count_nonzero(actual))
                    missing+=int(np.count_nonzero(chosen&~actual))
                elif chosen.any():
                    need(float(row[:,3][chosen].min())>.5,"Missing "+k+" texel in an actual UV island")
            del row
            if k=="coverage":
                need(missing==0,f"INCOMPLETE_ISLAND_PROJECTION: missing={missing}")
                write_png(d/"native-coverage.png","coverage",rgba)
                maps["native-coverage.png"]=sha(d/"native-coverage.png")
                rasterization=certify(d/"native-coverage.png",d/"native-footprint.png",layout,output=d/"coverage.png")
                need(hit==rasterization["native_high_hit"],"Native alpha/PNG coverage count differs")
            else:write_png(d/(k+".png"),k,rgba)
        else:
            need(np.isfinite(rgba).all(),"Nonfinite "+k)
            if k=="coverage":
                hit=int(np.count_nonzero((rgba[...,0]>.5)&(rgba[...,3]>.5)))
                need(hit==n*n,f"INCOMPLETE_PAIR_PROJECTION: hit={hit}/{n*n}")
            else:need(float(rgba[...,3].min())>.5,"Missing "+k+" texel")
            write_png(d/(k+".png"),k,rgba)
        maps[k+".png"]=sha(d/(k+".png"));del rgba
    high_count=len(high.data.polygons);bpy.data.objects.remove(high,do_unlink=True)
    obj=low;tree=lowmat.node_tree;bsdf=next(z for z in tree.nodes if z.type=="BSDF_PRINCIPLED")
    uvnode=tree.nodes.new("ShaderNodeUVMap");uvnode.uv_map="BakeUV"
    for k in ("normal","ao"):
        tex=tree.nodes.new("ShaderNodeTexImage");im=bpy.data.images.load(str(d/(k+".png")),check_existing=False)
        im.colorspace_settings.name="Non-Color";im.pack();im.filepath="//maps/"+k+".png";im.packed_files[0].filepath=im.filepath
        tex.name=k;tex.image=im;tree.links.new(uvnode.outputs["UV"],tex.inputs["Vector"])
        if k=="normal":
            normal=tree.nodes.new("ShaderNodeNormalMap");normal.space="TANGENT";normal.convention="OPENGL";normal.uv_map="BakeUV"
            tree.links.new(tex.outputs['Color'],normal.inputs['Color']);tree.links.new(normal.outputs['Normal'],bsdf.inputs['Normal'])
        else:tex.label="Geometric AO (independent, not multiplied into base colour)"
    low.visible_shadow=True;h=geom(low.data,multi)
    need("FINISHED" in bpy.ops.wm.save_as_mainfile(filepath=str(d/"low.blend"),compress=True),"Save failed")
    rec=dict(schema="surface.mesh-pair.bake.v1",pass_types=["NORMAL","AO"],coverage=dict(hit=hit,total=n*n),device=sc.cycles.device,
             source={k:req[k]["sha256"] for k in ("low","high")},source_candidate_sha256=sha(d/"low.blend"),mesh_uv_hash=h,low_faces=len(low.data.polygons),high_faces=high_count,
             normal_space="TANGENT_POS_Y",uv="BakeUV",maps=maps,resolution=n,samples=req["samples"],cage_m=req["cage_m"],ray_distance_m=req["ray_distance_m"])
    if multi:
        rec["schema"]="surface.mesh-pair.rect-islands.bake.v1"
        rec["coverage"]=dict(hit=rasterization["certified_hit"],total=layout["expected_hit"],image_total=n*n,unused=layout["unused"],unexpected=0)
        rec["uv_layout"]=layout
        rec["rasterization"]=rasterization
        rec["coverage_kind"]="Certified actual high hit intersected with independent pixel-centre UV domain; native maps retained"
        rec["outside_texels"]="Raw bake values, not certified; native conservative edge may exist. No invented fill."
    (d/"bake.json").write_bytes(encode(rec))
elif mode=="reopen":
    for src in ("high.obj","low.obj","normal.png","ao.png","coverage.png","native-coverage.png","native-footprint.png"):
        need(not(d/src).exists(),"Loose source still available")
    need(bpy.ops.wm.open_mainfile(filepath=str(d/"low.blend"),load_ui=False,use_scripts=False)=={"FINISHED"},"Could not open receiver")
    objs=list(bpy.context.scene.objects);need(len(objs)==1 and objs[0].name=="low","Unexpected receiver objects")
    req=json.loads((d/"request.json").read_bytes());multi=req["schema"]==SCHEMA
    low=objs[0];tree=low.data.materials[0].node_tree;shader=next(z for z in tree.nodes if z.type=="BSDF_PRINCIPLED")
    need(shader.inputs['Normal'].is_linked,"Lost shader normal");norm=shader.inputs['Normal'].links[0].from_node
    need(norm.type=="NORMAL_MAP" and norm.space=="TANGENT" and norm.convention=="OPENGL" and norm.uv_map==low.data.uv_layers.active.name=="BakeUV","Lost tangent basis")
    need(norm.inputs["Color"].links[0].from_node==tree.nodes["normal"],"Wrong normal source")
    need(all(not o.is_linked for o in tree.nodes["ao"].outputs),"AO may not multiply base color")
    result={}
    for k in ("normal","ao"):
        node=tree.nodes[k];image=node.image;need(image and image.colorspace_settings.name=="Non-Color" and len(image.packed_files)==1,"Missing packed "+k)
        need(node.inputs["Vector"].links[0].from_node.uv_map=="BakeUV" and not Path(bpy.path.abspath(image.filepath)).exists(),"Wrong UV or external dependency")
        result["packed_"+k]=hashlib.sha256(bytes(image.packed_file.data)).hexdigest()
    if multi:result["uv_seams"]=[list(e) for e in sorted(tuple(sorted(e.vertices[:])) for e in low.data.edges if e.use_seam)]
    (d/"reopen.json").write_bytes(encode(dict(result,mesh_uv_hash=geom(low.data,multi),normal_linked=True,ao_independent=True)))
else:raise ValueError("Unknown worker")
