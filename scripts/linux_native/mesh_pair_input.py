# SPDX-License-Identifier: GPL-3.0-or-later
"""Plain, bounded OBJ geometry. No external references, executable input, or Blender project deserialization."""
import math,re
from collections import defaultdict

def need(test,msg):
    if not test:raise ValueError(msg)

def parse(raw,low,rect_islands=False):
    verts=[];uv=[];faces=[];face_uv=[];v_to_uv={}
    limit=40000 if low else 140000
    for line in raw.decode("utf-8-sig").splitlines():
        line=line.partition("#")[0].strip()
        if not line:continue
        need(len(line)<=800,"Overlong OBJ record")
        parts=line.split(); op=parts.pop(0)
        if op=="v":
            need(len(parts)==3 and len(verts)<limit,"Bounded XYZ vertices required")
            xyz=tuple(map(float,parts));need(all(math.isfinite(v) and abs(v)<=100 for v in xyz),"Invalid metres")
            verts.append(xyz)
        elif op=="vt":
            need(low and len(parts)==2 and len(uv)<limit,"Only low-model two-component UV supported")
            st=tuple(map(float,parts));need(all(math.isfinite(v) and 0<=v<=1 for v in st),"UV outside unit tile")
            uv.append(st)
        elif op=="f":
            need(len(parts) in (3,4) and len(faces)<2*limit,"Expected bounded triangle or quad faces")
            face=[]; tx=[]
            for token in parts:
                need(re.fullmatch(r"[1-9][0-9]*(/[1-9][0-9]*)?" if low else r"[1-9][0-9]*",token),"Direct positive OBJ indices; no normals or extra fields")
                value=list(map(int,token.split("/")))
                need(len(value)==(2 if low else 1) and value[0]<=len(verts),"Unknown vertex/UV or missing UV")
                v=value[0]-1;face.append(v)
                if low:
                    t=value[1]-1;need(0<=t<len(uv),"UV index outside source")
                    if not rect_islands:need(v_to_uv.setdefault(v,t)==t,"Single uncut UV chart required")
                    tx.append(t)
            need(len(set(face))==len(face),"Degenerate face")
            faces.append(tuple(face));face_uv.append(tuple(tx))
        elif op in ("o","g"):
            need(1<=len(parts)<=5 and all(re.fullmatch(r"[\w.-]{1,64}",s) for s in parts),"Invalid OBJ label")
        elif op=="s":
            need(parts in (["1"],["on"]),"Only smooth shading supported; split hard edges explicitly in a future route")
        else:raise ValueError("Unsupported OBJ element: "+op)
    need(len(verts)>=3 and faces and set(v for f in faces for v in f)==set(range(len(verts))),"Empty or unused geometry")
    edges={};ns=[set() for _ in verts];area=0.
    def cross(a,b,c):
        a,b,c=verts[a],verts[b],verts[c];u=[b[i]-a[i] for i in range(3)];v=[c[i]-a[i] for i in range(3)]
        return (u[1]*v[2]-u[2]*v[1],u[2]*v[0]-u[0]*v[2],u[0]*v[1]-u[1]*v[0])
    for f,t in zip(faces,face_uv):
        for i in range(1,len(f)-1):
            normal=cross(f[0],f[i],f[i+1]);need(sum(x*x for x in normal)>1e-22,"Zero or too small geometry triangle")
            if low:
                (ax,ay),(bx,by),(cx,cy)=(uv[t[k]] for k in (0,i,i+1))
                signed=(bx-ax)*(cy-ay)-(by-ay)*(cx-ax)
                need(signed>1e-13,"Degenerate or mirrored UV triangle");area+=signed/2
        for x,y in zip(f,f[1:]+f[:1]):
            e=(min(x,y),max(x,y));prev=edges.get(e)
            if prev is None:edges[e]=(x,y)
            else:
                need(prev==(y,x),"Nonmanifold or inconsistent face winding");edges[e]=()
            ns[x].add(y);ns[y].add(x)
    seen={0};remain=[0]
    while remain:
        for v in ns[remain.pop()]:
            if v not in seen:seen.add(v);remain.append(v)
    need(len(seen)==len(verts),"One connected mesh object required")
    if low and not rect_islands:
        need(len(set(uv))==len(uv)==len(verts) and len(verts)-len(edges)+len(faces)==1 and abs(area-1)<1e-6,
             "A single full UV disk without overlaps, cuts or holes is required")
        sides=defaultdict(list)
        for e in edges.values():
            if not e:continue
            a,b=[uv[v_to_uv[v]] for v in e]
            for axis in (0,1):
                if a[axis]==b[axis] and a[axis] in (0.,1.):
                    sides[axis,a[axis]].append(sorted((a[1-axis],b[1-axis])));break
            else:raise ValueError("UV boundary is not the unit square")
        need(len(sides)==4,"Missing UV tile sides")
        for row in sides.values():
            end=0.
            for lo,hi in sorted(row):
                need(abs(lo-end)<1e-8 and hi>lo,"Overlapping or incomplete UV boundary");end=hi
            need(abs(end-1)<1e-8,"Incomplete UV side")
    return verts,uv,faces,face_uv
