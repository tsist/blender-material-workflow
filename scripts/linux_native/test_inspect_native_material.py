# SPDX-License-Identifier: GPL-3.0-or-later
"""Run the public read-only object inspector against an actual previously produced native candidate."""
import argparse,hashlib,json,subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
def h(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def main():
    p=argparse.ArgumentParser()
    for k in ('source','blender','evidence'):p.add_argument('--'+k,type=Path,required=True)
    p.add_argument('--object',required=True);p.add_argument('--slot',type=int,required=True);p.add_argument('--kind',choices=('layers','tile_finish'),required=True)
    a=p.parse_args();root=a.evidence.resolve();root.mkdir(mode=0o700);src=a.source.resolve();sh=h(src)
    q=root/'successful-request.json';out=root/'inspected.json';q.write_text(json.dumps({'schema':'surface.inspect-object.v1','source':{'path':str(src),'sha256':sh},'object':a.object}))
    r=subprocess.run([str(ROOT/'blenderctl'),'surface-local','inspect-object','--request',str(q),'--expected-sha256',h(q),
                      '--blender',str(a.blender.resolve()),'--output',str(out)],capture_output=True,text=True,timeout=450)
    assert r.returncode==0,r.stdout+r.stderr
    proof=json.loads(out.read_bytes());assert proof['request_sha256']==h(q) and proof['source_sha256']==h(src)==sh
    mat=proof['object_report']['slots'][a.slot]['material'];native=mat['native_surface']
    assert native['status']=='verified_native_record' and native['detail']['kind']==a.kind,native
    if a.kind=='layers':assert 'surface_layers_edit' in mat['declared_surface_records'] and native['detail']['geometry_checked'] and len(mat['graphs'])>1
    else:assert set(native['detail']['channels'])>={'normal','ao','roughness','base_color'} and len([i for i in mat['images'] if i['storage']=='packed_single_file'])>=4
    print('INSPECTED_REAL_NATIVE',a.kind,mat['name'],native,proof['fresh_processes'])
if __name__=='__main__':main()
