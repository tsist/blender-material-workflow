# SPDX-License-Identifier: GPL-3.0-or-later
"""Proof for a bounded atlas of rectangular, oriented, non-overlapping UV disks.

Only geometry/UV data are inspected here, independently of Cycles.
Rect boundaries must lie on texel edges; the expected coverage includes
only those rectangle interiors, with every other texel explicitly unused.
"""
from collections import defaultdict
import math
import struct,zlib

SCHEMA="surface.mesh-pair.rect-islands.v1"

def need(test,msg):
    if not test: raise ValueError(msg)

def graph_connected(nodes,links):
    if not nodes: return False
    nodes=set(nodes);seen={next(iter(nodes))}; todo=list(seen)
    while todo:
        for v in links.get(todo.pop(),[]):
            if v not in seen: seen.add(v);todo.append(v)
    return seen==nodes

def oriented_area(a,b,c):
    return (b[0]-a[0])*(c[1]-a[1])-(b[1]-a[1])*(c[0]-a[0])

def chart(uv,faces,ids,n,padding):
    vertices={v for i in ids for v in faces[i]}
    edges={}; neighbors=defaultdict(lambda:defaultdict(set)); signed_area=[]
    for i in ids:
        f=faces[i]
        need(len(set(f))==len(f),"Repeated UV corner in polygon")
        # Both quad diagonals are valid strictly oriented triangulations.
        need(all(oriented_area(uv[f[k]],uv[f[(k+1)%len(f)]],uv[f[(k+2)%len(f)]])>1e-13
            for k in range(len(f))),"Mirrored, concave or degenerate UV face")
        for k in range(1,len(f)-1):
            tri=(f[0],f[k],f[k+1]);signed_area.append(oriented_area(*(uv[t] for t in tri))/2)
            for j,v in enumerate(tri):
                a,b=tri[(j+1)%3],tri[(j+2)%3]
                need(b not in neighbors[v][a],"Repeated triangle in UV vertex link")
                neighbors[v][a].add(b);neighbors[v][b].add(a)
        for a,b in zip(f,f[1:]+f[:1]):
            key=(min(a,b),max(a,b)); prior=edges.get(key)
            if prior is None:edges[key]=(a,b)
            else:
                need(prior==(b,a),"Nonmanifold or doubled UV edge")
                edges[key]=()
    need(len(vertices)-len(edges)+len(ids)==1,"UV island must be a topological disk")
    boundary=[e for e in edges.values() if e]; vs={a for e in boundary for a in e}
    need(boundary and len(vs)==len(boundary),"UV boundary must be one simple loop")
    inbound={};outbound={}
    for a,b in boundary:
        need(a not in outbound and b not in inbound,"Branched UV boundary")
        outbound[a]=b;inbound[b]=a
    need(set(outbound)==set(inbound)==vs,"Open UV boundary")
    start=next(iter(vs));visited={start};point=outbound[start]
    while point!=start:
        need(point not in visited,"Repeated UV boundary vertex")
        visited.add(point);point=outbound[point]
    need(visited==vs,"Several boundary loops or hole")
    # A positive, oriented piecewise-linear disk with an injective convex
    # rectangular boundary is one-to-one only if vertex links are manifold.
    for v in vertices:
        link=neighbors[v];degrees=[len(x) for x in link.values()]
        need(graph_connected(set(link),link),"Disconnected UV vertex fan")
        if v in vs:
            need(degrees.count(1)==2 and all(d in (1,2) for d in degrees),"Pinched boundary UV fan")
        else:
            need(all(d==2 for d in degrees) and len(degrees)>=3,"Pinched interior UV fan")
    xmin=min(uv[v][0] for v in vertices);xmax=max(uv[v][0] for v in vertices)
    ymin=min(uv[v][1] for v in vertices);ymax=max(uv[v][1] for v in vertices)
    rect=(xmin,ymin,xmax,ymax)
    need(xmin<xmax and ymin<ymax,"Degenerate rectangle")
    for v in vertices-vs:
        x,y=uv[v];need(xmin<x<xmax and ymin<y<ymax,"Interior vertex on island boundary")
    sides=defaultdict(list)
    for a,b in boundary:
        p,q=uv[a],uv[b]
        for axis,lo,hi in ((0,xmin,xmax),(1,ymin,ymax)):
            if p[axis]==q[axis] and p[axis] in (lo,hi):
                sides[axis,p[axis]].append(sorted((p[1-axis],q[1-axis])));break
        else:raise ValueError("Island boundary is not an axis-aligned rectangle")
    need(len(sides)==4,"Missing island rectangle side")
    for (axis,s),row in sides.items():
        lo0,hi0=(ymin,ymax) if axis==0 else (xmin,xmax)
        end=lo0
        for lo,hi in sorted(row):
            need(abs(lo-end)<1e-9 and hi>lo,"Overlapping or incomplete island side")
            end=hi
        need(abs(end-hi0)<1e-9,"Incomplete island rectangle boundary")
    need(abs(math.fsum(signed_area)-(xmax-xmin)*(ymax-ymin))<1e-9,
         "Island triangle area differs from rectangle area")
    pixels=tuple(round(n*x) for x in rect)
    need(all(abs(n*x-i)<1e-7 for x,i in zip(rect,pixels)),"Island edges must lie on texel boundaries")
    x0,y0,x1,y1=pixels
    need(padding<=x0<x1<=n-padding and padding<=y0<y1<=n-padding,
         "Missing required empty outer gutter")
    need(x1-x0>=8 and y1-y0>=8,"UV island too small for the atlas")
    return dict(rect_px=list(pixels),faces=len(ids),uv_vertices=len(vertices),covered=(x1-x0)*(y1-y0))

