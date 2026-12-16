"""Mesh-independent reference author graph. No Blender, file/network access or external imports."""
from array import array
from hashlib import sha256
import copy, json, math, re
SCHEMA = 'wm.material.author-graph/1'
ENGINE = 'wm.material.cpu-reference/1'
# role: (value type, file encoding); all graph arithmetic is linear.
ROLES = {'base_color': ('color3','srgb'), 'roughness': ('scalar','raw'), 'metallic': ('scalar','raw'),
         'normal': ('normal3','raw'), 'height': ('scalar','raw'), 'ao': ('scalar','raw')}
class GraphError(ValueError): pass
def check(ok, msg):
    if not ok: raise GraphError(msg)
def jsonbytes(x): return (json.dumps(x,sort_keys=True,separators=(',',':'),allow_nan=False)+'\n').encode()
def digest(x): return sha256(x).hexdigest()
def ident(s): return isinstance(s,str) and re.fullmatch(r'[a-z][a-z0-9_]{0,63}',s) is not None
def num(x,lo,hi): return type(x) in (int,float) and math.isfinite(x) and lo<=x<=hi
def keys(x,*ks): check(isinstance(x,dict) and set(x)==set(ks),'invalid fields: '+str(ks))
def blank(gid):
    check(ident(gid),'bad graph id')
    return dict(schema=SCHEMA,graph_id=gid,revision=0,period_m=[1.,1.],parameters={},nodes={},outputs={})
def validate(g):
    keys(g,'schema','graph_id','revision','period_m','parameters','nodes','outputs')
    check(g['schema']==SCHEMA and ident(g['graph_id']),'bad graph schema/id')
    check(type(g['revision']) is int and g['revision']>=0,'bad revision')
    check(isinstance(g['period_m'],list) and len(g['period_m'])==2 and all(num(v,0.0001,10000) for v in g['period_m']),'bad period metres')
    ps,ns,outs=[g[k] for k in ('parameters','nodes','outputs')]
    check(all(isinstance(v,dict) for v in (ps,ns,outs)) and len(ns)<=64 and len(ps)<=64,'invalid graph maps or size')
    for k,p in ps.items():
        check(ident(k),'bad parameter id'); keys(p,'default','min','max')
        check(num(p['min'],-1e6,1e6) and num(p['max'],p['min'],1e6) and num(p['default'],p['min'],p['max']),'bad parameter bounds')
    for k in ns: check(ident(k),'bad node id')
    order,typ,visiting=[],{},set()
    def val(x,lo=0,hi=1):
        if isinstance(x,dict):
            keys(x,'param'); q=x['param']; check(ident(q) and q in ps,'bad parameter reference'); p=ps[q]
            check(lo<=p['min']<=p['max']<=hi,'parameter range incompatible')
        else: check(num(x,lo,hi),'invalid numeric value')
    def visit(k):
        check(ident(k) and k in ns,'missing node')
        if k in typ:return typ[k]
        check(k not in visiting,'cycle'); visiting.add(k)
        n=ns[k]; check(isinstance(n,dict),'bad node'); op=n.get('op')
        if op=='value':
            keys(n,'op','value'); val(n['value']); t='scalar'
        elif op=='color':
            keys(n,'op','rgb'); check(isinstance(n['rgb'],list) and len(n['rgb'])==3,'bad color'); [val(v) for v in n['rgb']]; t='color3'
        elif op=='noise':
            keys(n,'op','cells','seed'); check(type(n['cells']) is int and 1<=n['cells']<=128 and type(n['seed']) is int and 0<=n['seed']<=0xffffffff,'bad noise'); t='scalar'
        elif op=='tile_noise':
            keys(n,'op','cells_uv','seed','detail')
            check(isinstance(n['cells_uv'],list) and len(n['cells_uv'])==2 and all(type(v) is int and 1<=v<=4096 for v in n['cells_uv']) and type(n['seed']) is int and 0<=n['seed']<=0xffffffff and num(n['detail'],0,2),'bad periodic frequency/seed/detail')
            t='scalar'
        elif op=='smooth_remap':
            keys(n,'op','source','from_min','from_max','low','high')
            check(visit(n['source'])=='scalar' and num(n['from_min'],0,1) and num(n['from_max'],0,1) and n['from_max']>n['from_min'],'bad smoothstep span')
            val(n['low']);val(n['high']);t='scalar'
        elif op=='add_unit':
            keys(n,'op','a','b'); check(visit(n['a'])==visit(n['b'])=='scalar','addition requires scalar');t='scalar'
        elif op=='remap':
            keys(n,'op','source','low','high'); check(visit(n['source'])=='scalar','remap requires scalar'); val(n['low']); val(n['high']); t='scalar'
        elif op=='mix':
            keys(n,'op','a','b','factor'); t=visit(n['a']); check(visit(n['b'])==t and t in ('scalar','color3') and visit(n['factor'])=='scalar','mix port types')
        elif op=='height_to_normal':
            keys(n,'op','source','amplitude_m'); check(visit(n['source'])=='scalar','height input requires scalar'); val(n['amplitude_m'],0,10); t='normal3'
        else:raise GraphError('unknown op')
        visiting.remove(k); order.append(k); typ[k]=t; return t
    for k in sorted(ns):visit(k)
    seen=set()
    for k,o in outs.items():
        keys(o,'role','node'); r=o['role'];check(ident(k) and isinstance(r,str) and r in ROLES and r not in seen,'bad/duplicate output role or id')
        check(visit(o['node'])==ROLES[r][0],'output type mismatch: '+r);seen.add(r)
    return order,typ
