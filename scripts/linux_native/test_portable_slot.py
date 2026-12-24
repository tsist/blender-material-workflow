# SPDX-License-Identifier: GPL-3.0-or-later
"""A downstream user has only one trusted exchange, not its artist scene or loose images."""
import argparse,hashlib,json,shutil,subprocess,zipfile
from pathlib import Path
H=Path(__file__).resolve().parents[2]
def sha(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def main():
    x=argparse.ArgumentParser();x.add_argument('--blender',type=Path,required=True);x.add_argument('--export',type=Path,required=True);x.add_argument('--evidence',type=Path,required=True);a=x.parse_args()
    out=a.evidence.resolve();out.mkdir(mode=0o700);z=out/'received.zip';shutil.copyfile(a.export,z);z.chmod(0o400);st=z.stat();orig=sha(z)
    with zipfile.ZipFile(z) as f:
        raw=f.read('manifest.json');m=json.loads(raw);members=f.namelist()
        assert f.testzip() is None
    # These identities come from the already verified public export test, not a permission for arbitrary files.
    req={'schema':'surface.portable-slot-check.v1','archive':{'path':str(z),'sha256':orig},'manifest_sha256':hashlib.sha256(raw).hexdigest(),
         'source_sha256':m['source_sha256'],'object':'Panel specimen','slot':0,'uv':['PanelUV']}
    dest=out/'portable.json';tmp=out/'bad-output.json'
    def go(params,name,d):
        p=out/(name+'.json');p.write_text(json.dumps(params));r=subprocess.run([str(H/'blenderctl'),'surface-local','portable-slot-check','--request',str(p),'--expected-sha256',sha(p),'--blender',str(a.blender.resolve()),'--output',str(d)],text=True,capture_output=True,timeout=750)
        return r.returncode,json.loads(r.stdout)
    code,s=go(req,'positive-request',dest);assert code==0,s
    rep=json.loads(dest.read_bytes());assert rep['request_sha256']==sha(out/'positive-request.json') and len(set(rep['fresh_processes']))==4
    assert rep['archived_receiver_verified'] and rep['independent_new_receiver_verified'] and rep['staged_library_and_loose_pngs_absent_at_each_receiver_reopen']
    assert sorted(v['dimensions_bits_color_type'][2] for v in rep['packed_images'])==[8,8,16]
    assert not rep['licence_or_release_approval'];old=sha(dest)
    for j,changes in enumerate([{'manifest_sha256':'0'*64},{'source_sha256':'0'*64},{'slot':7},{'uv':['NoUV']},{'object':'Wrong target'}]):
        code,s=go(dict(req,**changes),'wrong-%d'%j,tmp);assert code!=0 and not s['ok'] and not tmp.exists()
    altered=out/'wrong-image.zip'
    with zipfile.ZipFile(z) as src,zipfile.ZipFile(altered,'x',zipfile.ZIP_DEFLATED) as changed:
        for n in members:changed.writestr(n,b'bad bytes' if n=='images/00.png' else src.read(n))
    c,s=go(dict(req,archive={'path':str(altered),'sha256':sha(altered)}),'changed-map',tmp);assert c!=0 and 'checksum mismatch' in s['error']['message'] and not tmp.exists()
    c,s=go(req,'no-overwrite',dest);assert c!=0 and sha(dest)==old
    assert not list(out.glob('.surface-portable-*')) and not list(out.glob('*.blend'))
    assert sha(z)==orig and z.stat().st_mode==st.st_mode and z.stat().st_mtime_ns==st.st_mtime_ns
    print('PORTABLE_FROM_ARCHIVE_ONLY',rep['fresh_processes'],[(r['name'],r['dimensions_bits_color_type']) for r in rep['packed_images']])
if __name__=='__main__':main()
