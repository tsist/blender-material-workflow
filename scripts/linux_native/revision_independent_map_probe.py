# SPDX-License-Identifier: GPL-3.0-or-later
"""Independent lossless PNG decode of a known two-surface revision fixture.

No Surface helpers, Blender, Pillow RGB conversion, or Rust comparator used.
The actual files' code values are checked at every texel/role/target, in the
lower-left coordinate convention. Then compare both native protection reports.
"""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import struct
import zlib


def key(p): return sha256(Path(p).read_bytes()).hexdigest()

def paeth(a,b,c):
    p=a+b-c; A=abs(p-a); B=abs(p-b); C=abs(p-c)
    return a if A<=B and A<=C else (b if B<=C else c)

def png(path):
    b=Path(path).read_bytes(); assert b[:8]==b'\x89PNG\r\n\x1a\n'
    at=8;chunks=[];tags=[];seen=False
    while at<len(b):
        n,t=struct.unpack_from('>I4s',b,at);at+=8;body=b[at:at+n]
        assert len(body)==n and len(b)>=at+n+4 and zlib.crc32(t+body)==struct.unpack_from('>I',b,at+n)[0]
        tags.append(t);at+=n+4
        if t==b'IHDR':
            assert len(tags)==1 and n==13
            W,H,depth,color,compression,filter_method,interlace=struct.unpack('>IIBBBBB',body)
            assert W==H and 64<=W<=2048 and (color,depth) in ((0,8),(0,16),(2,16)) and (compression,filter_method,interlace)==(0,0,0)
        elif t==b'IDAT':
            assert tags[0]==b'IHDR';chunks.append(body);seen=True
        elif t==b'IEND':
            assert n==0 and at==len(b) and seen;break
        else:
            assert t in (b'sRGB',b'gAMA',b'cHRM',b'pHYs') and not seen and tags.count(t)==1,(path,t)
    assert tags[-1]==b'IEND'
    chan=3 if color==2 else 1;bpp=chan*(depth//8);stride=W*bpp
    d=zlib.decompressobj();raw=d.decompress(b''.join(chunks),H*(stride+1)+1)
    assert len(raw)==H*(stride+1) and d.eof and not d.unused_data and not d.unconsumed_tail
    prev=bytearray(stride);converted=[]
    for y in range(H):
        off=y*(stride+1);f=raw[off];assert f<=4
        row=bytearray(raw[off+1:off+1+stride])
        if f:
            for i in range(stride):
                a=row[i-bpp] if i>=bpp else 0;b=prev[i];c=prev[i-bpp] if i>=bpp else 0
                v=(a,b,(a+b)//2,paeth(a,b,c))[f-1];row[i]=(row[i]+v)&255
        prev=row
        codes=tuple(row) if depth==8 else struct.unpack('>'+str(W*chan)+'H',row)
        if chan==3:codes=tuple(tuple(codes[x:x+3]) for x in range(0,len(codes),3))
        converted.append(codes)
    return (W,H,depth,chan,tuple(reversed(converted)))

def load(manifest):
    obj=json.loads(manifest.read_bytes());assert obj['schema']=='surface.assembly.v1'
    t={}
    for q in obj['targets']:
        k=(q['object'],q['slot']);assert k not in t and q['slot']==0 and q['uv']=='AtlasUV' and q['resolution']==64
        t[k]=q;assert set(q['maps'])=={'base_color','roughness','metallic'}
        for role,desc in q['maps'].items():
            assert key(manifest.parent/desc['path'])==desc['sha256']
    assert set(t)=={('Facade Panel',0),('Sill Panel',0)}
    return obj,t

def expected_delta(x,y):
    if 4<=x<=11 and 6<=y<=10:return 4096
    if 19<=x<=22 and 18<=y<=21:return -1536
    return 0

def is_protected(x,y):return x>=32 or y>=38

def probe(before,after,white,author_before,author_after,mask8,mask16,proof8,proof16):
    a,old=load(before);b,new=load(after)
    assert a['white_sha256']==b['white_sha256']==key(white)
    assert a['author_sha256']==key(author_before) and b['author_sha256']==key(author_after) and a['author_sha256']!=b['author_sha256']
    same={};observed=[];maxdelta=0;pixel_count=0
    for k,lhs in old.items():
        rhs=new[k];assert (lhs['uv'],lhs['resolution'])==(rhs['uv'],rhs['resolution'])
        for role,p in lhs['maps'].items():
            q=rhs['maps'][role];assert {i:v for i,v in p.items() if i not in ('path','sha256')}=={i:v for i,v in q.items() if i not in ('path','sha256')}
            v1=png(before.parent/p['path']);v2=png(after.parent/q['path']);assert v1[:4]==v2[:4]==(64,64,16,3 if role=='base_color' else 1)
            pixel_count+=64*64
            if k==('Facade Panel',0) and role=='roughness':
                for y in range(64):
                    for x in range(64):
                        val=v2[4][y][x]-v1[4][y][x];assert val==expected_delta(x,y),(x,y,val)
                        if val:
                            observed.append((x,y));maxdelta=max(maxdelta,abs(val));assert not is_protected(x,y)
            else:assert p['sha256']==q['sha256'] and v1[4]==v2[4];same[f'{k[0]}:{role}']=p['sha256']
    assert len(observed)==56 and maxdelta==4096 and len(same)==5
    first=sorted(observed,key=lambda xy:(-xy[1],xy[0]))[0];assert first==(19,21)
    mask_data={}
    for bits,mask,proof in [(8,mask8,proof8),(16,mask16,proof16)]:
        m=png(mask);assert m[:4]==(64,64,bits,1)
        values=m[4];n=sum(int(values[y][x]!=0) for y in range(64) for x in range(64));assert n==2880
        for y in range(64):
            for x in range(64):assert bool(values[y][x])==is_protected(x,y),(bits,x,y)
        p=json.loads(proof.read_bytes());assert p['schema']=='surface.revision-maps.proof.v1' and p['origin']=='bottom_left' and not p['accepted']
        assert p['white_sha256']==key(white) and p['author_sha256']=={'before':key(author_before),'after':key(author_after)} and p['manifest_sha256']=={'before':key(before),'after':key(after)}
        rows={(r['object'],r['slot']):r for r in p['targets']};assert rows.keys()==old.keys()
        for k,t in old.items():
            r=rows[k];assert r['uv']=='AtlasUV' and r['resolution']==64
            if k[0]=='Facade Panel':
                assert set(r['changed'])=={'roughness'} and r['protection_bits']==bits and r['protection_sha256']==key(mask)
                c=r['changed']['roughness'];assert c['before']==t['maps']['roughness']['sha256'] and c['after']==new[k]['maps']['roughness']['sha256']
                for keyname,want in [('changed',len(observed)),('protected',n),('violations',0),('peak_code_delta',maxdelta),('first_change_xy',list(first)),('first_violation_xy',None)]:assert c[keyname]==want,(bits,keyname,c[keyname],want)
                assert r['unchanged']=={role:t['maps'][role]['sha256'] for role in ('base_color','metallic')}
            else:assert not r['changed'] and r['protection_sha256'] is None and r['protection_bits'] is None and r['unchanged']=={role:row['sha256'] for role,row in t['maps'].items()}
        w={(r['object'],r['slot']):r for r in p['real_geometry_uv']};assert w.keys()==old.keys() and all(r['uv']=='AtlasUV' and r['assigned_faces']>0 for r in w.values())
        mask_data[str(bits)]={'nonzero_protected':n,'active_code_min':min(v for row in values for v in row if v),'active_code_max':max(v for row in values for v in row),'changed_protected':0,'proof_matches_independent_codes':True}
    return {'pixels_per_map':4096,'paired_map_pixels_compared':pixel_count,'source_and_author_manifests_match':True,'changed_role':'Facade Panel roughness','changed_texels':len(observed),'first_change_bottom_left':first,'largest_abs_code_change':maxdelta,'other_maps_byte_identical':same,'protect':mask_data}

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    for x in ('before','after','white','author-before','author-after','mask8','mask16','proof8','proof16'):p.add_argument('--'+x,required=True,type=Path)
    print('NONAUTHOR_REVISION_EXACT_MAPS',json.dumps(probe(**vars(p.parse_args()))))
