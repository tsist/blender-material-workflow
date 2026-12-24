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
            need(lo==end and hi>lo,"Overlapping or incomplete island side")
            end=hi
        need(end==hi0,"Incomplete island rectangle boundary")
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

def expected_row(layout,y,png=False):
    n=layout["resolution"]
    scale=2 if png else 1
    mask=bytearray(n*scale)
    for c in layout["charts"]:
        x0,y0,x1,y1=c["rect_px"]
        if y0<=y<y1:
            mask[x0*scale:x1*scale]=(b"\xff\xff" if png else b"\1")*(x1-x0)
    return bytes(mask)

def expected_rows(layout):
    for y in range(layout["resolution"]):yield expected_row(layout,y)

def coverage_rows(path,n):
    """Yield every actual PNG16 native/certified row, top to bottom, bounded."""
    stride=1+2*n;count=0;seen_header=False;seen_idat=False
    dec=zlib.decompressobj();pending=bytearray()
    def exact(stream,size):
        data=stream.read(size)
        need(len(data)==size,"Truncated coverage PNG")
        return data
    with path.open("rb") as stream:
        need(exact(stream,8)==b"\x89PNG\r\n\x1a\n","Invalid coverage PNG")
        while True:
            length,tag=struct.unpack(">I4s",exact(stream,8));crc=zlib.crc32(tag)
            if tag==b"IHDR":
                need(not seen_header and not seen_idat and length==13,"Invalid coverage PNG header")
                data=exact(stream,length);crc=zlib.crc32(data,crc)
                need(struct.unpack(">IIBBBBB",data)==(n,n,16,0,0,0,0),"Wrong coverage PNG shape")
                seen_header=True
            elif tag==b"IDAT":
                need(seen_header and not dec.eof,"Unexpected coverage IDAT")
                seen_idat=True;left=length
                while left:
                    part=exact(stream,min(left,1<<20));left-=len(part);crc=zlib.crc32(part,crc)
                    while part:
                        decoded=dec.decompress(part,stride*32);part=dec.unconsumed_tail
                        need(not dec.unused_data,"Trailing coverage stream")
                        pending.extend(decoded);pos=0
                        while len(pending)-pos>=stride:
                            need(count<n and pending[pos]==0,"Wrong coverage scanline or filter")
                            row=bytes(pending[pos+1:pos+stride])
                            high,low=row[::2],row[1::2]
                            need(high==low and high.count(0)+high.count(255)==n,
                                 "Coverage must contain actual 0 or 65535 codes only")
                            yield high
                            pos+=stride;count+=1
                        if pos:del pending[:pos]
                if dec.eof:need(not pending,"Wrong coverage scanline length")
            elif tag==b"IEND":
                need(length==0 and seen_header and seen_idat and dec.eof and not dec.unused_data
                     and not dec.unconsumed_tail and not pending and count==n,"Incomplete coverage stream")
                need(crc==struct.unpack(">I",exact(stream,4))[0] and stream.read(1)==b"",
                     "Coverage end CRC/trailing bytes")
                return
            else:raise ValueError("Unexpected coverage PNG metadata")
            need(crc==struct.unpack(">I",exact(stream,4))[0],"Coverage PNG CRC")

def verify_coverage_png(path,layout):
    """Verify the explicit *certified centre-domain* map independently."""
    n=layout["resolution"];actual=0
    for i,row in enumerate(coverage_rows(path,n)):
        y=n-1-i;expected=expected_row(layout,y,png=True)[::2]
        need(row==expected,"Coverage pixels differ from proven UV layout")
        actual+=row.count(255)
    need(actual==layout["expected_hit"],"Coverage count differs")
    return actual

def envelope_row(layout,y):
    n=layout["resolution"];mask=bytearray(n)
    for c in layout["charts"]:
        x0,y0,x1,y1=c["rect_px"]
        if y0-1<=y<=y1:mask[x0-1:x1+1]=b"\xff"*(x1-x0+2)
    return bytes(mask)

def _count(bits):return bits.bit_count()//8

def _chunk(f,tag,data):
    f.write(struct.pack(">I",len(data)));f.write(tag);f.write(data)
    f.write(struct.pack(">I",zlib.crc32(data,zlib.crc32(tag))))

