"""Explicit local, externally pinned precomputed cook. No persistent shared cache/engine globals."""
import os, platform, shutil, stat, sys, tempfile,zlib
from pathlib import Path as P
from . import author_graph as c, author_graph_io as io
ck=c.check
def hd(b):return c.digest(b)
def sig(o):return hd(c.jsonbytes(o))
def proof_engine():
 return {'fingerprint_protocol':'wm.material.role-dag/1','kernel':hd(P(c.__file__).read_bytes()),'encoder':hd(P(io.__file__).read_bytes()),'planner':hd(P(__file__).read_bytes()),'python':[platform.python_implementation(),*sys.version_info[:3]],'platform':[sys.platform,platform.machine(),sys.byteorder],'libc':list(platform.libc_ver()),'zlib':[zlib.ZLIB_VERSION,zlib.ZLIB_RUNTIME_VERSION],'graph_engine':c.ENGINE}
def normalized(g,b,sz,offset):
 order,types=c.validate(g);ck(g['outputs'] and type(sz)==int and 4<=sz<=2048,'invalid resolution or no outputs');ck(sz**2*4*sum(1 if types[k]=='scalar' else 3 for k in order)<=512*1024**2,'reference buffer budget')
 ck(type(b) is dict and all(k in g['parameters'] and c.num(v,g['parameters'][k]['min'],g['parameters'][k]['max']) for k,v in b.items()),'bad parameter binding')
 ck(isinstance(offset,(list,tuple)) and len(offset)==2 and all(c.num(v,-4096,4096) for v in offset),'bad UV offset')
 return {k:b.get(k,p['default']) for k,p in g['parameters'].items()}
def keys(g,source,params,sz,uv,eng):
 edge={'mix':('a','b','factor'),'add_unit':('a','b'),'remap':('source',),'smooth_remap':('source',),'height_to_normal':('source',),'tile_noise':(),'noise':(),'value':(),'color':()};nodes=g['nodes'];memo={};closures={}
 def val(x):
  if isinstance(x,list):return [val(i) for i in x]
  if isinstance(x,dict):return {'parameter':x['param'],'value':params[x['param']]}
  return x
 def node(k):
  if k in memo:return memo[k]
  n=nodes[k]; ck(n['op'] in edge,'unsupported dependency op'); inputs=edge[n['op']]
  es={slot:{'node':n[slot],'digest':node(n[slot])} for slot in inputs}
  memo[k]=sig({'id':k,'parameters':{p:val(x) for p,x in n.items() if p not in inputs},'edges':es})
  closures[k]={k}.union(*(closures[n[s]] for s in inputs));return memo[k]
 ctx={'source_sha256':source,'graph':g['graph_id'],'schema':g['schema'],'revision':g['revision'],'engine':eng,'period_m':g['period_m'],'size':sz,'uv':list(uv),'texel_origin':'png_top_left_v_high'}
 return {oid:sig({'context':ctx,'output_id':oid,'role':o['role'],'type_encoding':c.ROLES[o['role']],'endpoint':node(o['node'])}) for oid,o in g['outputs'].items()},closures
def bounded(p,limit):
 ck(p.is_file() and not p.is_symlink(),'missing or symlink input: '+p.name)
 with p.open('rb') as f:
  ck(stat.S_ISREG(os.fstat(f.fileno()).st_mode),'not regular')
  b=f.read(limit+1);ck(len(b)<=limit,'oversized prior artifact');return b
def meta(i,r,sz,hash_):
 t,space=c.ROLES[r];o=dict(role=r,type=t,colorspace=space,file=i+'.png',sha256=hash_,bits=16,channels=1 if t=='scalar' else 3,width=sz,height=sz)
 if r=='normal':o.update(basis='tangent_opengl_positive_y',encoding='signed_unit_to_unorm')
 if r=='height':o.update(encoding='unit_interval',unit='normalized')
 return o
