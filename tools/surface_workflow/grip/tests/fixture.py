"""Generated physical test surfaces. Run inside an isolated stock Blender only."""
import bpy
from math import cos, radians
from pathlib import Path
from copy import deepcopy
import sys
sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from surface_workflow.grip import extract


def node(name, vertices, faces):
    mesh = bpy.data.meshes.new(name + ".mesh")
    mesh.from_pydata([tuple(c / 1000 for c in p) for p in vertices], [], faces)
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    return obj


def make(code):
    # Same object identity across the B0/B1 replacement. Different sizes and features.
    width, height, grip, band, groove, lip = {
        "A": (600, 300, 196, 48, -.32, .14),
        "B0": (480, 280, 150, 40, -.24, .19),
        "B1": (430, 310, 122, 32, .27, -.13),
    }[code]
    v, faces, corners, rows = [], [], [], []
    def patch(xs, zs, pos, uv, attrs):
        start = len(v)
        for z in zs:
            v.extend(pos(x, z) for x in xs)
        for j, (z0, z1) in enumerate(zip(zs, zs[1:])):
            for i, (x0, x1) in enumerate(zip(xs, xs[1:])):
                a = start + j*len(xs) + i
                faces.append([a, a+1, a+len(xs)+1, a+len(xs)])
                corners.append([uv(x0,z0), uv(x1,z0), uv(x1,z1), uv(x0,z1)])
                rows.append(attrs((x0+x1)/2, (z0+z1)/2))
    def relief(x, z):
        groove_depth = max(0, min(1, (0.048-abs(x-groove))/.024)) * 13
        hood = min(1, max(0, (z-.845)/.035)) * 10
        return groove_depth - hood
    xs = sorted(set([-.5,-.46,-.4,-.05,.06,.39,.44,.5,lip-.032,lip+.032] +
                    [groove+d for d in (-.085,-.048,-.024,0,.024,.048,.085)]))
    zs = [0,.13,.2,.29,.48,.54,.67,.765,.81,.845,.88,.95,1.]
    def panel(x,z):
        return dict(guard=(abs(x-lip)<.032 and .2<z<.29) or (.39<x<.44 and z<.13),
                    seam=abs(x-groove)<.085,
                    source=abs(x-lip)<.032 and .81<z<.845, impact=x<-.4 and z>.765,
                    exposure=x<-.46 and z>.88, wet=.75 if z<.95 else 0)
    patch(xs, zs, lambda x,z:(x*width,relief(x,z),z*height),
          lambda x,z:(.5+.96*x,.29+.69*z), panel)
    def handle(x,z):
        return dict(contact=abs(x)<.4 and .1<z<.9, guard=.1<x<.2,
                    coverage=0 if x<-.2 else (.5 if x<0 else 1),
                    add=(.8 if code=='A' and -.3<x<-.2 else .65 if code=='B1' and -.3<x<-.2 else 1.)
                        if (-.3<x<-.2 or .1<x<.2 or x<-.4) and .3<z<.7 else 0,
                    erase=(.5 if code=='A' else .75 if code=='B1' else 1.) if .2<x<.3 and .3<z<.7 else 0)
    patch([i/10 for i in range(-5,6)], [0,.1,.3,.7,.9,1.],
          lambda x,z:(x*grip,-28-17*cos(x*3.14159265),height*.41+z*band),
          lambda x,z:(.5+.90*x,.025+.225*z),handle)
    obj = node("Case_"+code[0],v,faces)
    obj.data.name = code+".Finish"
    obj.data.materials.append(None)
    obj.data.uv_layers.new(name="WrongUV")
    layer = obj.data.uv_layers.new(name="FinishUV")
    for poly, uv in zip(obj.data.polygons,corners):
        for idx, pair in zip(poly.loop_indices,uv):
            layer.uv[idx].vector = pair
    keys = ["contact","guard","coverage","add","erase","seam","source","impact","exposure","wet"]
    for k in keys:
        attr = obj.data.attributes.new(name=code+"."+k, type="FLOAT", domain="FACE")
        for a, row in zip(attr.data,rows):
            a.value = float(row.get(k,0))
    # Geometric secondary shield over the upper part of the groove. Independent ray group.
    shield = node("Shield", [((groove+x)*width,-4,z*height)
                              for x,z in ((-.07,.54),(.07,.54),(.07,.765),(-.07,.765))],[(0,1,2,3)])
    ref = node("Reference",v,faces)
    ref.hide_render = shield.hide_render = True
    spec = dict(uv="FinishUV",size=[512,512],bindings={k:code+"."+k for k in keys},
                anchor="coat.protected", anchors=[dict(id="coat.protected", object=obj.name,
                        slot=0, attribute=code+".guard", order=-1)],
                neighbours=["Shield"],reference="Reference",
                effects=dict(projection=dict(object="Reference",cage_mm=2),
                             seam=dict(width_mm=12,ao=dict(neighbours=["Shield"],radius_mm=50)),
                             drain=dict(length_mm=245,amount=.92,peak=.8,threshold=.03,jitter=0),
                             chip=dict(width_mm=14,bare=True,lift=True,rust=True)))
    def xy(u,v):
        return [int(u*512),int(v*512)]
    points={}
    for k,x,z in [("groove",groove-.021,.64),("groove_lower",groove-.021,.4),
                  ("old_groove",-.261,.64),("new_groove",.249,.64),("flat",.36,.51),
                  ("lip",lip,.825),("down",lip,.60),("reverse",lip,.93),
                  ("barrier",lip,.235),("after",lip,.15),("turned",lip+.073,.60),
                  ("bare",-.48,.915),("lift",-.45,.915)]:
        points[k]=xy(.5+.96*x,.29+.69*z)
    for k,x,z in [("outside",-.45,.5),("zero",-.35,.5),("added",-.25,.5),
                  ("half",-.15,.5),("full",.05,.5),("guard",.15,.5),("erased",.25,.5),
                  ("edge",.05,.14),("back",.05,.95)]:
        points[k]=xy(.5+.9*x,.025+.225*z)
    spec["probes"]=list(points.values())
    return obj,shield,ref,spec,dict(width=width,height=height,band=band,grip=grip,groove=groove,
                                    lip=lip,points=points)


