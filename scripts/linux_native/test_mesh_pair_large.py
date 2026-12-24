# SPDX-License-Identifier: GPL-3.0-or-later
"""Run the actual public mesh-pair job at the common larger sizes; no synthetic PNG or resize."""
import argparse,hashlib,json,os,shutil,subprocess,sys,tempfile,zipfile
from pathlib import Path
from test_mesh_pair import mesh,key,cli
HERE=Path(__file__).resolve().parent

def filekey(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()

def do(B,e,flat,n):
    e.mkdir(mode=0o700)
    inputs=e/'public-inputs';inputs.mkdir(mode=0o700)
    rows={}
    for k in ('low','high'):
        p=inputs/(k+'.obj');p.write_bytes(mesh(k=='low'));p.chmod(0o400)
        rows[k]=dict(path=str(p),sha256=filekey(p))
    r=dict(schema='surface.mesh-pair.v1',**rows,resolution=n,samples=48,cage_m=.014,ray_distance_m=.035,shading='smooth')
    raw=json.dumps(r).encode();q=inputs/'requested.json';q.write_bytes(raw);q.chmod(0o400)
    dst=e/'groove.zip';run=cli(q,raw,dst,B,timeout=2250)
    (e/'actual-cli.log').write_text(run.stdout+run.stderr)
    assert run.returncode==0,(run.stdout[-5000:],run.stderr[-2000:])
    data=json.loads(run.stdout)['data'];assert data['sha256']==filekey(dst) and not data['accepted']
    print('REAL_RESOURCES',json.dumps(data['worker_resources']),flush=True)
    expect={'normal.png','ao.png','coverage.png','request.json','low.blend','bake.json','reopen.json'}
    with tempfile.TemporaryDirectory(dir=e) as temp:
        d=Path(temp);f=d/'groove';f.mkdir();cold=d/'isolated';cold.mkdir()
        with zipfile.ZipFile(dst) as z:
            assert set(z.namelist())==expect and len(z.namelist())==len(expect) and z.testzip() is None
            for name in expect:
                with z.open(name) as inp,(f/name).open('xb') as out:shutil.copyfileobj(inp,out,1<<20)
        rec=json.loads((f/'bake.json').read_bytes())
        assert rec['resolution']==n and rec['coverage']=={'hit':n*n,'total':n*n} and rec['samples']==48
        assert rec['device']=='CPU' and rec['pass_types']==['NORMAL','AO'] and rec['source']=={k:v['sha256'] for k,v in rows.items()}
        low=cold/'receiver.blend';shutil.copyfile(f/'low.blend',low);digest=filekey(low)
        assert digest==rec['source_candidate_sha256'] and not (cold/'maps').exists()
        cmds=[('maps',[sys.executable,'-B',str(HERE/'mesh_pair_large_map_probe.py'),str(f),'--flat',str(flat)]),
              ('reopen',[str(B),'-b','-t','1','--factory-startup','--offline-mode','--disable-autoexec','--python-exit-code','5','--python',str(HERE/'mesh_pair_large_reopen_probe.py'),'--',str(low),str(inputs/'low.obj'),str(f/'bake.json')])]
        for label,cmd in cmds:
            probe=subprocess.run(cmd,capture_output=True,text=True,timeout=400)
            (e/(label+'.txt')).write_text(probe.stdout+probe.stderr)
            print(label,probe.stdout[-5000:],probe.stderr[-900:],flush=True);assert probe.returncode==0
        assert filekey(low)==digest
    for k,row in rows.items():
        p=Path(row['path']);assert p.stat().st_mode&0o777==0o400 and filekey(p)==row['sha256']
    assert filekey(q)==key(raw) and filekey(dst)==data['sha256']
    assert cli(q,raw,dst,B).returncode!=0 and filekey(dst)==data['sha256']
    print(f'QUALIFIED {n}x{n}: protected originals, fresh Blender and published archive',filekey(dst),flush=True)

if __name__=='__main__':
    a=argparse.ArgumentParser();a.add_argument('--blender',type=Path,required=True);a.add_argument('--evidence',type=Path,required=True)
    a.add_argument('--flat',type=Path,required=True);a.add_argument('--size',type=int,required=True,choices=[512,1024,2048,4096])
    v=a.parse_args();do(v.blender,v.evidence,v.flat,v.size)
