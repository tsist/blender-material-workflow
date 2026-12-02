import hashlib,json,struct,subprocess
from pathlib import Path
import numpy as np
from scipy.ndimage import distance_transform_edt,binary_erosion
from PIL import Image,ImageDraw

N=256
p=Path('inputs')
res=Path('evidence')
res.mkdir(exist_ok=True)
def read(name):return json.loads((p/(name+'.json')).read_text())
def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def load(name):
    f=p/(name+'.png')
    t=read(name)['data']['export']['channels']['roughness']
    assert sha(f)==t['sha256'] and t['color_space']=='Non-Color'
    assert struct.unpack('>IIBB',f.read_bytes()[16:26])==(N,N,16,6)
    raw=subprocess.check_output(['ffmpeg','-v','error','-i',str(f),'-frames:v','1','-f','rawvideo','-pix_fmt','rgba64be','-'])
    a=np.frombuffer(raw,'>u2').reshape(N,N,4)
    assert np.array_equal(a[...,0],a[...,1]) and np.array_equal(a[...,1],a[...,2])
    return a
names=['allfaces','slot1','slot1-margin4']
full,zero,ext=map(load,names)
s=set(read('face_ids'))
geo=read('surface')
assert geo['exact_uv']=='UVMap' and len(s)==32 and sorted({t['face'] for t in geo['triangles']})==list(range(622))
ownership=np.zeros((N,N),np.uint8)
Y,X=np.indices(ownership.shape)
for t in geo['triangles']:
    (a,b),(c,d),(e,f)=np.array(t['uv'])*[N,-N]+[-.5,N-.5]
    det=(d-f)*(a-e)+(e-c)*(b-f)
    if abs(det)<1e-10:continue
    u=((d-f)*(X-e)+(e-c)*(Y-f))/det
    v=((f-b)*(X-e)+(a-e)*(Y-f))/det
    ownership[(u>=-1e-9)&(v>=-1e-9)&(1-u-v>=-1e-9)]|=1 if t['face'] in s else 2
target=ownership==1
near=binary_erosion(target,structure=np.ones((3,3)),border_value=0)&(distance_transform_edt(target)<=4)
valid=target&(zero[...,3]>0)
assert np.all(valid[target]) and np.all((zero[...,1]==full[...,1])[binary_erosion(target,structure=np.ones((3,3)))])
assert np.all(zero[...,1][zero[...,3]==0]==0)
G=lambda a:a[...,1].astype(np.float64)/65535
g=G(zero)
dist,ind=distance_transform_edt(~valid,return_indices=True)
nearest=g[tuple(ind)]
# The finite variant retains exactly the same valid centres as the reference.
finite4=np.where(dist<=4,nearest,0)
assert np.array_equal(nearest[valid],g[valid])
assert np.array_equal(nearest,np.where(valid,g,nearest))
cases={'zero':g,'extend4_blender':G(ext),'split_fill4':finite4,'shared_allfaces':G(full),'split_full':nearest,'neighbor_only':np.where((ownership==2)&(full[...,3]>0),G(full),nearest)}
def box(a,k):return a.reshape(N//k,k,N//k,k).mean(axis=(1,3))
def expanded(a,k):return np.repeat(np.repeat(a,k,axis=0),k,axis=1)
def stats(a,b,mask):
    delta=a[mask]-b[mask]
    return {'samples':int(delta.size),'mean_signed':float(delta.mean()) if delta.size else None,'p95_abs':float(np.percentile(abs(delta),95)) if delta.size else None,'max_abs':float(abs(delta).max()) if delta.size else None}
out={}
imgs={}
for l in range(4):
    k=2**l
    core=expanded(box(valid.astype(float),k),k)==1
    crosses=(~core)&near
    hits_other=expanded(box((ownership==2).astype(float),k),k)>0
    reaches_beyond4=expanded(box((dist>4).astype(float),k),k)>0
    coarse={n:expanded(box(a,k),k) for n,a in cases.items()}
    ref=coarse['split_full']
    r={'target_far_or_core':int(core.sum()),'target_1px_eroded_to_4px':int(near.sum()),
       'mixed_footprint':int(crosses.sum()),'mixed_with_other_slot':int((crosses&hits_other).sum()),
       'mixed_beyond_4px':int((crosses&reaches_beyond4).sum()),'variants':{}}
    for n,a in coarse.items():
        vals={'core':stats(a,ref,core),'mixed':stats(a,ref,crosses),'mixed_other':stats(a,ref,crosses&hits_other)}
        assert vals['core']['max_abs']==0
        r['variants'][n]=vals
    out[str(l)]=r
    imgs[l]=(coarse,ref,crosses)
for l in range(4):
    row=out[str(l)]
    assert row['variants']['neighbor_only']['mixed_other']['samples']==row['mixed_with_other_slot']
assert out['3']['variants']['neighbor_only']['mixed_other']['max_abs']>0
assert out['3']['mixed_beyond_4px']>0 and out['3']['variants']['split_fill4']['mixed']['max_abs']>0
assert out['3']['variants']['zero']['mixed']['mean_signed']<-0.05
# Independent exact-integer direct source-footprint calculation for worst zero case.
c,ref,sel=imgs[3]
y,x=np.unravel_index(np.argmax(np.where(sel,abs(c['zero']-ref),-1)),sel.shape)
r0,c0=(int(y)//8*8,int(x)//8*8)
sl=(slice(r0,r0+8),slice(c0,c0+8))
block={'texel_xy':[int(x),int(y)],'block_xy':[c0,r0],'source_G16':int(zero[y,x,1]),
       'valid_target_centres':int(valid[sl].sum()),'control_centres':int((ownership[sl]==2).sum()),
       'values':{n:float(a[y,x]) for n,a in c.items()}}
z16=sum(map(int,zero[sl][...,1].flat))
f16=sum(map(int,zero[...,1][tuple(ind)][sl].flat))
assert np.isclose(block['values']['zero'],z16/(64*65535),rtol=0,atol=1e-15)
assert np.isclose(block['values']['split_full'],f16/(64*65535),rtol=0,atol=1e-15)
alpha=zero[...,3].astype(float)/65535
weighted=np.divide(box(g*alpha,8),box(alpha,8),out=np.zeros((32,32)),where=box(alpha,8)>0)[r0//8,c0//8]
assert abs(weighted-block['values']['zero'])>0.05
block['invalid_alpha_weighted_control']=float(weighted)
result={'filter':'linear G, repeated dyadic box equivalent direct k by k; aligned nearest block lookup, no alpha weighting',
        'receipt_sha256':{n:sha(p/(n+'.png')) for n in names},'valid_target_centres':int(valid.sum()),
        'levels':out,'independent_integer_worst_block':block}
(res/'measurement.json').write_text(json.dumps(result,indent=2)+'\n')
ims=Image.new('RGB',(5*191,228),'#191b20')
draw=ImageDraw.Draw(ims)
for i,n in enumerate([n for n in cases if n!='neighbor_only']):
    draw.text((i*191+8,6),n,fill='white')
    draw.text((i*191+8,22),f"G {c[n][y,x]:.3f}, 8x8 box",fill='white')
    ar=np.clip(c[n][...,None]*(np.ones((1,1,3))*255),0,255).astype('uint8')
    region=Image.fromarray(ar).crop((c0-8,r0-8,c0+16,r0+16)).resize((180,180),Image.Resampling.NEAREST)
    ims.paste(region,(i*191+5,42))
    draw.rectangle((i*191+65,102,i*191+124,161),outline='#ff9528',width=2)
ims.save(res/'mip3-g-box.png')
print(json.dumps(result,indent=2))
