# SPDX-License-Identifier: GPL-3.0-or-later
"""Run the actual public inspector, compare its readback to known geometry, nodes and files."""
import argparse,hashlib,json,subprocess,sys,tempfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def test(a):
    d=a.evidence.resolve();d.mkdir(mode=0o700);B=a.blender.resolve()
    subprocess.run([str(B),'-b','-t','1','--factory-startup','--disable-autoexec','--offline-mode','--python-exit-code','5','--python',
                    str(Path(__file__).with_name('inspect_object_fixture.py')),'--',str(d)],check=True)
    src=d/'source.blend';src.chmod(0o400);prior=src.stat();sig=sha(src);request=d/'inspect.json';output=d/'object-report.json'
    body=dict(schema='surface.inspect-object.v1',object='Panel specimen',source={'path':str(src),'sha256':sig})
    def run(dst,data,expected=None):
        request.write_text(json.dumps(data));cmd=[str(ROOT/'blenderctl'),'surface-local','inspect-object','--blender',str(B),'--request',str(request),'--expected-sha256',expected or sha(request),'--output',str(dst)]
        p=subprocess.run(cmd,capture_output=True,text=True,timeout=520);return p.returncode,json.loads(p.stdout)
    code,res=run(output,body);assert code==0,res;assert sha(output)==res['data']['sha256']
    pos=d/'positive-inspect.json';pos.write_bytes(request.read_bytes())
    receipt=json.loads(output.read_text());assert sha(pos)==receipt['request_sha256'];report=receipt['object_report'];s=report['slots']
    assert len(set(receipt['fresh_processes']))==2 and receipt['source_unchanged']
    assert report['object']=='Panel specimen' and report['geometry']==dict(mesh_users=1,faces=3,vertices=8)
    assert [(x['link'],x['assigned_faces']) for x in s]==[('DATA',1),('OBJECT',1),('DATA',1)] and s[2]['material'] is None
    assert report['uv_layers']==[{'name':'PanelUV','active':True,'active_render':True}]
    a,b=[x['material'] for x in s[:2]];imgs={i['name']:i for i in a['images']}
    assert imgs['Ochre']['colorspace']=='sRGB' and imgs['Tangent']['colorspace']=='Non-Color'
    assert all(i['storage']=='packed_single_file' and i['packed_entries'][0]['bytes']>50 for i in (imgs['Ochre'],imgs['Tangent']))
    assert imgs['Referenced atlas']['source']=='TILED' and imgs['Referenced atlas']['storage']=='external_unverified'
    assert not any(v['kind']=='color_space_on_data_input' and v['node']=='Ochre' for v in a['issues'])
    assert imgs['Lost sample']['storage']=='external_unverified' and not imgs['Lost sample']['packed_entries']
    group=a['graphs']['material'];assert any(n.get('convention')=='OPENGL' and n['uv']=='PanelUV' for n in group['nodes'])
    edges={(q['source'][0],q['target'][0],q['target'][1]) for q in group['links'] if q['valid'] and not q['muted']}
    assert ('Tangent','Normal Map','Color') in edges and ('Normal Map','Principled BSDF','Normal') in edges
    assert {'external_image_not_checked','no_path_to_local_output'}<={v['kind'] for v in a['issues']}
    assert b['native_surface']['status']=='invalid_native_record' and 'group:Named coordinate group' in b['graphs']
    assert {'missing_uv','color_space_on_data_input'}<={v['kind'] for v in b['issues']}
    old=output.read_bytes();bad=d/'must-not-exist.json'
    for dest,data,digest in [(output,body,None),(bad,body,'0'*64),(bad,{**body,'object':'Missing'},None),(bad,{**body,'source':{**body['source'],'sha256':'0'*64}},None)]:
        c,err=run(dest,data,digest);assert c!=0 and not err['ok'] and not bad.exists() and output.read_bytes()==old
    assert not list(d.glob('.surface-inspect-*')) and not list(d.glob('*.png'))
    assert sha(src)==sig and src.stat().st_mode==prior.st_mode and src.stat().st_mtime_ns==prior.st_mtime_ns
    print('READ_ONLY_OBJECT_REAL',report['geometry'],[v['material']['name'] if v['material'] else None for v in s],receipt['fresh_processes'])
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--blender',type=Path,required=True);p.add_argument('--evidence',type=Path,required=True);test(p.parse_args())
