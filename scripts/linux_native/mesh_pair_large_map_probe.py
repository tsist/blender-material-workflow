# SPDX-License-Identifier: GPL-3.0-or-later
"""Independent bounded-memory inspection of the actual 512/4096 curved-mesh maps.

Decode every PNG16 row and CRC, verify every normal/coverage/AO pixel's valid
range, then retain a spatially uniform <=512x512 analytic QA grid (including
all four boundary rows/columns). Do not load three 4K float maps at once.
"""
import argparse
from contextlib import contextmanager
import json
from pathlib import Path
import struct
import zlib
import numpy as np
from mesh_pair_map_probe import unit,angles,summary

def exact(stream,n):
    data=stream.read(n)
    assert len(data)==n,('truncated PNG read',n,len(data))
    return data

def rows(stream,n,channels):
    """Yield top-to-bottom 16-bit rows. Bounded inflate output on actual file data."""
    assert exact(stream,8)==b'\x89PNG\r\n\x1a\n'
    stride=1+n*channels*2;count=0;seen_header=False;seen_idat=False
    dec=zlib.decompressobj();tail=bytearray()
    while True:
        size,tag=struct.unpack('>I4s',exact(stream,8))
        crc=zlib.crc32(tag)
        if tag==b'IHDR':
            assert not seen_header and not seen_idat and size==13
            body=exact(stream,size);crc=zlib.crc32(body,crc)
            assert struct.unpack('>IIBBBBB',body)==(n,n,16,2 if channels==3 else 0,0,0,0)
            seen_header=True
        elif tag==b'IDAT':
            assert seen_header and not dec.eof
            seen_idat=True
            left=size
            while left:
                part=exact(stream,min(left,1<<20));left-=len(part);crc=zlib.crc32(part,crc)
                # Never let the inflater allocate the full decoded image at once.
                while part:
                    output=dec.decompress(part,stride*32)
                    part=dec.unconsumed_tail
                    assert not dec.unused_data
                    tail.extend(output);pos=0
                    while len(tail)-pos>=stride:
                        assert tail[pos]==0 and count<n,('unexpected row or encoder filter',count)
                        yield np.frombuffer(bytes(tail[pos+1:pos+stride]),dtype='>u2').reshape(n,channels)
                        count+=1;pos+=stride
                    if pos:del tail[:pos]
            if dec.eof:assert not tail
        elif tag==b'IEND':
            assert size==0 and seen_header and seen_idat and dec.eof and not dec.unused_data and not dec.unconsumed_tail
            assert count==n and not tail
            assert struct.unpack('>I',exact(stream,4))[0]==crc and stream.read(1)==b''
            return
        else:raise AssertionError(('unexpected linear data map chunk',tag))
        assert struct.unpack('>I',exact(stream,4))[0]==crc,('PNG CRC failure',tag)

def grid(n):
    # Uniformly sample the first and last as well as all interior rows/columns.
    return np.unique(np.rint(np.linspace(0,n-1,min(n,512))).astype(np.int64))

def read_maps(root):
    root=Path(root);receipt=json.loads((root/'bake.json').read_bytes());n=receipt['resolution']
    assert n in (128,256,512,1024,2048,4096)
    xs=grid(n);ys=xs.copy();ret={int(y):i for i,y in enumerate(ys)}
    samples=len(xs);normal=np.empty((samples,samples,3),np.float64);ao=np.empty((samples,samples),np.float64)
    lengths=[2.,0.];min_z=1.;ao_range=[1.,0.];covered=0
    for kind,ch in [('normal',3),('ao',1),('coverage',1)]:
        with (root/(kind+'.png')).open('rb') as stream:
            for i,row in enumerate(rows(stream,n,ch)):
                y=n-1-i;codes=row
                if kind=='coverage':
                    assert np.all(codes==65535),('missing or partially covered texel',n,y,int(np.min(codes)))
                    covered+=n
                elif kind=='normal':
                    vec=codes.astype(np.float64)/32767.5-1
                    L=np.linalg.norm(vec,axis=1);z=float(vec[:,2].min())
                    lengths[0]=min(lengths[0],float(L.min()));lengths[1]=max(lengths[1],float(L.max()));min_z=min(min_z,z)
                    assert L.min()>.92 and L.max()<1.08 and z>.55,('invalid normal texel',y,float(L.min()),float(L.max()),z)
                    if y in ret:normal[ret[y]]=vec[xs]
                else:
                    lo=float(row.min())/65535;hi=float(row.max())/65535
                    assert lo>0,('zero AO pixel in open fixture',y)
                    ao_range[0]=min(ao_range[0],lo);ao_range[1]=max(ao_range[1],hi)
                    if y in ret:ao[ret[y]]=row[xs,0].astype(np.float64)/65535
    assert covered==n*n
    u,v=np.meshgrid((xs+.5)/n,(ys+.5)/n)
    assert np.isfinite(normal).all() and np.isfinite(ao).all()
    return n,u,v,unit(normal),ao,dict(all_rows_crc=True,coverage_pixels=covered,normal_length_range=lengths,min_normal_z=min_z,
                                     ao_range=ao_range,normal_and_ao_pixels_checked=n*n,analytic_grid=[samples,samples])

