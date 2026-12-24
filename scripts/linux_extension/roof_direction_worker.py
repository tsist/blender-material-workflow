# SPDX-License-Identifier: GPL-3.0-or-later
"""One genuinely sloped and folded roof coupon, invariant light/camera; compare drainage direction."""
from pathlib import Path
import sys,json,hashlib,math
import numpy as np
import bpy
from mathutils import Vector,Matrix
from bpy_extras.object_utils import world_to_camera_view
sys.path.insert(0,str(Path(__file__).resolve().parent))
from roof_direction_fixture import WIDTH,LENGTH

phase,*args=sys.argv[sys.argv.index("--")+1:]
assert bpy.app.version==(5,3,0) and bpy.app.build_hash==b"02f0899d78e3"
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def write(path,data):Path(path).write_text(json.dumps(data,indent=2,allow_nan=False))
def extract():
    sample,path=map(Path,args);assert bpy.data.filepath==str(sample)
    ob,=bpy.context.scene.objects;mat,=ob.data.materials
    assert not mat.library and mat.asset_data and not path.exists()
    bpy.data.libraries.write(str(path),{mat},path_remap="NONE",fake_user=True,compress=True)
def render():
    source,out=map(Path,args)
    original=sha(source)
    assert list(source.parent.iterdir())==[source]
    for ob in list(bpy.data.objects):bpy.data.objects.remove(ob,do_unlink=True)
    with bpy.data.libraries.load(str(source),link=False) as (s,d):
        assert len(s.materials)==1 and not s.objects and not s.meshes
        d.materials=list(s.materials)
    mat,=d.materials
    assert mat.asset_data and not mat.library
    for n in mat.node_tree.nodes:
        if n.type=="TEX_IMAGE":assert n.image.packed_file and not n.image.library
    t=math.radians(22)
    X=Vector((1,0,0));V=Vector((0,math.cos(t),-math.sin(t)));N=X.cross(V)
    # Slope starts at ridge s=0; the physical fall follows +V toward s=.48.
    def world(x,s,z=0):return X*x+V*s+N*z+Vector((0,0,.25))
    # 3 panels of width .24m: real folded metal standing seams 16mm high.
    profile=[]
    for i in range(3):
        left=-.36+.24*i
        seq=[(left,0),(left+.008,.016),(left+.014,.016),(left+.023,0),
             (left+.217,0),(left+.226,.016),(left+.232,.016),(left+.24,0)]
        if i:seq=seq[1:]
        profile+=seq
    # Real thin skin and downturned eave lip; underside and ends closed as mesh.
    verts=[];faces=[];uvcoords=[]
    rows=[(0.,0.),(.014,0.),(LENGTH-.014,0.),(LENGTH,0.),(LENGTH+.008,-.011)]
    count=len(profile);M=len(rows)
    for side in (0.,-.0012):
        for s,drop in rows:
            for x,h in profile:
                verts.append(tuple(world(x,s,h+drop+side)));uvcoords.append((x,s))
    k=M*count
    for j in range(M-1):
        for i in range(count-1):
            a=j*count+i;face=(a,a+1,a+1+count,a+count)
            faces.append(face);faces.append(tuple(z+k for z in reversed(face)))
    edge=list(range(count))+[j*count+count-1 for j in range(1,M)]+list(range(k-2,(M-1)*count-1,-1))+[j*count for j in range(M-2,0,-1)]
    for a,b in zip(edge,edge[1:]+edge[:1]):faces.append((b,a,a+k,b+k))
    mesh=bpy.data.meshes.new("Standing-seam sloped coupon")
    mesh.from_pydata(verts,[],faces);mesh.update()
    assert all(len(p.vertices)==4 for p in mesh.polygons)
    obj=bpy.data.objects.new("Folded roof test coupon",mesh);bpy.context.scene.collection.objects.link(obj)
    mesh.uv_layers.new(name="Roof slope drainage UV");mesh.materials.append(mat)
    def orient(deg):
        uv=mesh.uv_layers.active
        for loop in mesh.loops:
            x,s=uvcoords[loop.vertex_index];s-=LENGTH/2
            u,v={0:(x,s),90:(-s,x),180:(-x,-s)}[deg]
            uv.uv[loop.index].vector=(.5+u/WIDTH,.5+v/LENGTH)
        mesh.update();mesh.calc_tangents(uvmap=uv.name)
        flatidx=next(p.index for p in mesh.polygons if p.center.length and p.normal.dot(N)>.999 and p.area>.005)
        tangent=Vector(mesh.loops[mesh.polygons[flatidx].loop_start].tangent)
        expected={0:X,90:-V,180:-X}[deg]
        assert tangent.dot(expected)>.999,(deg,tangent[:],expected[:])
        mesh.free_tangents()
        return tangent[:]
    sc=bpy.context.scene
    sc.render.engine="CYCLES";sc.cycles.device="CPU";sc.cycles.samples=32
    sc.cycles.use_denoising=True;sc.cycles.use_adaptive_sampling=False
    sc.render.resolution_x=960;sc.render.resolution_y=700;sc.render.resolution_percentage=100
    sc.render.image_settings.file_format="PNG";sc.render.image_settings.color_mode="RGB";sc.render.image_settings.color_depth="8"
    sc.view_settings.view_transform="AgX";sc.view_settings.look="None";sc.view_settings.exposure=0
    sc.world=bpy.data.worlds.new("Neutral studio");sc.world.use_nodes=True
    bg=sc.world.node_tree.nodes["Background"];bg.inputs["Color"].default_value=(.12,.12,.12,1);bg.inputs["Strength"].default_value=.4
    def area(name,pos,power,sx,sy):
        l=bpy.data.lights.new(name,"AREA");l.energy=power;l.shape="RECTANGLE";l.size=sx;l.size_y=sy
        o=bpy.data.objects.new(name,l);sc.collection.objects.link(o);o.location=pos
        o.rotation_euler=(world(0,LENGTH/2)-o.location).to_track_quat("-Z","Y").to_euler()
    area("Soft broad light",world(-.45,.17,.70),42,.42,.65)
    area("Grazing strip",world(.48,.28,.26),30,.08,.55)
    camdata=bpy.data.cameras.new("Locked roof normal camera");cam=bpy.data.objects.new("Camera",camdata)
    sc.collection.objects.link(cam);sc.camera=cam
    target=world(0,LENGTH/2)
    cam.location=target+N*.9
    # -X, -V, +N camera basis: top of image is the uphill ridge, bottom eave.
    cam.rotation_euler=Matrix((-X,-V,N)).transposed().to_euler()
    camdata.type="ORTHO";camdata.ortho_scale=.80
    diagnostic=mat.copy();tree=diagnostic.node_tree
    output=next(n for n in tree.nodes if n.type=="OUTPUT_MATERIAL")
    for l in list(output.inputs["Surface"].links):tree.links.remove(l)
    em=tree.nodes.new("ShaderNodeEmission")
    tree.links.new(tree.nodes["Finish | roughness"].outputs[0],em.inputs["Color"])
    tree.links.new(em.outputs[0],output.inputs["Surface"])
    results={}
    def render_file(name,mat,fmt):
        mesh.materials[0]=mat
        sc.render.image_settings.file_format=fmt
        sc.render.image_settings.color_depth="32" if fmt=="OPEN_EXR" else "8"
        p=out/(name+(".exr" if fmt=="OPEN_EXR" else ".png"))
        sc.render.filepath=str(p);assert not p.exists()
        assert bpy.ops.render.render(write_still=True)=={"FINISHED"} and p.stat().st_size>1000
        return p
    for deg in (0,90,180):
        tangent=orient(deg)
        beauty=render_file("roof-uv"+str(deg),mat,"PNG")
        raw=render_file("roughness-uv"+str(deg),diagnostic,"OPEN_EXR")
        image=bpy.data.images.load(str(raw));image.colorspace_settings.name="Non-Color"
        arr=np.empty((700,960,4),np.float32);image.pixels.foreach_get(arr.ravel())
        bpy.data.images.remove(image)
        # Read the actual emitted roughness values along the stain's broad
        # head and narrow tail in world-space. Coordinates are projected using
        # the real fixed camera; values are never synthesized from the formula.
        def point(uu,vv):
            a=(uu-.5)*WIDTH;b=(vv-.5)*LENGTH
            x,s={0:(a,b),90:(b,-a),180:(-a,-b)}[deg]
            return x,s+LENGTH/2
        sampled=[]
        for vv in (.18,.68):
            uu=np.linspace(.365,.635,151)
            values=[]
            for u in uu:
                x,s=point(u,vv);p=world_to_camera_view(sc,cam,world(x,s))
                values.append(float(arr[int(p.y*700),int(p.x*960),0]))
            val=np.asarray(values)
            ix=np.where(val>.54)[0]
            assert len(ix)>3 and val.max()>.57
            width=(uu[ix[-1]]-uu[ix[0]])*WIDTH
            ucenter=(uu[ix[-1]]+uu[ix[0]])/2
            center=point(ucenter,vv)
            sampled.append(dict(width_mm=width*1000,peak=float(val.max()),observed_center_m=center))
        head,tail=sampled
        assert head["width_mm"]>2.0*tail["width_mm"],sampled
        dx=tail["observed_center_m"][0]-head["observed_center_m"][0]
        ds=tail["observed_center_m"][1]-head["observed_center_m"][1]
        align=ds/math.hypot(dx,ds)
        assert abs(align-{0:1,90:0,180:-1}[deg])<.035
        results[str(deg)]=dict(image=beauty.name,basis=tangent,head=head,tail=tail,downhill_alignment=align)
        # Store an 8-bit actual Blender diagnostic image for human inspection;
        # pixel statistics above are from the original linear EXR.
        sc.view_settings.view_transform="Raw"
        render_file("actual-data-uv"+str(deg),diagnostic,"PNG")
        sc.view_settings.view_transform="AgX"
    orient(0)
    cam.location=world(.54,-.30,.48)
    cam.rotation_euler=(target-cam.location).to_track_quat("-Z","Y").to_euler();camdata.ortho_scale=.95
    render_file("roof-folds-oblique",mat,"PNG")
    assert sha(source)==original
    write(out/"roof-direction.json",dict(slope_degrees=22,width_m=.72,length_m=.48,
        real_folds_mm=16,source_unmodified=True,engine="Cycles CPU",vertices=len(mesh.vertices),
        faces=len(mesh.polygons),geometric_bake=False,data_measured_in_linear_shader_exr=True,
        source_high_ridge_z=world(0,0).z,downhill_eave_z=world(0,LENGTH).z,results=results))
{"extract":extract,"render":render}[phase]()
