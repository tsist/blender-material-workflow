"""Host-safe graph persistence and PNG cook API for Material Workflow on Linux."""
import array, contextlib, json, os, pathlib, sys, shutil, struct, tempfile, zlib
from .author_graph import ENGINE, ROLES, GraphError, derivations, apply, blank, check, digest, evaluate, jsonbytes, validate
P=pathlib.Path
def nodup(pairs):
    d={}
    for k,v in pairs:
        check(k not in d,'duplicate JSON key');d[k]=v
    return d
def parse(data):return json.loads(data,object_pairs_hook=nodup,parse_constant=lambda _:(_ for _ in ()).throw(GraphError('non-finite number')))
def syncdir(p):
    fd=os.open(p,os.O_RDONLY|os.O_DIRECTORY)
    try:os.fsync(fd)
    finally:os.close(fd)
@contextlib.contextmanager
def lock(p):
    # Cooperative same-parent device lock per destination; lock file has no graph content.
    import fcntl
    with open(p.parent/('.'+p.name+'.lock'),'ab') as f:
        fcntl.flock(f,fcntl.LOCK_EX);yield
def atom(p,data,new=False):
    with tempfile.NamedTemporaryFile(dir=p.parent,delete=False) as f:
        t=P(f.name)
        try:
            f.write(data);f.flush();os.fsync(f.fileno())
            if new:os.link(t,p)
            else:os.replace(t,p)
            syncdir(p.parent)
        finally:t.unlink(missing_ok=True)
def snapshot(p,expected=None):
    raw=p.read_bytes(); h=digest(raw)
    if expected is not None:check(h==expected,'source sha mismatch')
    g=parse(raw); validate(g); return g,h
def chunk(kind,b):return struct.pack('>I',len(b))+kind+b+struct.pack('>I',zlib.crc32(kind+b)&0xffffffff)
def png16(buf,w,h,channels,space):
    """Non-interlaced truecolor or luminance 16-bit. PNG top row corresponds to +V."""
    payload=bytearray();z=zlib.compressobj(6)
    for y in reversed(range(h)):
        row=buf[(y*w*channels):((y+1)*w*channels)]
        if space=='srgb':row=[12.92*v if v<=.0031308 else 1.055*v**(1/2.4)-.055 for v in row]
        u=array.array('H',(max(0,min(65535,round(v*65535))) for v in row))
        if sys.byteorder=='little':u.byteswap()
        payload.extend(z.compress(b'\0'+u.tobytes()))
    payload.extend(z.flush())
    return (b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('>IIBBBBB',w,h,16,0 if channels==1 else 2,0,0,0))+
            (chunk(b'sRGB',b'\0') if space=='srgb' else b'')+chunk(b'IDAT',payload)+chunk(b'IEND',b''))
def cook(g,h,sz,bindings,dst,offset):
    check(dst.name not in ('','.','..'),'invalid resources destination')
    with lock(dst):
        check(not dst.exists() and not dst.is_symlink(),'resources destination exists')
        fields=evaluate(g,sz,sz,bindings,offset)
        t=P(tempfile.mkdtemp(dir=dst.parent,prefix='.graph-cook-'))
        try:
            outs={}
            for i,o in sorted(g['outputs'].items()):
                r=o['role'];ty,enc=ROLES[r]; c=1 if ty=='scalar' else 3
                b=png16(fields[i],sz,sz,c,enc);f=i+'.png';atom(t/f,b,True)
                outs[i]=dict(role=r,type=ty,colorspace=enc,file=f,sha256=digest(b),
                             bits=16,channels=c,width=sz,height=sz)
                if r=='normal':outs[i].update(basis='tangent_opengl_positive_y',encoding='signed_unit_to_unorm')
                if r=='height':outs[i].update(encoding='unit_interval',unit='normalized')
            bnd={k:bindings.get(k,v['default']) for k,v in g['parameters'].items()}
            receipt=dict(schema='wm.material.graph-cook/1',engine=ENGINE,graph_id=g['graph_id'],
                source_sha256=h,revision=g['revision'],resolution=[sz,sz],period_m=g['period_m'],parameters=bnd,
                derivations=derivations(g,bnd),uv_offset=list(offset),output_origin='png_top_left_v_high',outputs=outs)
            mr=jsonbytes(receipt);atom(t/'manifest.json',mr,True);os.rename(t,dst);syncdir(dst.parent)
            return dict(manifest=str(dst/'manifest.json'),manifest_sha256=digest(mr),**receipt)
        finally:
            if t.exists():shutil.rmtree(t)
