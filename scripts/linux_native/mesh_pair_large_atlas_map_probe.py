# SPDX-License-Identifier: GPL-3.0-or-later
"""Independent bounded-memory rectangular UV atlas projection check (512 and 4096)."""
import argparse,json
from pathlib import Path
import numpy as np
from mesh_pair_map_probe import unit,angles,summary
from mesh_pair_large_map_probe import rows,analytic,grid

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
    assert n in (512,4096)
    scale=n//512
    target=[tuple(x*scale for x in row) for row in ((32,224,32,480),(288,480,32,480))]
    assert sorted(rects)==target,rects
    count=np.zeros((n,n),np.uint16)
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
    assert count.max()==1,'multiple UV triangle owners'
    domain=count==1;assert domain.sum()==172032*scale*scale
    del count
    expected=np.zeros((n,n),bool)
    for l,r,b,t in rects:expected[b:t,l:r]=True
    assert np.array_equal(domain,expected),'UV pixel domain does not exactly match the two reference rectangles'
    return domain,sorted(rects),dict(vertices=len(verts),faces=len(faces),uv_vertices=len(uv),islands=len(comps),
                                   split_spatial_vertices=9,covered=int(domain.sum()),unused=int((~domain).sum()))

def read_atlas(root,source,padding):
    rec=json.loads((root/'bake.json').read_bytes());n=rec['resolution'];assert rec['schema']=='surface.mesh-pair.rect-islands.bake.v1'
    domain,rects,geom=obj_uv(source,n)
    expect=geom['covered'];assert rec['coverage']==dict(hit=expect,total=expect,image_total=n*n,unused=geom['unused'],unexpected=0)
    L,R=rects; b,t=L[2],L[3]; seam_cols=[L[1]-1,R[0]]
    # Preserve all actual island and seam border lines in the analytic sample grid.
    xs=np.unique(np.concatenate([grid(n),[i for a,z,_,_ in rects for i in (a,a+1,z-2,z-1)]]))
    ys=np.unique(np.concatenate([grid(n),[i for _,_,a,z in rects for i in (a,a+1,z-2,z-1)]]))
    yd={int(y):j for j,y in enumerate(ys)};sample_domain=domain[np.ix_(ys,xs)]
    norm_sample=np.zeros((len(ys),len(xs),3),np.float64);ao_sample=np.zeros(sample_domain.shape,np.float64)
    seam_norm=np.empty((t-b,2,3),np.float64);seam_ao=np.empty((t-b,2),np.float64)
    fully_checked=0;unassigned=0;normal_count=0;ao_count=0
    norm_lo,norm_hi,min_z=2.,0.,1.;ao_min,ao_max=1.,0.
    bkg_normal=[65535,0];bkg_ao=[65535,0]
    padding_count=0;coverage_by_row=0
    for kind,ch in [('coverage',1),('normal',3),('ao',1)]:
        with (root/(kind+'.png')).open('rb') as f:
            for i,row in enumerate(rows(f,n,ch)):
                y=n-1-i;m=domain[y];inside=int(m.sum())
                if kind=='coverage':
                    assert np.all(row[m,0]==65535) and np.all(row[~m,0]==0),('coverage differs from independent actual UV triangles',y)
                    fully_checked+=inside;unassigned+=n-inside;coverage_by_row+=n
                    # Reserve padding, do not claim dilated data.
                    margin=np.zeros(n,bool)
                    for l,r,bot,top in rects:
                        if bot-padding<=y<top+padding:margin[l-padding:r+padding]=True
                    padding_count+=int(np.count_nonzero(margin&~m))
                elif kind=='normal':
                    vec=row.astype(np.float64)/32767.5-1
                    if inside:
                        ln=np.linalg.norm(vec[m],axis=1);z=float(vec[m,2].min())
                        assert ln.min()>.92 and ln.max()<1.08 and z>.55,('invalid valid-domain normal',y)
                        norm_lo=min(norm_lo,float(ln.min()));norm_hi=max(norm_hi,float(ln.max()));min_z=min(min_z,z)
                        normal_count+=inside
                    if y in yd:norm_sample[yd[y]]=vec[xs]
                    if b<=y<t:seam_norm[y-b]=unit(vec[seam_cols].reshape(1,2,3))[0]
                    if inside<n:
                        bkg_normal[0]=min(bkg_normal[0],int(row[~m].min()));bkg_normal[1]=max(bkg_normal[1],int(row[~m].max()))
                else:
                    if inside:
                        lo=float(row[m,0].min())/65535;hi=float(row[m,0].max())/65535
                        assert lo>0,('zero AO inside true UV domain',y)
                        ao_min=min(ao_min,lo);ao_max=max(ao_max,hi);ao_count+=inside
                    if y in yd:ao_sample[yd[y]]=row[xs,0].astype(np.float64)/65535
                    if b<=y<t:seam_ao[y-b]=row[seam_cols,0].astype(np.float64)/65535
                    if inside<n:
                        bkg_ao[0]=min(bkg_ao[0],int(row[~m].min()));bkg_ao[1]=max(bkg_ao[1],int(row[~m].max()))
    assert fully_checked==normal_count==ao_count==expect and unassigned==geom['unused'] and coverage_by_row==n*n
    assert np.isfinite(norm_sample).all() and np.isfinite(ao_sample).all()
    del domain
    X,Y=np.meshgrid(xs+.5,ys+.5)
    u=np.zeros(X.shape,np.float64);v=np.zeros(X.shape,np.float64);edge=np.zeros(X.shape,bool)
    for j,(l,r,bot,top) in enumerate(rects):
        own=(X>=l)&(X<r)&(Y>=bot)&(Y<top)
        u[own]=.5*j+.5*(X[own]-l)/(r-l);v[own]=(Y[own]-bot)/(top-bot)
        border=np.minimum(np.minimum(X-l,r-X),np.minimum(Y-bot,top-Y))<=max(2,n/256)
        edge|=own&border
    scan=dict(coverage_pixels_checked=coverage_by_row,covered=fully_checked,unassigned=unassigned,normal_valid_pixels=normal_count,
              AO_valid_pixels=ao_count,all_rows_CRC=True,normal_length_range=[norm_lo,norm_hi],normal_min_Z=min_z,
              AO_valid_range=[ao_min,ao_max],unused_raw_codes=dict(normal=bkg_normal,ao=bkg_ao),reserved_padding_uncovered=padding_count,
              analytic_sample_grid=[len(ys),len(xs)])
    return dict(n=n,u=u,v=v,mask=sample_domain,normals=unit(norm_sample),ao=ao_sample,edge=edge,seam_norm=seam_norm,seam_ao=seam_ao,scan=scan,geom=geom,rectangles=rects)

