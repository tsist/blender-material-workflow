# SPDX-License-Identifier: GPL-3.0-or-later
"""Take one supported existing PBR material to a NEW verified, self-contained exchange."""
import json,os,subprocess,tempfile,zipfile
from pathlib import Path
from author import publish
from inspect_object import snapshot
from mesh_pair_bake_new import pinned,pair_resources
from surface_workflow.jobs import require,encode,sha,_pairs
from surface_workflow.tiling.posix_variant import directory,local

def extract(a):
    raw=pinned(a.request,'.json',a.expected_sha256,1<<20);q=json.loads(raw.decode('utf-8-sig'),object_pairs_hook=_pairs);encode(q)
    require(type(q)is dict and set(q)=={'schema','source','object','slot'} and q['schema']=='surface.extract-slot.v1' and
            type(q['object'])is str and q['object'].isprintable() and 0<len(q['object'].encode())<=255 and type(q['slot'])is int
            and 0<=q['slot']<=255,'Expected surface.extract-slot.v1, an exact object and nonnegative slot')
    B=a.blender;require(B.is_absolute() and B.is_file() and os.access(B,os.X_OK),'Expected fixed trusted Blender')
    dst=local(a.output,'.zip')
    with directory(dst.parent) as fd:
        st=os.fstat(fd);require(st.st_uid==os.geteuid() and not st.st_mode&0o022,'Expected private output folder')
        try:os.stat(dst.name,dir_fd=fd,follow_symlinks=False)
        except FileNotFoundError:pass
        else:raise FileExistsError('Output already exists')
        with tempfile.TemporaryDirectory(dir=dst.parent,prefix='.surface-slot-') as tmp:
            root=Path(tmp);pair_resources(root,128);source=root/'input.blend'
            original=snapshot(q['source'],source);source.chmod(0o400)
            (root/'selection.json').write_bytes(encode(dict(object=q['object'],slot=q['slot'],request_sha256=a.expected_sha256)));pids=[]
            def run(mode):
                pair_resources(root,128);profile=root/('profile-'+mode);profile.mkdir(mode=0o700)
                env={k:v for k,v in os.environ.items() if not k.startswith(('BLENDER_','PYTHON','XDG_','SURFACE_'))}
                env.update(HOME=str(profile),TMPDIR=str(profile),BLENDER_USER_RESOURCES=str(profile/'blender'),XDG_CACHE_HOME=str(profile/'cache'),XDG_CONFIG_HOME=str(profile/'config'))
                p=subprocess.run([str(B.resolve()),'-b','-t','1','--factory-startup','--offline-mode','--disable-autoexec','--python-exit-code','5',
                                  '--python',str(Path(__file__).with_name('extract_slot_worker.py').resolve()),'--',mode,str(root)],
                                 env=env,cwd=profile,capture_output=True,timeout=300)
                require(p.returncode==0,mode+': '+(p.stdout+p.stderr).decode(errors='replace')[-1800:])
                pids.append(int((root/(mode+'.pid')).read_text()))
            run('extract');proof=json.loads((root/'manifest.json').read_bytes())
            require(proof['request_sha256']==a.expected_sha256 and proof['source_sha256']==q['source']['sha256'] and
                    proof['object']==q['object'] and proof['slot']==q['slot'],'Wrong preserved source selection')
            require(sha(source)==q['source']['sha256'] and source.stat().st_mode&0o777==0o400 and original==snapshot(q['source']),'Source changed')
            source.unlink()  # only our staged copy
            archive=root/'result.zip';names={'material.blend','manifest.json'}
            require(1<=len(proof['images'])<=16,'Expected packaged PNG files')
            for entry in proof['images']:
                key=entry['file'];require(key.startswith('images/') and len(Path(key).parts)==2 and Path(key).suffix=='.png','Invalid export path')
                require(sha(root/key)==entry['sha256'],'Extracted PNG differs from packed bytes');names.add(key)
            require(sha(root/'material.blend')==proof['material_library_sha256'],'Library changed')
            with zipfile.ZipFile(archive,'x',zipfile.ZIP_DEFLATED) as z:
                for k in sorted(names):z.write(root/k,k)
            for k in (e['file'] for e in proof['images']):(root/k).unlink()
            run('library-check');run('receive');(root/'material.blend').unlink()
            candidate=sha(root/'receiver.blend');run('reopen')
            report=json.loads((root/'reopen.json').read_bytes())
            require(len(set(pids))==4 and report['graph']==proof['graph'] and candidate==sha(root/'receiver.blend')
                    and report['receiver_sha256']==candidate and original==snapshot(q['source']),'Independent exchange mismatch')
            report.update(fresh_processes=pids,request_sha256=a.expected_sha256,original_sha256=q['source']['sha256'],source_unchanged=True)
            (root/'reopen.json').write_bytes(encode(report))
            with zipfile.ZipFile(archive,'a',zipfile.ZIP_DEFLATED) as z:
                for k in ('receiver.blend','reopen.json'):z.write(root/k,k);names.add(k)
            with zipfile.ZipFile(archive) as z:require(z.testzip() is None and set(z.namelist())==names,'Invalid output archive')
            digest=sha(archive);publish(archive,fd,dst.name);return dict(output=str(dst),sha256=digest,material=proof['graph']['name'],
                  packed_pngs=len(proof['images']),fresh_processes=pids,source_unchanged=True)
