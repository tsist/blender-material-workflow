"""Portable six-channel fill sources. Publishing freezes an already-computed graph+receipt, not an asset-library release."""
from pathlib import Path
import os, shutil, struct, tempfile, re
from . import author_graph as c, author_graph_io as io

def req(value,why): c.check(value,why)
def pin(x): return isinstance(x,str) and re.fullmatch(r'[0-9a-f]{64}',x)
def safe(p,directory=False):
    # Walk the literal path, not just the resolved path. No external dependency aliases.
    req('..' not in p.parts and all(not k.is_symlink() for k in [p,*p.parents]),'nonportable path or symlink')
    if not p.exists(): raise FileNotFoundError(str(p))
    req(p.is_dir() if directory else p.is_file(),'not a regular package member')
def read(p,h,limit):
    safe(p);req(pin(h),'invalid expected sha256')
    req(p.stat().st_size<=limit,'oversize package member');b=p.read_bytes()
    req(c.digest(b)==h,'source sha mismatch');return b
def collect(graph,gsha,cook,csha,emit):
    raw=read(graph,gsha,2**20);g=io.parse(raw);c.validate(g);emit('author.json',raw)
    safe(cook,True);rb=read(cook/'manifest.json',csha,2**20);m=io.parse(rb)
    req(isinstance(m,dict) and m.get('schema')=='wm.material.graph-cook/1' and m.get('engine')==c.ENGINE,'unsupported cook schema')
    req((m.get('source_sha256'),m.get('graph_id'),m.get('revision'),m.get('period_m'))==(gsha,g['graph_id'],g['revision'],g['period_m']),'cook does not belong to this source')
    req(m.get('output_origin')=='png_top_left_v_high','image origin mismatch')
    prm=m.get('parameters');req(isinstance(prm,dict) and set(prm)==set(g['parameters']),'missing resolved parameter')
    req(all(c.num(prm[k],v['min'],v['max']) for k,v in g['parameters'].items()),'parameter out of bounds')
    deps=c.derivations(g,prm);req(m.get('derivations')==deps,'derived Normal mismatch')
    res=m.get('resolution');req(isinstance(res,list) and len(res)==2 and type(res[0]) is int and res[0]==res[1] and 2<=res[0]<=2048,'unsupported cook size')
    uv=m.get('uv_offset');req(isinstance(uv,list) and len(uv)==2 and all(c.num(x,-1e9,1e9) for x in uv),'invalid uv offset')
    O=m.get('outputs');req(isinstance(O,dict) and set(O)==set(g['outputs']) and sorted(o['role'] for o in g['outputs'].values())==sorted(c.ROLES),'expected exactly one of six graph roles')
    emit('maps/manifest.json',rb);channels={}
    for k,go in sorted(g['outputs'].items()):
        o=O[k];r=go['role'];tp,sp=c.ROLES[r];n=1 if tp=='scalar' else 3
        req(isinstance(o,dict) and (o.get('file'),o.get('role'),o.get('type'),o.get('colorspace'),o.get('channels'),o.get('width'),o.get('height'),o.get('bits'))==(k+'.png',r,tp,sp,n,*res,16),'invalid channel metadata or reference path')
        if r=='height':req((o.get('unit'),o.get('encoding'))==('normalized','unit_interval'),'Height must be normalized')
        if r=='normal':req((o.get('basis'),o.get('encoding'))==('tangent_opengl_positive_y','signed_unit_to_unorm'),'Normal basis mismatch')
        img=read(cook/o['file'],o['sha256'],32*2**20)
        req(img[:16]==b'\x89PNG\r\n\x1a\n\0\0\0\rIHDR' and img[16:29]==struct.pack('>IIBBBBB',*res,16,0 if n==1 else 2,0,0,0),'bad PNG format/dimensions')
        # SHA pins the exact cooked image; this handoff does not re-synthesise the material.
        entry=dict(o);entry['file']='maps/'+o['file'];entry['output_id']=k
        emit(entry['file'],img);channels[r]=entry
    return dict(schema='wm.material.fill-source/1',producer='designer',consumer='painter.linked-fill',status='local-candidate',
        source=dict(file='author.json',graph_id=g['graph_id'],revision=g['revision'],sha256=gsha),cook=dict(file='maps/manifest.json',sha256=csha),
        period_m=g['period_m'],parameters=prm,uv_offset=uv,resolution=res,output_origin=m['output_origin'],channels=channels,normal_derivations=deps)
def freeze(graph,gsha,cook,csha,dst):
    safe(dst.parent,True);req(dst.name not in ('','.','..'),'bad destination')
    with io.lock(dst):
        if dst.exists() or dst.is_symlink():raise FileExistsError(str(dst))
        t=Path(tempfile.mkdtemp(prefix='.new-fill-',dir=dst.parent))
        try:
            (t/'maps').mkdir()
            m=collect(graph,gsha,cook,csha,lambda k,b:io.atom(t/k,b,True))
            raw=c.jsonbytes(m);io.atom(t/'fill.json',raw,True)
            verify(t/'fill.json',c.digest(raw))
            os.rename(t,dst);io.syncdir(dst.parent)
            return dict(file=str(dst/'fill.json'),sha256=c.digest(raw),graph_id=m['source']['graph_id'],revision=m['source']['revision'],role_count=len(m['channels']))
        finally:
            if t.exists():shutil.rmtree(t)
def verify(file,expected):
    req(file.name=='fill.json','expected fill.json');raw=read(file,expected,2**20);m=io.parse(raw)
    req(isinstance(m,dict) and isinstance(m.get('source'),dict) and isinstance(m.get('cook'),dict),'bad fill source')
    root=file.parent;seen={'fill.json'}
    def note(k,_):seen.add(k)
    canonical=collect(root/'author.json',m['source'].get('sha256'),root/'maps',m['cook'].get('sha256'),note)
    req(c.jsonbytes(canonical)==raw,'manifest differs from derived portable fill contract')
    req(set(p.name for p in root.iterdir())=={'fill.json','author.json','maps'} and set('maps/'+p.name for p in (root/'maps').iterdir()) == {s for s in seen if s.startswith('maps/')},'unexpected bundle member')
    return dict(file=str(file),sha256=expected,source=canonical['source'],channels=canonical['channels'],normal_derivations=canonical['normal_derivations'],verified_roles=len(canonical['channels']))