def island_layout(vertices,uv,geo_faces,face_uv,n,padding):
    need(type(n)is int and n in (128,256,512,1024,2048,4096),"Unsupported atlas resolution")
    need(type(padding)is int and 4<=padding<=64,"Expected explicit gutter of 4..64 texels")
    need(len(geo_faces)==len(face_uv),"Missing face UV")
    need(len(set(uv))==len(uv),"Repeated UV coordinates")
    used={};edges=defaultdict(list); joins=defaultdict(set);geometry_links=defaultdict(lambda:defaultdict(set))
    for idx,(f,t) in enumerate(zip(geo_faces,face_uv,strict=True)):
        need(len(f)==len(t) and len(set(t))==len(t),"Missing or repeated face corner UV")
        for v,u in zip(f,t,strict=True):
            need(used.setdefault(u,v)==v,"One UV reused for different geometric vertices")
        for k,v in enumerate(f):
            a,b=f[k-1],f[(k+1)%len(f)]
            fan=geometry_links[v]
            need(b not in fan[a],"Repeated geometric face angle")
            fan[a].add(b);fan[b].add(a)
        for (a,ta),(b,tb) in zip(zip(f,t),zip(f[1:]+f[:1],t[1:]+t[:1])):
            edge=(min(a,b),max(a,b))
            edge_uv=(ta,tb) if a<b else (tb,ta)
            edges[edge].append((idx,edge_uv))
    need(set(used)==set(range(len(uv))),"Unused or missing UV vertices")
    boundary_vertices={v for edge,items in edges.items() if len(items)==1 for v in edge}
    need(set(geometry_links)==set(range(len(vertices))),"Disconnected or unused geometric vertices")
    for v,fan in geometry_links.items():
        degree=[len(a) for a in fan.values()]
        need(graph_connected(set(fan),fan),"Disconnected geometric vertex fan")
        if v in boundary_vertices:
            need(degree.count(1)==2 and all(n in (1,2) for n in degree),"Pinched geometric boundary vertex")
        else:
            need(len(degree)>=3 and all(n==2 for n in degree),"Pinched geometric interior vertex")
    seam=[]
    for edge,items in edges.items():
        need(len(items)<=2,"Nonmanifold geometric edge")
        if len(items)==2:
            (a,ta),(b,tb)=items
            if ta==tb:joins[a].add(b);joins[b].add(a)
            else:
                need(ta[0]!=tb[0] and ta[1]!=tb[1],"Only completely split seam edges supported")
                seam.append((edge,a,b))
    chunks=[];component={}
    for seed in range(len(face_uv)):
        if seed in component:continue
        num=len(chunks);need(num<16,"Atlas limited to 16 UV islands")
        ids=[];todo=[seed];component[seed]=num
        while todo:
            f=todo.pop();ids.append(f)
            for v in joins[f]:
                if v not in component:component[v]=num;todo.append(v)
        chunks.append(ids)
    need(2<=len(chunks)<=16,"Expected two or more cut rectangular UV islands")
    uv_chart={}
    for idx,ids in enumerate(chunks):
        for face_id in ids:
            for u in face_uv[face_id]:
                need(uv_chart.setdefault(u,idx)==idx,"UV vertex shared by distinct islands")
    seam_graph=defaultdict(set)
    for edge,a,b in seam:
        c,d=component[a],component[b]
        need(c!=d,"Seam must separate two islands");seam_graph[c].add(d);seam_graph[d].add(c)
    need(graph_connected(set(range(len(chunks))),seam_graph),"UV islands must share genuine connected mesh seams")
    charts=sorted((chart(uv,face_uv,ids,n,padding) for ids in chunks),key=lambda q:q["rect_px"])
    for i,a in enumerate(charts):
        x0,y0,x1,y1=a["rect_px"]
        for b in charts[i+1:]:
            u0,v0,u1,v1=b["rect_px"]
            need(x1+2*padding<=u0 or u1+2*padding<=x0 or y1+2*padding<=v0 or v1+2*padding<=y0,
                 "Overlapping UV islands or insufficient empty gutter")
    covered=sum(q["covered"] for q in charts)
    return dict(layout="rect-islands-v1",resolution=n,padding_px=padding,
                charts=charts,expected_hit=covered,unused=n*n-covered,
                seam_edges=[list(e) for e,a,b in sorted(seam)])

