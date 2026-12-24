# SPDX-License-Identifier: GPL-3.0-or-later
"""Separate true native high→low hits, native low UV raster footprint, and
certified actual center-domain coverage for a rectangular UV atlas.

Verify every coordinate independently using actual source triangles. No
arbitrary 'coverage total' or inferred high-hit count can replace the three
original data maps. Native edge extras must remain in the single adjacent
texel band; certified center-domain coverage must exclude them.
"""
import argparse
import json
from pathlib import Path
import numpy as np
from mesh_pair_large_atlas_map_probe import obj_uv
from mesh_pair_large_map_probe import rows

def extrema():
    return [None,None,None,None]

def add_box(box,x,y):
    if not len(x):return
    xlo,xhi=int(x.min()),int(x.max())
    box[0]=xlo if box[0] is None else min(box[0],xlo)
    box[1]=y if box[1] is None else min(box[1],y)
    box[2]=xhi if box[2] is None else max(box[2],xhi)
    box[3]=y if box[3] is None else max(box[3],y)

def review(root,source,native='native-coverage.png',footprint='native-footprint.png',covered='coverage.png',threshold=32767):
    rec=json.loads((root/'bake.json').read_bytes());n=rec['resolution'];domain,rectangles,geometry=obj_uv(source,n)
    totals={key:0 for key in ('native_hits','footprint_hits','certified_hits','native_extra','footprint_extra','footprint_not_raw','unexpected_raw','missing_centers')}
    edge_counts=[dict(left=0,right=0,bottom=0,top=0,corners=0) for _ in rectangles]
    foot_counts=[dict(left=0,right=0,bottom=0,top=0,corners=0) for _ in rectangles]
    raw_box=extrema();foot_box=extrema();examples=[]
    raw_codes=[65535,0];foot_codes=[65535,0]
    # Adjacent charts have substantial gutters. A one-pixel conservative
    # raster fringe cannot connect them or reach farther into empty space.
    def sides(flags,y,counts):
        unknown=flags.copy()
        for j,(l,r,b,t) in enumerate(rectangles):
            if b<=y<t:
                if flags[l-1]:counts[j]['left']+=1;unknown[l-1]=False
                if flags[r]:counts[j]['right']+=1;unknown[r]=False
            elif y in (b-1,t):
                band=flags[l:r]
                counts[j]['bottom' if y==b-1 else 'top']+=int(band.sum())
                unknown[l:r]=False
                for x in (l-1,r):
                    if flags[x]:counts[j]['corners']+=1;unknown[x]=False
        return unknown
    with (root/native).open('rb') as rf,(root/footprint).open('rb') as ff,(root/covered).open('rb') as cf:
        for i,(r,f,c) in enumerate(zip(rows(rf,n,1),rows(ff,n,1),rows(cf,n,1),strict=True)):
            y=n-1-i;r=r[:,0];f=f[:,0];c=c[:,0];d=domain[y]
            raw_codes[0]=min(raw_codes[0],int(r.min()));raw_codes[1]=max(raw_codes[1],int(r.max()))
            foot_codes[0]=min(foot_codes[0],int(f.min()));foot_codes[1]=max(foot_codes[1],int(f.max()))
            assert np.all((r==0)|(r==65535)) and np.all((f==0)|(f==65535)),('original native coverage/footprint must be binary',y)
            h=r>threshold;p=f>threshold;valid=c==65535
            assert np.array_equal(h,p),('positive fixture raw native high coverage differs from native low footprint',y)
            assert np.all((c==0)|valid),('certified coverage not binary',y)
            assert np.all(valid==(h&d)),('certified mask did not reflect actual hits in the source center-domain',y)
            assert np.all(h[d]) and np.all(p[d]),('missing valid center',y)
            assert not np.any(h&~p),('native high hit outside independently baked low footprint',y)
            raw_extra=h&~d;foot_extra=p&~d
            assert not np.any(sides(raw_extra,y,edge_counts)),('native extra not adjacent to actual UV edge',y)
            assert not np.any(sides(foot_extra,y,foot_counts)),('native footprint extends too far',y)
            totals['native_hits']+=int(h.sum());totals['footprint_hits']+=int(p.sum());totals['certified_hits']+=int(valid.sum())
            totals['native_extra']+=int(raw_extra.sum());totals['footprint_extra']+=int(foot_extra.sum())
            totals['footprint_not_raw']+=int((p&~h).sum());totals['unexpected_raw']+=int((h&~p).sum())
            totals['missing_centers']+=int(np.count_nonzero(d&~h))
            rx=np.flatnonzero(raw_extra);fx=np.flatnonzero(foot_extra)
            add_box(raw_box,rx,y);add_box(foot_box,fx,y)
            if len(examples)<24 and len(rx):examples.append(dict(y=y,x=[int(rx.min()),int(rx.max())],count=len(rx)))
    assert totals['certified_hits']==geometry['covered'] and totals['missing_centers']==totals['unexpected_raw']==totals['footprint_not_raw']==0
    assert totals['native_extra']==sum(sum(d.values()) for d in edge_counts)
    assert totals['footprint_extra']==sum(sum(d.values()) for d in foot_counts)
    if 'rasterization' in rec:
        declared=rec['rasterization']
        assert declared['native_high_hit']==totals['native_hits'] and declared['native_footprint_hit']==totals['footprint_hits']
        assert declared['certified_hit']==totals['certified_hits'] and declared['fringe_count']==totals['native_extra']
        assert declared['high_equals_footprint'] and declared['center_missing']==declared['outside_footprint']==declared['footprint_outside_one_pixel']==0
        for j,reported in enumerate(declared['fringe_by_island']):
            l,r,b,t=rectangles[j];assert reported['rect_px']==[l,b,r,t]
            dir_counts=dict(left=0,right=0,bottom=0,top=0,corners=0)
            cardinal={'west':'left','east':'right','south':'bottom','north':'top'}
            for label,count in reported['directions'].items():
                dir_counts[cardinal[label] if label in cardinal else 'corners']+=count
            assert dir_counts==edge_counts[j] and reported['count']==sum(edge_counts[j].values()),('receipt coordinates mismatch',j)
    return dict(resolution=n,independent_uv_geometry=geometry,island_rectangles=rectangles,threshold_codes=threshold,
                native_code_range=raw_codes,footprint_code_range=foot_codes,totals=totals,
                actual_extra_hits_by_island=edge_counts,actual_footprint_fringe_by_island=foot_counts,
                native_extra_coordinate_box=raw_box,footprint_extra_coordinate_box=foot_box,
                example_extra_rows=examples,all_three_PNG_CRCS_and_centers_exact=True,
                native_high_and_low_footprint_exactly_equal=True,certified_excludes_every_native_fringe_pixel=True)

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('root',type=Path);p.add_argument('source',type=Path)
    p.add_argument('--native',default='native-coverage.png');p.add_argument('--footprint',default='native-footprint.png')
    p.add_argument('--covered',default='coverage.png');p.add_argument('--threshold',type=int,default=32767)
    print('NONAUTHOR_NATIVE_ATLAS_DOMAIN',json.dumps(review(**vars(p.parse_args()))))
