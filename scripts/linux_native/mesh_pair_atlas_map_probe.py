# SPDX-License-Identifier: GPL-3.0-or-later
"""Independent geometric UV-atlas occupancy and actual tangent/AO checks.

This fixture has an actual geometric seam at u=.5 and two positive UV
charts in a 512-square atlas. Empty atlas space is never counted as valid
projection coverage. No plugin helper is used to rasterize the low OBJ.
"""
import argparse
import json
from pathlib import Path
import numpy as np
from mesh_pair_map_probe import unit,angles,summary
from mesh_pair_large_map_probe import rows,analytic

def obj_uv(path,n):
    verts=[]; uv=[]; faces=[]
    for line in path.read_text().splitlines():
        p=line.partition('#')[0].split()
        if not p:continue
        if p[0]=='v':verts.append(tuple(map(float,p[1:])))
        elif p[0]=='vt':uv.append(tuple(map(float,p[1:])))
        elif p[0]=='f':
            faces.append([tuple(int(v)-1 for v in s.split('/')) for s in p[1:]])
    uv=np.array(uv)*n
    by_vertex={}
    adj=[set() for _ in uv]
    for f in faces:
        for a,b in zip(f,f[1:]+f[:1]):
            by_vertex.setdefault(a[0],set()).add(a[1])
            adj[a[1]].add(b[1]);adj[b[1]].add(a[1])
    comps=[];pending=set(range(len(uv)))
    while pending:
        row={pending.pop()};q=list(row)
        while q:
            for u in adj[q.pop()]:
                if u in pending:pending.remove(u);row.add(u);q.append(u)
        comps.append(row)
    assert len(verts)==297 and len(faces)==256 and len(uv)==306 and len(comps)==2
    assert sum(len(v)==2 for v in by_vertex.values())==9 and max(map(len,by_vertex.values()))==2
    comp_index={j:i for i,c in enumerate(comps) for j in c}
    rects=[]
    for i,c in enumerate(comps):
        a=uv[list(c)];rects.append((int(round(a[:,0].min())),int(round(a[:,0].max())),
                                 int(round(a[:,1].min())),int(round(a[:,1].max()))))
    assert sorted(rects)==[(32,224,32,480),(288,480,32,480)],rects
    owners=np.full((n,n),-1,np.int16);count=np.zeros((n,n),np.int16)
    def cross(a,b,x,y):
        return (b[0]-a[0])*(y-a[1])-(b[1]-a[1])*(x-a[0])
    for face in faces:
        ids=[j for _,j in face];ci=comp_index[ids[0]]
        assert all(comp_index[k]==ci for k in ids)
        for j in range(1,len(ids)-1):
            tri=uv[[ids[0],ids[j],ids[j+1]]]
            assert cross(tri[0],tri[1],tri[2,0],tri[2,1])>0,'zero/mirrored UV triangle'
            l=max(0,int(np.floor(tri[:,0].min())));r=min(n,int(np.ceil(tri[:,0].max())))
            b=max(0,int(np.floor(tri[:,1].min())));t=min(n,int(np.ceil(tri[:,1].max())))
            X,Y=np.meshgrid(np.arange(l,r)+.5,np.arange(b,t)+.5)
            inside=np.ones(X.shape,bool)
            for a,z in zip(tri,np.roll(tri,-1,axis=0)):
                side=cross(a,z,X,Y);dx,dy=z-a
                inclusive=dy>1e-9 or (abs(dy)<=1e-9 and dx<0.)
                inside &= (side>1e-7)|((np.abs(side)<=1e-7)&inclusive)
            count[b:t,l:r][inside]+=1
            region=owners[b:t,l:r];region[inside]=ci
    assert count.max()==1,'multiple UV triangle owners'
    domain=count==1;assert domain.sum()==172032
    expected=np.zeros((n,n),bool)
    for l,r,b,t in rects:expected[b:t,l:r]=True
    assert np.array_equal(domain,expected),'UV pixel domain does not exactly match the two reference rectangles'
    return domain,sorted(rects),dict(vertices=len(verts),faces=len(faces),uv_vertices=len(uv),islands=len(comps),
                                   split_spatial_vertices=9,covered=int(domain.sum()),unused=int((~domain).sum()))

def decoded(path,n,ch):
    data=np.empty((n,n,ch),np.uint16)
    with path.open('rb') as f:
        for i,row in enumerate(rows(f,n,ch)):data[n-i-1]=row
    return data