def ticket(eng,m,src,k):return dict(schema='wm.material.local-cook-proof/1',engine=eng,prior_manifest_sha256=m,source_sha256=src,role_keys=k)
def cook(g,src,sz,b,dst,uv,seed,prior,proof,ph):
 params=normalized(g,b,sz,uv);eng=proof_engine();ks,closures=keys(g,src,params,sz,uv,eng)
 if seed:
  ck(all(x is None for x in (prior,proof,ph)),'seed and incremental arguments conflict')
  result=io.cook(g,src,sz,b,dst,uv)
  return dict(result,reuse_proof=ticket(eng,result['manifest_sha256'],src,ks),reuse={'kind':'seed-full','rebuilt':sorted(ks),'reused':[]})
 ck(all(x is not None for x in (prior,proof,ph)),'need pinned proof and prior cook directory')
 ck(prior.is_dir() and not prior.is_symlink(),'invalid prior cook'); ck(dst.resolve()!=prior.resolve() and not dst.resolve().is_relative_to(prior.resolve()),'output overlaps source cook')
 pb=bounded(proof,65536);ck(hd(pb)==ph,'previous proof checksum mismatch')
 t=io.parse(pb);c.keys(t,'schema','engine','prior_manifest_sha256','source_sha256','role_keys')
 ck(t['schema']=='wm.material.local-cook-proof/1' and t['engine']==eng,'unsupported prior producer or schema: full seed required')
 ck(t['source_sha256']==src,'prior source identity changed: full seed required')
 mb=bounded(prior/'manifest.json',65536);ck(hd(mb)==t['prior_manifest_sha256'],'previous manifest checksum mismatch');m=io.parse(mb)
 ck(m['schema']=='wm.material.graph-cook/1' and m['engine']==c.ENGINE and m['source_sha256']==src and m['graph_id']==g['graph_id'] and m['revision']==g['revision'] and m['period_m']==g['period_m'],'prior manifest incompatible')
 dim=m['resolution'];ck(type(dim)==list and len(dim)==2 and dim[0]==dim[1],'invalid prior size');oldsz=dim[0]
 oldparams=normalized(g,m['parameters'],oldsz,m['uv_offset']);oldkeys,_=keys(g,src,oldparams,oldsz,m['uv_offset'],eng)
 ck(t['role_keys']==oldkeys and set(m['outputs'])==set(ks),'previous role fingerprint mismatch')
 ck({p.name for p in prior.iterdir()}=={'manifest.json'}|{i+'.png' for i in ks},'unexpected/missing member')
 same=sorted(i for i in ks if ks[i]==oldkeys[i]);dirty=sorted(set(ks)-set(same))
 ck(dst.name not in ('','.','..'),'bad destination')
 with io.lock(dst):
  ck(not dst.exists() and not dst.is_symlink(),'resources destination exists')
  tmp=P(tempfile.mkdtemp(dir=dst.parent,prefix='.incremental-'))
  try:
   outs={}
   for i,o in g['outputs'].items():
    entry=m['outputs'][i];ck(entry==meta(i,o['role'],oldsz,entry['sha256']),'previous role metadata mismatch')
    buf=bounded(prior/(i+'.png'),oldsz*oldsz*6+oldsz*8+131072);ck(hd(buf)==entry['sha256'],'prior map checksum mismatch: '+i)
    if i in same:io.atom(tmp/(i+'.png'),buf,True);outs[i]=entry
   if dirty:
    nodes=set().union(*(closures[g['outputs'][i]['node']] for i in dirty))
    sub={**g,'nodes':{k:n for k,n in g['nodes'].items() if k in nodes},'outputs':{i:g['outputs'][i] for i in dirty}}
    fields=c.evaluate(sub,sz,sz,b,uv)
    for i in dirty:
     r=g['outputs'][i]['role'];t,space=c.ROLES[r];buf=io.png16(fields[i],sz,sz,1 if t=='scalar' else 3,space);outs[i]=meta(i,r,sz,hd(buf));io.atom(tmp/(i+'.png'),buf,True)
   receipt=dict(schema='wm.material.graph-cook/1',engine=c.ENGINE,graph_id=g['graph_id'],source_sha256=src,revision=g['revision'],resolution=[sz,sz],period_m=g['period_m'],parameters=params,derivations=c.derivations(g,params),uv_offset=list(uv),output_origin='png_top_left_v_high',outputs=outs)
   mr=c.jsonbytes(receipt);io.atom(tmp/'manifest.json',mr,True);os.rename(tmp,dst);io.syncdir(dst.parent)
   return dict(manifest=str(dst/'manifest.json'),manifest_sha256=hd(mr),**receipt,reuse_proof=ticket(eng,hd(mr),src,ks),reuse={'kind':'incremental','rebuilt':dirty,'reused':same})
  finally:
   if tmp.exists():shutil.rmtree(tmp)