def apply(g,ops):
    validate(g); q=copy.deepcopy(g)
    check(isinstance(ops,list) and 0<len(ops)<=256,'invalid transaction')
    for op in ops:
        check(isinstance(op,dict),'invalid operation'); a=op.get('action')
        if a=='set_period':keys(op,'action','value'); q['period_m']=op['value']; continue
        keys(op,'action','kind','id','value'); k,i=op['kind'],op['id']
        check(k in ('parameters','nodes','outputs') and ident(i),'invalid target')
        check((a=='add' and i not in q[k]) or (a=='replace' and i in q[k]),'add/replace precondition')
        if a=='replace' and k=='outputs':check(isinstance(op['value'],dict) and op['value'].get('role')==q[k][i]['role'],'output role is immutable')
        q[k][i]=op['value']
    q['revision']+=1;validate(q);return q

def noise(u,v,c,seed):
    # Pixel-centred sampling of a periodic smoothstep value field. Fixed u32 mixing.
    x,y=u*c,v*c; ix,iy=math.floor(x),math.floor(y); fx,fy=x-ix,y-iy; fx*=fx*(3-2*fx); fy*=fy*(3-2*fy)
    def corner(i,j):
        h=((i%c)*0x9e3779b1 ^ (j%c)*0x85ebca77 ^ seed)&0xffffffff
        h=((h^(h>>16))*0x7feb352d)&0xffffffff; h=((h^(h>>15))*0x846ca68b)&0xffffffff
        return (h^(h>>16))/4294967295
    a,b,d,e=corner(ix,iy),corner(ix+1,iy),corner(ix,iy+1),corner(ix+1,iy+1)
    return (a+(b-a)*fx)*(1-fy)+(d+(e-d)*fx)*fy
def normal(src,x,y,w,h,period,amp):
    dx=(src[y*w+(x+1)%w]-src[y*w+(x-1)%w])*(w*amp/(2*period[0]))
    dy=(src[((y+1)%h)*w+x]-src[((y-1)%h)*w+x])*(h*amp/(2*period[1]))
    scale=.5/math.sqrt(1+dx*dx+dy*dy)
    return (.5-dx*scale,.5-dy*scale,.5+scale)
