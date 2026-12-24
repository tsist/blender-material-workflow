# SPDX-License-Identifier: GPL-3.0-or-later
"""Independent numeric acceptance of an open, cylindrical relief/flat-reference bake.

Read original linear PNG16 bytes, compare against analytic fixture normals;
coverage, boundary and AO tests deliberately use actual rendered pixels.
"""
import argparse
import json
from pathlib import Path
import struct
import zlib
import numpy as np

def png16(path,color,channels):
    raw=path.read_bytes();assert raw[:8]==b'\x89PNG\r\n\x1a\n'
    offset=8;tags=[];chunks=[]
    while offset<len(raw):
        size,tag=struct.unpack_from('>I4s',raw,offset);body=raw[offset+8:offset+8+size]
        assert zlib.crc32(tag+body)==struct.unpack_from('>I',raw,offset+8+size)[0],path.name
        tags.append(tag)
        if tag==b'IHDR':
            width,height,bits,fmt,compression,filtering,interlace=struct.unpack('>IIBBBBB',body)
            assert width==height and width>=64 and (bits,fmt,compression,filtering,interlace)==(16,color,0,0,0)
        elif tag==b'IDAT':chunks.append(body)
        elif tag==b'IEND':assert size==0
        else:raise AssertionError(('unexpected metadata on a linear data map',path.name,tag))
        offset+=size+12
    assert tags[0]==b'IHDR' and tags[-1]==b'IEND' and set(tags[1:-1])=={b'IDAT'}
    raw_rows=np.frombuffer(zlib.decompress(b''.join(chunks)),np.uint8).reshape(height,1+width*channels*2)
    assert np.all(raw_rows[:,0]==0),path.name  # Fixed exporter deliberately uses PNG filter 0.
    return np.ascontiguousarray(raw_rows[::-1,1:]).view('>u2').reshape(height,width,channels)

def unit(x):
    return x/np.maximum(np.linalg.norm(x,axis=2,keepdims=True),1.e-12)

def angles(a,b):
    return np.degrees(np.arccos(np.clip((a*b).sum(axis=2),-1,1)))

def measured(root):
    normal=png16(root/'normal.png',2,3).astype(np.float64)/65535
    ao=png16(root/'ao.png',0,1)[:,:,0].astype(np.float64)/65535
    coverage=png16(root/'coverage.png',0,1)[:,:,0]
    assert normal.shape[:2]==ao.shape==coverage.shape
    assert np.count_nonzero(coverage!=65535)==0,('coverage not complete',int(np.count_nonzero(coverage!=65535)))
    vec=normal*2-1
    length=np.linalg.norm(vec,axis=2)
    assert np.isfinite(vec).all() and length.min()>.92 and length.max()<1.08, (length.min(),length.max())
    assert vec[:,:,2].min()>.55, 'Surface is open and front-facing; normals should not point inward.'
    return unit(vec),ao

def theory(n):
    u,v=np.meshgrid((np.arange(n)+.5)/n,(np.arange(n)+.5)/n)
    phase=2*np.pi*(u+.35*v)
    q=(v-.5-.14*(u-.5))/.09
    bx=(u-.72)/.1;by=(v-.72)/.08
    wav=.0024*np.sin(phase);groove=-.008*np.exp(-q*q);bump=.0025*np.exp(-bx*bx-by*by)
    h=wav+groove+bump
    hu=.0024*2*np.pi*np.cos(phase)+.016*q*np.exp(-q*q)*(-.14/.09)-bump*2*bx/.1
    hv=.0024*2*np.pi*.35*np.cos(phase)+.016*q*np.exp(-q*q)/.09-bump*2*by/.08
    t=-hu/((2*np.pi/3)*(.075+h));b=-hv/.16
    return u,v,q,unit(np.stack([t,b,np.ones_like(t)],axis=2))

def summary(vals):
    a=np.asarray(vals);return [float(np.min(a)),float(np.median(a)),float(np.percentile(a,95)),float(np.max(a))]

def inspect(primary,flat=None):
    normals,ao=measured(primary);n=ao.shape[0];u,v,q,want=theory(n)
    center=(u>.04)&(u<.96)&(v>.04)&(v<.96)
    boundary=(u<=.04)|(u>=.96)|(v<=.04)|(v>=.96)
    err=angles(normals,want)
    flipped=normals.copy();flipped[:,:,1]*=-1
    wrong_axis=angles(flipped,want)
    actual=summary(err[center]);wrong=summary(wrong_axis[center])
    assert actual[1]<3.5 and actual[2]<8,('analytic normals',actual)
    assert wrong[2]>actual[2]+20,('green convention',actual,wrong)
    groove_mask=center&(np.abs(want[:,:,1])>.15)
    groove_real=summary(err[groove_mask]);groove_wrong=summary(wrong_axis[groove_mask])
    assert groove_wrong[1]>groove_real[1]+12,('green convention at both groove slopes',groove_real,groove_wrong)
    signs={}
    for lbl,cond in [('positive',(want[:,:,1]>.15)&center),('negative',(want[:,:,1]<-.15)&center)]:
        expected=1 if lbl=='positive' else -1
        assert cond.sum()>n*n*.035
        ok=(normals[:,:,1][cond]*expected>.05)
        signs[lbl]=dict(total=int(cond.sum()),correct=int(ok.sum()))
        assert ok.mean()>.975,(lbl,signs)
    # Check all four nonperiodic image margins for valid direction and consistent shape;
    # the high geometry extends beyond the low margin on both axes.
    boundary_error=summary(err[boundary])
    assert boundary_error[2]<9,('boundary normal mismatch',boundary_error)
    transverse=(u>.14)&(u<.86)
    valley=transverse&(np.abs(q)<.22)
    lower_shoulder=transverse&(v>.12)&(v<.27)
    upper_shoulder=transverse&(v>.80)&(v<.89)
    slope_a=transverse&(q>-.95)&(q<-.45)
    slope_b=transverse&(q>.45)&(q<.95)
    areas={k:summary(ao[m]) for k,m in [('valley',valley),('lower_shoulder',lower_shoulder),('upper_shoulder',upper_shoulder),('slope_a',slope_a),('slope_b',slope_b)]}
    assert areas['valley'][1]<min(areas['lower_shoulder'][1],areas['upper_shoulder'][1])-.025,('physical AO contrast',areas)
    assert np.count_nonzero(ao==0)==0 and min(areas[k][1] for k in ('lower_shoulder','upper_shoulder'))>.80
    result=dict(resolution=n,covered=int(n*n),normal_angle=actual,green_inverted_angle=wrong,
                boundary_angle=boundary_error,groove_angle=groove_real,groove_green_inverted_angle=groove_wrong,green_signs=signs,ambient_occlusion=areas)
    if flat:
        reference,fao=measured(flat);assert fao.shape==ao.shape
        reference_angle=summary(np.degrees(np.arccos(np.clip(reference[:,:,2],-1,1))))
        flat_median=float(np.median(fao));flat_valley=float(np.median(fao[valley]))
        assert reference_angle[2]<4 and flat_median>.94 and flat_valley>areas['valley'][1]+.04
        result.update(reference_normal_angle=reference_angle,reference_AO_median=flat_median,reference_AO_at_valley=flat_valley)
    return result

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('primary',type=Path);p.add_argument('--flat',type=Path)
    print('NONAUTHOR_CURVED_MESH_BAKE',json.dumps(inspect(**vars(p.parse_args()))))