def certify(native,footprint,layout,output=None,existing=None):
    """Check two real unmodified native maps and derive the centre-domain map.

    The low-only EMIT footprint is calibrated with the *same* low geometry,
    UV and zero margin. A successful complete high projection must match
    that raw footprint exactly. The certified map never invents a hit.
    """
    need((output is None)!=(existing is None),"Choose one new certified output or existing map verification")
    n=layout["resolution"]
    high=coverage_rows(native,n);low=coverage_rows(footprint,n)
    cert=coverage_rows(existing,n) if existing is not None else None
    writer=None;compress=None
    summary=[dict(rect_px=c["rect_px"],count=0,coordinates_bounds=None,examples=[],directions={})
             for c in layout["charts"]]
    raw_hit=footprint_hit=valid_hit=fringe_count=0
    try:
        if output is not None:
            writer=output.open("xb")
            writer.write(b"\x89PNG\r\n\x1a\n")
            _chunk(writer,b"IHDR",struct.pack(">IIBBBBB",n,n,16,0,0,0,0))
            compress=zlib.compressobj(4)
        for i in range(n):
            y=n-1-i
            hi=next(high);fp=next(low)
            center=expected_row(layout,y,png=True)[::2]
            envelope=envelope_row(layout,y)
            hx,lx,cx,ex=(int.from_bytes(q,"little") for q in (hi,fp,center,envelope))
            need(not (cx&~lx),"Native low footprint misses a geometric centre")
            need(not (lx&~ex),"Native low footprint outside verified one-pixel geometric boundary")
            need(not (cx&~hx),"Native high projection misses a geometric centre")
            need(not (hx&~lx),"Native high coverage outside calibrated low footprint")
            need(hx==lx,"Native high and calibrated footprint disagree at the fringe")
            raw_hit+=_count(hx);footprint_hit+=_count(lx);valid=hx&cx;valid_hit+=_count(valid)
            fringe=lx&~cx;fringe_count+=_count(fringe)
            if fringe:
                # The actual extra coordinates are partitioned by independently
                # proven rectangle and boundary direction. Rect envelopes
                # cannot overlap because the minimum inter-island gutter is 8.
                fringe_row=fringe.to_bytes(n,"little")
                for chart,stats in zip(layout["charts"],summary,strict=True):
                    x0,y0,x1,y1=chart["rect_px"]
                    if not y0-1<=y<=y1:continue
                    for x in range(x0-1,x1+1):
                        if not fringe_row[x]:continue
                        direction=("-".join(v for v,test in (("south",y<y0),("north",y>=y1),("west",x<x0),("east",x>=x1)) if test))
                        need(bool(direction),"Unexpected interior fringe pixel")
                        stats["directions"][direction]=stats["directions"].get(direction,0)+1;stats["count"]+=1
                        old=stats["coordinates_bounds"]
                        stats["coordinates_bounds"]=[x,y,x,y] if old is None else [min(old[0],x),min(old[1],y),max(old[2],x),max(old[3],y)]
                        if len(stats["examples"])<12:stats["examples"].append([x,y])
            certified=valid.to_bytes(n,"little")
            if cert is not None:need(next(cert)==certified,"Certified map is not actual high coverage intersected with true centre domain")
            if writer is not None:
                row=bytearray(2*n);row[::2]=certified;row[1::2]=certified
                payload=compress.compress(b"\0"+row)
                if payload:_chunk(writer,b"IDAT",payload)
        need(next(high,None) is None and next(low,None) is None and
             (cert is None or next(cert,None) is None),"Coverage decoder returned extra rows")
        need(valid_hit==layout["expected_hit"] and raw_hit==footprint_hit==valid_hit+fringe_count and
             sum(q["count"] for q in summary)==fringe_count,"Coverage counts differ")
        if writer is not None:
            payload=compress.flush()
            if payload:_chunk(writer,b"IDAT",payload)
            _chunk(writer,b"IEND",b"")
    finally:
        if writer is not None:writer.close()
        high.close();low.close()
        if cert is not None:cert.close()
    return dict(native_high_hit=raw_hit,native_footprint_hit=footprint_hit,
                certified_hit=valid_hit,fringe_count=fringe_count,fringe_by_island=summary,
                high_equals_footprint=True,center_missing=0,outside_footprint=0,
                footprint_outside_one_pixel=0)
