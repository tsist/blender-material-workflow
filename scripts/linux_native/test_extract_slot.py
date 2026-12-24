# SPDX-License-Identifier: GPL-3.0-or-later
import argparse,hashlib,json,subprocess,zipfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
def sha(b):return hashlib.sha256(b).hexdigest()
def check(a):
    d=a.evidence.resolve();d.mkdir(mode=0o700);b=a.blender.resolve();fixture=Path(__file__).with_name('inspect_object_fixture.py')
    subprocess.run([str(b),'-b','-t','1','--factory-startup','--offline-mode','--disable-autoexec','--python-exit-code','5','--python',str(fixture),'--','--clean-export',str(d)],check=True)
    source=d/'source.blend';source.chmod(0o400);st=source.stat();h=sha(source.read_bytes());req=d/'request.json';target=d/'actual-export.zip'
    selection={'schema':'surface.extract-slot.v1','source':{'path':str(source),'sha256':h},'object':'Panel specimen','slot':0}
    def cli(p,dst):
        req.write_text(json.dumps(p));run=subprocess.run([str(ROOT/'blenderctl'),'surface-local','extract-slot-new','--blender',str(b),'--request',str(req),
             '--expected-sha256',sha(req.read_bytes()),'--output',str(dst)],capture_output=True,text=True,timeout=650);return run.returncode,json.loads(run.stdout)
    rc,res=cli(selection,target);assert rc==0,res
    fixed=d/'positive-extract.json';fixed.write_bytes(req.read_bytes())
    data=target.read_bytes();assert sha(data)==res['data']['sha256']
    with zipfile.ZipFile(target) as z:
        assert z.testzip() is None;rec=json.loads(z.read('manifest.json'));real=json.loads(z.read('reopen.json'))
        assert rec['object']=='Panel specimen' and rec['slot']==0 and rec['graph']['name']=='Coating' and real['graph']==rec['graph']
        assert len(set(real['fresh_processes']))==4 and real['receiver_sha256']==sha(z.read('receiver.blend'))
        assert sha(z.read('material.blend'))==rec['material_library_sha256']
        from PIL import Image
        import io
        expected={'Ochre':lambda x,y:((x*3+11)%256,(y*7+31)%256,(x+y+73)%256),'Tangent':lambda x,y:(118+x%19,111+y%28,254),'Satin roughness':lambda x,y:4000+700*x+127*y}
        assert {v['name'] for v in rec['images']}==set(expected)
        for im in rec['images']:
            png=z.read(im['file']);assert sha(png)==im['sha256']
            with Image.open(io.BytesIO(png)) as f:
                assert f.size==(64,32) and list(f.getdata())==[expected[im['name']](x,y) for y in range(32) for x in range(64)]
        assert real['request_sha256']==sha(fixed.read_bytes())
        assert real['source_files_absent'] and real['source_unchanged'] and rec['graph']['uv']==['PanelUV']
        assert ['Normal Map','Normal','Principled BSDF','Normal'] in rec['graph']['links']
    bad=d/'bad.zip'
    for p,dst in [(selection,target),({**selection,'slot':1},bad),({**selection,'slot':2},bad),({**selection,'object':'No such object'},bad),({**selection,'source':{**selection['source'],'sha256':'0'*64}},bad)]:
        rc,e=cli(p,dst);assert rc!=0 and not e['ok'] and not bad.exists() and data==target.read_bytes()
    assert not list(d.glob('*.png')) and not list(d.glob('.surface-slot-*'))
    assert sha(source.read_bytes())==h and source.stat().st_mode==st.st_mode and source.stat().st_mtime_ns==st.st_mtime_ns
    print('REAL_MATERIAL_EXCHANGE',rec['graph']['name'],[(x['name'],x['colorspace']) for x in rec['images']],real['fresh_processes'])
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--blender',type=Path,required=True);p.add_argument('--evidence',type=Path,required=True);check(p.parse_args())
