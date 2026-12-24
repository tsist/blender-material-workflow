# SPDX-License-Identifier: GPL-3.0-or-later
"""Real authored project sources and independent map-change controls for the Linux revision entry."""
import argparse,copy,hashlib,json,os,shutil,struct,subprocess,zlib
from pathlib import Path
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[1];N=64
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def dump(p,x):p.write_text(json.dumps(x,ensure_ascii=False),'utf-8');return sha(p)
def check(ok,s):
    if not ok:raise RuntimeError(s)
def png(role,i,version,level=6):
    bits=8 if role=='guard8' else 16;rgb=role=='base_color';typ=2 if rgb else 0;rows=[]
    for py in range(N):
        y=N-1-py;row=bytearray(b'\0')
        for x in range(N):
            if role.startswith('guard'):c=((1 if x%2 else (255 if bits==8 else 53001)) if x>=32 or y>=38 else 0,)
            elif rgb:c=(9000+x*211+i*200,10000+y*137,23000)
            elif role=='metallic':c=(200+i*75,)
            else:
                v=19000+(17*x+29*y)%19000+i
                if i==0 and version in ('after','protected'):
                    if 4<=x<=11 and 6<=y<=10:v+=4096
                    if 19<=x<=22 and 18<=y<=21:v-=1536
                    if version=='protected' and x==43 and y==45:v+=1
                c=(v,)
            for v in c:row.extend(v.to_bytes(bits//8,'big'))
        rows.append(bytes(row))
    def chunk(k,b):return struct.pack('>I',len(b))+k+b+struct.pack('>I',zlib.crc32(k+b))
    return b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('>IIBBBBB',N,N,bits,typ,0,0,0))+chunk(b'IDAT',zlib.compress(b''.join(rows),level))+chunk(b'IEND',b'')
def run(a):
    d=a.evidence;d.mkdir(parents=True,mode=0o700);p=d/'public';p.mkdir(mode=0o700)
    for v in ('before','after'):
        sub=p/v;sub.mkdir(mode=0o700)
        for i in range(2):
            for role in ('base_color','roughness','metallic'):
                (sub/('t%03d_%s.png'%(i,role))).write_bytes(png(role,i,v))
    for n in (8,16):(p/('guard%d.png'%n)).write_bytes(png('guard%d'%n,0,''))
    subprocess.run([a.blender,'-b','-t','1','--factory-startup','--offline-mode','--disable-autoexec','--python-exit-code','5',
        '--python',HERE/'revision_fixture.py','--',p],check=True,timeout=180,capture_output=True)
    def ref(f):return dict(path=str(f),sha256=sha(f))
    white=ref(p/'white.blend')
    def edition(folder,author):
        targets=[]
        for i,name in enumerate(('Facade Panel','Sill Panel')):
            maps={}
            for role in ('roughness','metallic','base_color'):
                f=folder/('t%03d_%s.png'%(i,role));maps[role]=dict(path=f.name,sha256=sha(f))
            targets.append(dict(object=name,slot=0,uv='AtlasUV',resolution=N,maps=maps))
        body=dict(schema='surface.assembly.v1',host='5.3.0 02f0899d78e3',white_sha256=white['sha256'],
            author_sha256=sha(author),targets=targets)
        f=folder/'manifest.json';return dict(manifest=str(f),manifest_sha256=dump(f,body),author=str(author),author_sha256=sha(author))
    before=edition(p/'before',p/'before.blend');after=edition(p/'after',p/'after.blend')
    def request(protect,revision=after):
        return dict(schema='surface.revision-maps.v1',white=white,before=before,after=revision,
            changes=[dict(object='Facade Panel',slot=0,roles=['roughness'],protect=protect)])
    negative_results={}
    def call(label,req,good,msg='',out=None):
        q=(p if good else d)/(label+'-request.json');out=out or ((p if good else d)/(label+'-report.json'))
        h=dump(q,req);r=subprocess.run([ROOT/'blenderctl','surface-local','revision-maps-check','--request',q,'--expected-sha256',h,
            '--output',out,'--blender',a.blender,'--core',a.core],text=True,capture_output=True,timeout=400)
        check((r.returncode==0)==good,label+': '+(r.stdout+r.stderr)[-1800:])
        if not good:
            check(msg.casefold() in (r.stdout+r.stderr).casefold(),label+' wrong failure: '+(r.stdout+r.stderr)[-1400:]);negative_results[label]=dict(code=r.returncode,expected=msg,stdout=r.stdout[-8192:],stderr=r.stderr[-2048:]);return
        data=json.loads(out.read_text());check(data['request_sha256']==h and data['white_sha256']==white['sha256'] and not data['accepted'],'wrong registered inputs')
        return data
    originals=[f for f in p.rglob('*') if f.is_file()]
    for f in originals:f.chmod(0o400)
    stamps={f:(f.stat().st_mode,f.stat().st_mtime_ns,sha(f)) for f in originals}
    results={}
    for n in (8,16):
        z=call('positive-%d'%n,request(ref(p/('guard%d.png'%n))),True);t=z['targets'];delta=t[0]['changed']['roughness']
        check(t[0]['object']=='Facade Panel' and t[0]['protection_bits']==n and delta['changed']==56 and delta['protected']==2880
              and delta['violations']==0 and delta['first_change_xy']==[19,21] and delta['peak_code_delta']==4096,'Wrong actual pixel changes '+str(delta))
        check(not t[1]['changed'] and set(t[1]['unchanged'])=={'metallic','roughness','base_color'} and len(z['real_geometry_uv'])==2,
              'Missing unchanged slot or real model witness');results[n]=delta
    def variant(name,change=None,author=None):
        copy_dir=d/name;shutil.copytree(p/'after',copy_dir)
        if change:
            f,raw=change;(copy_dir/f).chmod(0o600);(copy_dir/f).write_bytes(raw)
        mf=copy_dir/'manifest.json';mf.chmod(0o600)
        return edition(copy_dir,author or p/'after.blend')
    guard=ref(p/'guard16.png');neg={}
    neg['protected']=(request(guard,variant('changed-protected',('t000_roughness.png',png('roughness',0,'protected')))),'[43, 45]')
    neg['extra-file-change']=(request(guard,variant('recompressed-undeclared',('t000_base_color.png',png('base_color',0,'after',1)))),'unexpected change')
    neg['no-pixel-change']=(request(guard,variant('just-recompressed',('t000_roughness.png',png('roughness',0,'before',1)))),'no pixel change')
    neg['geometry']=(request(guard,variant('different-vertices',author=p/'drift.blend')),'geometry')
    stale=request(guard);stale['after']=dict(after,author=str(p/'before.blend'));neg['wrong-author']=(stale,'digest mismatch')
    q=request(guard);q['changes'][0]['roles']=['not-a-map'];neg['undeclared-role']=(q,'bad change')
    for label,(req,msg) in neg.items():
        call(label,req,False,msg);check(not (d/(label+'-report.json')).exists(),'Failed review left output')
    named=p/'positive-8-report.json';h=sha(named);call('no-overwrite',request(guard),False,'output exists',named);check(sha(named)==h,'Changed existing report')
    check(all((f.stat().st_mode,f.stat().st_mtime_ns,sha(f))==old for f,old in stamps.items()),'Read-only originals changed')
    dump(p/'negative-results.json',negative_results)
    print('REAL_MAP_REVISIONS',json.dumps(dict(two_masks=results,protected_objects=2,source_files_unchanged=len(stamps),negative_tests=len(neg)+1)))
if __name__=='__main__':
    a=argparse.ArgumentParser();a.add_argument('--blender',type=Path,required=True);a.add_argument('--core',type=Path,required=True);a.add_argument('--evidence',type=Path,required=True);run(a.parse_args())