def evaluate(g,w,h,bindings=None,offset=(0,0)):
    order,types=validate(g)
    check(type(w) is int and type(h) is int and 4<=min(w,h) and max(w,h)<=2048,'unsupported resolution')
    check(bool(g['outputs']),'no outputs')
    ps=g['parameters'];bindings={} if bindings is None else bindings
    check(isinstance(bindings,dict),'bindings must be object')
    for k,v in bindings.items():check(k in ps and num(v,ps[k]['min'],ps[k]['max']),'bad parameter binding')
    def val(x):return bindings.get(x['param'],ps[x['param']]['default']) if isinstance(x,dict) else x
    check(isinstance(offset,(tuple,list)) and len(offset)==2 and all(num(v,-4096,4096) for v in offset),'bad UV offset')
    du,dv=offset[0]%1.0,offset[1]%1.0
    # Conservative preflight bound for all reference graph arrays, before evaluation.
    check(w*h*4*sum(1 if types[k]=='scalar' else 3 for k in order)<=512*1024**2,'reference buffer budget')
    fields={}
    for k in order:
        n=g['nodes'][k]; op=n['op']
        if op=='value': a=array('f',[val(n['value'])])*(w*h)
        elif op=='color':a=array('f',[val(z) for z in n['rgb']])*(w*h)
        elif op=='noise':a=array('f',(noise((x+.5)/w+du,(y+.5)/h+dv,n['cells'],n['seed']) for y in range(h) for x in range(w)))
        elif op=='tile_noise':a=tile_noise_field(w,h,n['cells_uv'],n['seed'],n['detail'],du,dv)
        elif op=='add_unit':a=array('f',(min(1.0,x+y) for x,y in zip(fields[n['a']],fields[n['b']])))
        elif op=='smooth_remap':
            lo,hi=val(n['low']),val(n['high']);lb,span=n['from_min'],n['from_max']-n['from_min']
            a=array('f',(lo+(hi-lo)*q*q*(3-2*q) for x in fields[n['source']] for q in (min(1.,max(0.,(x-lb)/span)),)))
        elif op=='remap':
            lo,hi=val(n['low']),val(n['high']);a=array('f',(lo+(hi-lo)*z for z in fields[n['source']]))
        elif op=='mix':
            left,right,f=[fields[n[t]] for t in ('a','b','factor')]; stride=1 if types[k]=='scalar' else 3
            a=array('f',(a+(b-a)*f[i//stride] for i,(a,b) in enumerate(zip(left,right))))
        else:
            src=fields[n['source']];amp=val(n['amplitude_m']);a=array('f',(z for y in range(h) for x in range(w) for z in normal(src,x,y,w,h,g['period_m'],amp)))
        fields[k]=a
    return {i:fields[o['node']] for i,o in g['outputs'].items()}

def derivations(g,bindings):
    """Record physical distance for the exact linked normalized source, per normal endpoint."""
    out={}
    for pid,o in g['outputs'].items():
        if o['role']!='normal':continue
        n=g['nodes'][o['node']]
        if n['op']!='height_to_normal':continue
        amp=n['amplitude_m']
        if isinstance(amp,dict):
            q=amp['param'];amp=bindings.get(q,g['parameters'][q]['default'])
        out[pid]=dict(operation='periodic_central_difference',input_node=n['source'],amplitude_m=amp,
                      period_m=g['period_m'],positive_y='increasing_v',normal_encodes_input_height=True,
                      same_height_outputs=sorted(k for k,v in g['outputs'].items() if v['role']=='height' and v['node']==n['source']),
                      reconstruction='use_normal_or_derive_bump_from_height_once')
    return out

def tile_noise_field(w,h,cells,seed,detail,du,dv):
    # A periodic planar value-noise approximation, NOT Blender's OBJECT-space 3D noise.
    # Fade each octave to its expected mean when the sample footprint cannot resolve it.
    # Discrete cell counts are the actual periodic rates over the declared world span.
    from functools import lru_cache
    total=1+sum(.5**i*min(1.,max(0.,detail-i+1)) for i in (1,2))
    out=array('f',[.5])*(w*h)
    for octave in (0,1,2):
        weight=(1. if octave==0 else .5**octave*min(1.,max(0.,detail-octave+1)))/total
        cx,cy=(v*2**octave for v in cells)
        lod=min(1.,max(0.,(min(w/cx,h/cy)-2.)/2.))
        weight*=lod*lod*(3-2*lod)
        if weight==0:continue
        salt=(seed+octave*0x9e3779b1)&0xffffffff
        def axis(index,count,n,offset):
            v=((index+.5)/n+offset)*count;iv=math.floor(v);r=v-iv
            return iv%count,(iv+1)%count,r*r*(3-2*r)
        xs=[axis(x,cx,w,du) for x in range(w)]
        @lru_cache(maxsize=3)
        def row(j):
            a=[]
            for i in range(cx):
                q=(i*0x9e3779b1 ^ j*0x85ebca77 ^ salt)&0xffffffff
                q=((q^(q>>16))*0x7feb352d)&0xffffffff;q=((q^(q>>15))*0x846ca68b)&0xffffffff
                a.append((q^(q>>16))/4294967295)
            return [a[i]+(a[k]-a[i])*f for i,k,f in xs]
        for y in range(h):
            j,k,f=axis(y,cy,h,dv);r,s=row(j),row(k); base=y*w
            for x,(a,b) in enumerate(zip(r,s)):out[base+x]+=weight*(a+(b-a)*f-.5)
    return out