def analyze(root,source,flat=None,padding=16):
    rec=json.loads((root/'bake.json').read_bytes());n=rec['resolution'];assert n==512
    domain,rects,geom=obj_uv(source,n)
    coverage=decoded(root/'coverage.png',n,1)[:,:,0]
    assert np.all(coverage[domain]==65535) and np.all(coverage[~domain]==0),'projection coverage mismatch vs actual source UVs'
    rgb=decoded(root/'normal.png',n,3);ao_codes=decoded(root/'ao.png',n,1)[:,:,0]
    v=np.zeros((n,n),np.float64);u=np.zeros((n,n),np.float64)
    X,Y=np.meshgrid(np.arange(n)+.5,np.arange(n)+.5)
    valid_padded=np.zeros((n,n),bool)
    for j,(l,r,b,t) in enumerate(rects):
        mask=(X>=l)&(X<r)&(Y>=b)&(Y<t)
        u[mask]=.5*j+.5*(X[mask]-l)/(r-l)
        v[mask]=(Y[mask]-b)/(t-b)
        valid_padded|=(X>=l-padding)&(X<r+padding)&(Y>=b-padding)&(Y<t+padding)
    # Only the separately baked coverage determines valid values. The reserved
    # 16 pixels are empty UV space, not a claim of texture dilation or mip safety.
    # Record the actual unused raw data codes without treating them as samples.
    unassigned=~valid_padded
    padding_region=valid_padded&~domain
    assert np.all(coverage[padding_region]==0) and np.all(coverage[unassigned]==0)
    background_codes=dict(normal=[int(rgb[~domain].min()),int(rgb[~domain].max())],
                          ao=[int(ao_codes[~domain].min()),int(ao_codes[~domain].max())])
    vec=rgb.astype(np.float64)/32767.5-1
    L=np.linalg.norm(vec[domain],axis=1)
    assert L.min()>.92 and L.max()<1.08 and vec[:,:,2][domain].min()>.55
    assert ao_codes[domain].min()>0
    normals=unit(vec);ao=ao_codes.astype(np.float64)/65535
    q,want=analytic(u,v);err=angles(normals,want)
    center=domain&(u>.04)&(u<.96)&(v>.04)&(v<.96);bd=domain&~center
    actual=summary(err[center]);boundary=summary(err[bd])
    assert actual[1]<3.5 and actual[2]<8 and boundary[2]<9
    opposite=normals.copy();opposite[:,:,1]*=-1;wrong=angles(opposite,want)
    slope=center&(np.abs(want[:,:,1])>.15)
    groove=summary(err[slope]);wrong_groove=summary(wrong[slope])
    assert wrong_groove[1]>groove[1]+12
    signs={}
    for label,s in [('positive',1),('negative',-1)]:
        m=center&(want[:,:,1]*s>.15);correct=normals[:,:,1][m]*s>.05
        assert len(correct)>domain.sum()*.035 and correct.mean()>.975
        signs[label]=dict(total=int(m.sum()),correct=int(correct.sum()))
    # Physical seam: compare adjacent surface columns across the two UV islands.
    left,right=rects;left_n=normals[32:480,left[1]-1];right_n=normals[32:480,right[0]]
    seam=summary(np.degrees(np.arccos(np.clip(np.sum(left_n*right_n,axis=1),-1,1))))
    assert seam[2]<4,('normal discontinuity at true shared edge',seam)
    seam_ao=float(np.median(np.abs(ao[32:480,left[1]-1]-ao[32:480,right[0]])))
    assert seam_ao<.04,('AO seam',seam_ao)
    part=domain&(u>.14)&(u<.86)
    areas={k:summary(ao[m]) for k,m in dict(valley=part&(np.abs(q)<.22),lower_shoulder=part&(v>.12)&(v<.27),
                         upper_shoulder=part&(v>.80)&(v<.89),slope_a=part&(q>-.95)&(q<-.45),slope_b=part&(q>.45)&(q<.95)).items()}
    med=areas['valley'][1]
    assert med<min(areas['lower_shoulder'][1],areas['upper_shoulder'][1])-.025
    assert min(areas[k][1] for k in ('lower_shoulder','upper_shoulder'))>.80
    result=dict(uv_geometry=geom,rectangles=rects,coverage_exact=True,unassigned_clear_pixels=int(unassigned.sum()),
                outside_uv_pixels=int((~domain).sum()),reserved_padding_uncovered=int(padding_region.sum()),
                unused_raw_code_range=background_codes,normal_angle=actual,boundary_angle=boundary,
                groove_angle=groove,green_inverted_groove_angle=wrong_groove,green_signs=signs,
                physical_seam_normal_angle=seam,physical_seam_AO_median_abs_delta=seam_ao,ao_regions=areas)
    if flat:
        cov=decoded(flat/'coverage.png',n,1)[:,:,0]
        assert np.array_equal(cov,coverage),'flat reference occupancy differs'
        rgb_ref=decoded(flat/'normal.png',n,3).astype(np.float64)/32767.5-1
        normal_ref=unit(rgb_ref)
        ref_angles=summary(np.degrees(np.arccos(np.clip(normal_ref[:,:,2][domain],-1,1))))
        fao=decoded(flat/'ao.png',n,1)[:,:,0].astype(np.float64)/65535
        flat_val=float(np.median(fao[part&(np.abs(q)<.22)]));flat_med=float(np.median(fao[domain]))
        assert ref_angles[2]<4 and flat_med>.94 and flat_val>med+.04
        result.update(flat_reference_normal_angle=ref_angles,flat_reference_AO_median=flat_med,flat_reference_AO_at_valley=flat_val)
    return result

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('root',type=Path);p.add_argument('source',type=Path)
    p.add_argument('--flat',type=Path);p.add_argument('--padding',type=int,default=16)
    print('NONAUTHOR_RECT_ATLAS_QA',json.dumps(analyze(**vars(p.parse_args()))))
