# SPDX-License-Identifier: GPL-3.0-or-later
"""Compare the raw diagnostic renders to the independently ray-mapped UVs of this public fixture."""
import bpy,json,math,sys
from mathutils import Vector
from mathutils.bvhtree import BVHTree
from pathlib import Path
args=sys.argv[sys.argv.index('--')+1:]
source,evidence,bits=Path(args[0]),Path(args[1]),int(args[2])
assert bpy.app.background and bpy.app.version==(5,3,0) and not bpy.app.online_access
bpy.ops.wm.open_mainfile(filepath=str(source),load_ui=False,use_scripts=False)
obj=bpy.data.objects["Review Sphere"]; mesh=obj.data; mesh.calc_loop_triangles()
uv=mesh.uv_layers["CoatingUV"]; triangles=list(mesh.loop_triangles)
tree=BVHTree.FromPolygons([v.co for v in mesh.vertices],[list(t.vertices) for t in triangles],all_triangles=True)
def plane_test(x,y):
    fx=((x+.5)/512-.5)*1.12;fz=(.5-(y+.5)/512)*1.12
    hit,n,k,_=tree.ray_cast(Vector((fx,-2.,fz)),Vector((0,1,0)),4.)
    if hit is None or abs(n.y)<.55:return None
    tri=triangles[k];a,b,c=[mesh.vertices[i].co for i in tri.vertices];v0=b-a;v1=c-a;v2=hit-a
    d0,d1,d2=v0.dot(v0),v0.dot(v1),v1.dot(v1);d3,d4=v2.dot(v0),v2.dot(v1)
    l1=(d2*d3-d1*d4)/(d0*d2-d1*d1);l2=(d0*d4-d1*d3)/(d0*d2-d1*d1)
    U,V=tuple(sum((uv.data[q].uv*s for q,s in zip(tri.loops,(1-l1-l2,l1,l2))),Vector((0,0))))
    # Exclude filter bands and transitions; pixel-edge fidelity is not the test.
    if (min(abs(U-c) for c in (0,.5,1))<.03 or min(abs(U-c) for c in (.18,.23))<.014
            or min(abs(V-c) for c in (0,.27,.5,.87,1))<.05):return None
    val=([.12,.82,.38,.62][int(U>=.5)+2*int(V>=.5)] if not(.18<=U<.23 and .27<=V<.87) else .96)
    denom=(1<<bits)-1;w=round(val*denom)/denom*.8
    return int(255*w+.5), int(255*(.34+.50*w)+.5)
# Raw grayscale emission files are reopened as Non-Color data and accessed in bottom-origin order.
def pixels(p):
    image=bpy.data.images.load(str(p),check_existing=False); image.colorspace_settings.name="Non-Color"
    assert tuple(image.size)==(512,512); a=[0.]*(512*512*4);image.pixels.foreach_get(a);return a
weight,rough=pixels(evidence/'weight.png'),pixels(evidence/'roughness.png')
total=good=0;levels={}
for y in range(64,448,5):
    for x in range(64,448,5):
        expected=plane_test(x,y)
        if expected is None:continue
        total+=1;i=((511-y)*512+x)*4
        err=max(abs(round(255*arr[i+c])-v) for arr,v in zip((weight,rough),expected) for c in range(3))
        good+=err<=4
        levels[expected[0]]=levels.get(expected[0],0)+1
result=dict(sampled=total,aligned=good,spatial_levels=levels)
assert total>1000 and good/total>.97 and len(levels)>=2,result
print("PROJECT_MASK_RENDER",json.dumps(result))