def build(code, out, dump, save):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.context.scene.unit_settings.system="METRIC"
    obj, shield, ref, spec, labels = make(code)
    def snap(name, opts=spec):
        bpy.context.view_layer.update()
        before=(len(bpy.data.images),len(bpy.data.texts),len(bpy.data.materials),obj.data.users)
        req=extract(obj,0,opts)
        assert before==(len(bpy.data.images),len(bpy.data.texts),len(bpy.data.materials),obj.data.users)
        dump(out/(name+".input.json"),req)
    snap(code)
    dump(out/(code+".labels.json"),labels)
    dump(out/(code+".spec.json"),spec)
    save(out/(code+".blend"))
    if code=="B0":
        missing=deepcopy(spec)
        missing["bindings"].update(contact="absent",guard="missing")
        snap("missing",missing)
    if code=="B1":
        shield.location.y=-.12
        snap("away")
        shield.location.y=0
        for ob in (obj,shield,ref):
            ob.rotation_euler.y=radians(25)
        snap("turned")
        for ob in (obj,shield,ref):
            ob.rotation_euler.y=0
        ref.location.x=.038
        snap("miss")
        ref.location.x=0.
        for ob in (obj,shield,ref):
            ob.scale.z=1.5
        snap("stretch")
        for ob in (obj,shield,ref):
            ob.scale.z=1.
        for st in obj.data.uv_layers["FinishUV"].uv:
            st.vector.y=1.-st.vector.y
        flip=deepcopy(spec)
        flip["probes"]=[[x,511-y] for x,y in spec["probes"]]
        snap("flip",flip)