def analysis(root,source,flat,padding):
    data=read_atlas(root,source,padding);n=data['n'];u,v,domain,normals,ao=[data[x] for x in ('u','v','mask','normals','ao')]
    q,want=analytic(u,v);err=angles(normals,want)
    center=domain&(u>.04)&(u<.96)&(v>.04)&(v<.96);bd=domain&~center
    actual=summary(err[center]);boundary=summary(err[bd]);edges=summary(err[data['edge']])
    assert actual[1]<3.5 and actual[2]<8 and boundary[2]<9 and edges[2]<9
    flipped=normals.copy();flipped[:,:,1]*=-1;wrong=angles(flipped,want)
    slopes=center&(np.abs(want[:,:,1])>.15);good_groove=summary(err[slopes]);wrong_groove=summary(wrong[slopes])
    assert wrong_groove[1]>good_groove[1]+12
    signs={}
    for label,s in [('positive',1),('negative',-1)]:
        m=center&(want[:,:,1]*s>.15);correct=normals[:,:,1][m]*s>.05
        assert len(correct)>domain.sum()*.035 and correct.mean()>.975
        signs[label]=dict(total=int(m.sum()),correct=int(correct.sum()))
    seam=summary(np.degrees(np.arccos(np.clip(np.sum(data['seam_norm'][:,0]*data['seam_norm'][:,1],axis=1),-1,1))))
    seam_ao=float(np.median(np.abs(data['seam_ao'][:,0]-data['seam_ao'][:,1])))
    assert seam[2]<4 and seam_ao<.04,(seam,seam_ao)
    part=domain&(u>.14)&(u<.86)
    areas={k:summary(ao[m]) for k,m in dict(valley=part&(np.abs(q)<.22),lower_shoulder=part&(v>.12)&(v<.27),
                         upper_shoulder=part&(v>.80)&(v<.89),slope_a=part&(q>-.95)&(q<-.45),slope_b=part&(q>.45)&(q<.95)).items()}
    med=areas['valley'][1];assert med<min(areas['lower_shoulder'][1],areas['upper_shoulder'][1])-.025
    assert min(areas[k][1] for k in ('lower_shoulder','upper_shoulder'))>.80
    flat_data=read_atlas(flat,source,16);fu,fv,fao,fmask=[flat_data[x] for x in ('u','v','ao','mask')]
    fq,_=analytic(fu,fv);fval=fmask&(fu>.14)&(fu<.86)&(np.abs(fq)<.22)
    fangle=summary(np.degrees(np.arccos(np.clip(flat_data['normals'][:,:,2][fmask],-1,1))))
    fmed=float(np.median(fao[fmask]));fvalmed=float(np.median(fao[fval]))
    assert fangle[2]<4 and fmed>.94 and fvalmed>med+.04
    return dict(resolution=n,uv_geometry=data['geom'],rectangles=data['rectangles'],full_scan=data['scan'],normal_angle=actual,boundary_angle=boundary,
                actual_chart_edge_angle=edges,groove_angle=good_groove,inverted_green_groove_angle=wrong_groove,green_signs=signs,
                seam_pixel_pairs=len(data['seam_norm']),seam_normal_angle=seam,seam_AO_median_abs_delta=seam_ao,AO_regions=areas,
                flat_resolution=flat_data['n'],flat_normal_angle=fangle,flat_AO_median=fmed,flat_AO_at_valley=fvalmed)

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('root',type=Path);p.add_argument('source',type=Path);p.add_argument('--flat',required=True,type=Path)
    p.add_argument('--padding',type=int,default=64)
    print('NONAUTHOR_LARGE_RECT_ATLAS_QA',json.dumps(analysis(**vars(p.parse_args()))))