def expected_rows(layout):
    n=layout["resolution"]
    for y in range(n):
        mask=bytearray(n)
        for c in layout["charts"]:
            x0,y0,x1,y1=c["rect_px"]
            if y0<=y<y1: mask[x0:x1]=b"\1"*(x1-x0)
        yield bytes(mask)

def verify_coverage_png(path,layout):
    """Host-side decode of actual native mask, not a generated replacement."""
    raw=path.read_bytes();n=layout["resolution"];i=8;tags=[];data=[]
    need(raw[:8]==b"\x89PNG\r\n\x1a\n","Invalid native coverage PNG")
    while i+12<=len(raw):
        length,tag=struct.unpack_from(">I4s",raw,i)
        need(i+12+length<=len(raw),"Truncated coverage PNG")
        body=raw[i+8:i+8+length]
        need(zlib.crc32(tag+body)==struct.unpack_from(">I",raw,i+8+length)[0],"Coverage PNG CRC")
        tags.append(tag)
        if tag==b"IHDR":
            need(struct.unpack(">IIBBBBB",body)==(n,n,16,0,0,0,0),"Wrong coverage PNG shape")
        elif tag==b"IDAT":data.append(body)
        elif tag==b"IEND":need(not body,"Bad coverage end")
        else:raise ValueError("Unexpected native coverage metadata")
        i+=12+length
    need(tags and tags[0]==b"IHDR" and tags[-1]==b"IEND" and set(tags[1:-1])=={b"IDAT"} and i==len(raw),
         "Invalid native coverage PNG chunks")
    stride=1+2*n;dec=zlib.decompressobj();pixels=dec.decompress(b"".join(data),n*stride+1)
    need(len(pixels)==n*stride and dec.eof and not dec.unused_data and not dec.unconsumed_tail,"Bad coverage PNG scanline length")
    actual=0
    for y,row in enumerate(expected_rows(layout)):
        i=(n-1-y)*stride
        need(pixels[i]==0,"Native coverage must have unfiltered PNG rows")
        content=pixels[i+1:i+stride]
        expected=bytes(x for slot in row for x in (255*slot,255*slot))
        need(content==expected,"Native coverage pixels differ from proven UV layout")
        actual+=sum(row)
    need(actual==layout["expected_hit"],"Coverage count differs")
    return actual