def analytic(u,v):
    phase=2*np.pi*(u+.35*v);q=(v-.5-.14*(u-.5))/.09
    bx=(u-.72)/.1;by=(v-.72)/.08
    wave=.0024*np.sin(phase);g=-.008*np.exp(-q*q);b=.0025*np.exp(-bx*bx-by*by);h=wave+g+b
    hu=.0024*2*np.pi*np.cos(phase)+.016*q*np.exp(-q*q)*(-.14/.09)-b*2*bx/.1
    hv=.0024*2*np.pi*.35*np.cos(phase)+.016*q*np.exp(-q*q)/.09-b*2*by/.08
    return q,unit(np.stack([-hu/((2*np.pi/3)*(.075+h)),-hv/.16,np.ones_like(h)],axis=2))

def measure(primary,flat):
    n,u,v,normals,ao,scan=read_maps(primary);q,want=analytic(u,v)
    center=(u>.04)&(u<.96)&(v>.04)&(v<.96);boundary=~center
    err=angles(normals,want);flip=normals.copy();flip[:,:,1]*=-1;wrong_angle=angles(flip,want)
    actual=summary(err[center]);wrong=summary(wrong_angle[center])
    assert actual[1]<3.5 and actual[2]<8 and wrong[2]>actual[2]+20,('normal convention',actual,wrong)
    slopes=center&(np.abs(want[:,:,1])>.15)
    groove_real=summary(err[slopes]);groove_wrong=summary(wrong_angle[slopes])
    assert groove_wrong[1]>groove_real[1]+12
    signs={}
    for label,s in [('positive',1),('negative',-1)]:
        cond=(want[:,:,1]*s>.15)&center
        good=normals[:,:,1][cond]*s>.05
        assert cond.sum()>len(u)**2*.035 and good.mean()>.975,(label,float(good.mean()))
        signs[label]=dict(total=int(cond.sum()),correct=int(good.sum()))
    bd=summary(err[boundary]);assert bd[2]<9,('boundary',bd)
    trans=(u>.14)&(u<.86)
    masks=dict(valley=trans&(np.abs(q)<.22),lower_shoulder=trans&(v>.12)&(v<.27),upper_shoulder=trans&(v>.80)&(v<.89),
               slope_a=trans&(q>-.95)&(q<-.45),slope_b=trans&(q>.45)&(q<.95))
    areas={k:summary(ao[z]) for k,z in masks.items()}
    med=areas['valley'][1]
    assert med<min(areas['lower_shoulder'][1],areas['upper_shoulder'][1])-.025,(areas)
    assert min(areas[k][1] for k in ('lower_shoulder','upper_shoulder'))>.80
    fn,fu,fv,ref,fao,flat_scan=read_maps(flat)
    fq,_=analytic(fu,fv);fval=(fu>.14)&(fu<.86)&(np.abs(fq)<.22)
    flat_ang=summary(np.degrees(np.arccos(np.clip(ref[:,:,2],-1,1))))
    flat_med=float(np.median(fao));flat_val=float(np.median(fao[fval]))
    assert flat_ang[2]<4 and flat_med>.94 and flat_val>med+.04,(flat_ang,flat_med,flat_val,med)
    return dict(resolution=n,full_scan=scan,normal_angle=actual,inverted_green_angle=wrong,boundary_angle=bd,
                groove_angle=groove_real,inverted_green_in_groove_angle=groove_wrong,green_signs=signs,ao_regions=areas,
                flat_resolution=fn,flat_scan=flat_scan,flat_normal_angle=flat_ang,flat_AO_median=flat_med,flat_AO_at_valley=flat_val)

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('primary',type=Path);p.add_argument('--flat',required=True,type=Path)
    print('NONAUTHOR_LARGE_CURVED_BAKE',json.dumps(measure(**vars(p.parse_args()))))
