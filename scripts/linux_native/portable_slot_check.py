# SPDX-License-Identifier: GPL-3.0-or-later
"""Revalidate a previously exported, explicitly trusted local slot exchange from a *separate* invocation."""
import hashlib,json,os,re,stat,subprocess,tempfile,zipfile
from pathlib import Path
from inspect_object import snapshot
from mesh_pair_bake_new import pinned,pair_resources
from author import publish
from surface_workflow.jobs import require,encode,_pairs,sha
from surface_workflow.tiling.posix_variant import directory,local
def check(a):
    raw=pinned(a.request,'.json',a.expected_sha256,1<<20)
    q=json.loads(raw,object_pairs_hook=_pairs);encode(q)
    fields={'schema','archive','manifest_sha256','source_sha256','object','slot','uv'}
    require(type(q)is dict and set(q)==fields and q['schema']=='surface.portable-slot-check.v1','Expected portable slot check')
    require(all(isinstance(q[k],str) and re.fullmatch('[a-f0-9]{64}',q[k]) for k in ('manifest_sha256','source_sha256')),'Expected independently trusted source and manifest digests')
    require(type(q['slot'])is int and q['slot']>=0 and type(q['object'])is str and q['object'].isprintable() and
            type(q['uv'])is list and 1<=len(q['uv'])<=16 and all(isinstance(x,str) and x.isprintable() for x in q['uv'])
            and len(set(q['uv']))==len(q['uv']),'Expected known original object, slot and exact named UV set')
    B=a.blender;require(B.is_absolute() and B.is_file() and os.access(B,os.X_OK),'Expected trusted Blender')
    dest=local(a.output,'.json')
    with directory(dest.parent) as fd:
        meta=os.fstat(fd);require(meta.st_uid==os.geteuid() and not meta.st_mode&0o022,'Private output directory required')
        try:os.stat(dest.name,dir_fd=fd,follow_symlinks=False)
        except FileNotFoundError:pass
        else:raise FileExistsError('Output already exists')
        with tempfile.TemporaryDirectory(dir=dest.parent,prefix='.surface-portable-') as tmp:
            root=Path(tmp);pair_resources(root,128);archive=root/'input.zip';identity=snapshot(q['archive'],archive,'.zip',512<<20)
            archive.chmod(0o400);A=root/'archived';A.mkdir();C=root/'from-library';C.mkdir()
            for d in (A,C):(d/'images').mkdir()
            dig={}
            with zipfile.ZipFile(archive) as z:
                infos=z.infolist();ids={v.filename:v for v in infos};need={'manifest.json','material.blend','receiver.blend','reopen.json'}
                require(5<=len(ids)==len(infos)<=20 and need<=set(ids),'Unexpected archive structure')
                for n,v in ids.items():
                    typ=stat.S_IFMT(v.external_attr>>16)
                    require((n in need or re.fullmatch(r'images/[0-9]{2}\.png',n)) and not v.is_dir() and typ in (0,stat.S_IFREG)
                            and v.compress_type in (zipfile.ZIP_STORED,zipfile.ZIP_DEFLATED) and not v.flag_bits&1,'Unsupported archive member')
                    cap=(2<<20 if n.endswith('.json') else 64<<20 if n.endswith('.png') else 256<<20)
                    require(0<v.file_size<=cap,'Entry exceeds bounds')
                require(sum(v.file_size for v in infos)<=768<<20,'Expanded exchange exceeds limit')
                m=z.read('manifest.json');require(hashlib.sha256(m).hexdigest()==q['manifest_sha256'],'Wrong trusted manifest')
                man=json.loads(m,object_pairs_hook=_pairs);rr=json.loads(z.read('reopen.json'),object_pairs_hook=_pairs)
                require(man['schema']=='surface.packed-slot-export.v1' and man['source_sha256']==q['source_sha256'] and
                        man['object']==q['object'] and man['slot']==q['slot'] and man['graph']['uv']==sorted(q['uv']),'Source selection mismatch')
                require(man['source_sha256']==rr['original_sha256'] and man['request_sha256']==rr['request_sha256'] and man['graph']==rr['graph']
                        and len(set(rr['fresh_processes']))==4,'Previous exchange receipt differs')
                expected={'material.blend':man['material_library_sha256'],'receiver.blend':rr['receiver_sha256']}
                for row in man['images']:
                    k=row['file'];require(k not in expected and re.fullmatch(r'images/[0-9]{2}\.png',k),'Duplicate/unexpected material map');expected[k]=row['sha256']
                require(set(ids)==set(expected)|{'manifest.json','reopen.json'},'Extra or missing exchange entry')
                for n,s in expected.items():
                    h=hashlib.sha256();seen=0
                    out=((A/'receiver.blend').open('xb') if n=='receiver.blend' else (C/'material.blend').open('xb') if n=='material.blend' else None)
                    try:
                        with z.open(n) as src:
                            while block:=src.read(1<<20):
                                seen+=len(block);require(seen<=ids[n].file_size,'Member grew');h.update(block)
                                if out:out.write(block)
                    finally:
                        if out:out.close()
                    require(seen==ids[n].file_size and h.hexdigest()==s,'Exchange entry checksum mismatch: '+n);dig[n]=s
                for d in (A,C):(d/'manifest.json').write_bytes(m)
            archive.unlink();pids=[];worker=Path(__file__).with_name('extract_slot_worker.py').resolve()
            def run(d,mode):
                pair_resources(root,128);p=d/('profile-'+mode);p.mkdir()
                env={k:v for k,v in os.environ.items() if not k.startswith(('BLENDER_','PYTHON','SURFACE_','XDG_'))}
                env.update(HOME=str(p),TMPDIR=str(p),BLENDER_USER_RESOURCES=str(p/'blender'),XDG_CACHE_HOME=str(p/'cache'),XDG_CONFIG_HOME=str(p/'config'))
                r=subprocess.run([str(B.resolve()),'-b','-t','1','--factory-startup','--offline-mode','--disable-autoexec','--python-exit-code','5',
                        '--python',str(worker),'--',mode,str(d)],cwd=p,env=env,capture_output=True,timeout=300)
                require(r.returncode==0,mode+': '+(r.stdout+r.stderr).decode(errors='replace')[-1600:]);pids.append(int((d/(mode+'.pid')).read_text()))
            run(A,'reopen');observed=json.loads((A/'reopen.json').read_bytes());require(observed['receiver_sha256']==dig['receiver.blend'],'Archived receiver changed')
            run(C,'library-check');run(C,'receive');(C/'material.blend').unlink();run(C,'reopen');rebuilt=json.loads((C/'reopen.json').read_bytes())
            require(observed['graph']==rebuilt['graph']==man['graph'] and observed['images']==rebuilt['images']==man['images'] and
                    len(set(pids))==4 and identity==snapshot(q['archive'],None,'.zip',512<<20),'Independent receiver or source changed')
            result={'schema':'surface.portable-slot-report.v1','request_sha256':a.expected_sha256,'archive_sha256':q['archive']['sha256'],
                    'object':q['object'],'slot':q['slot'],'uv':q['uv'],'verified_entries':dig,'packed_images':observed['images'],
                    'fresh_processes':pids,'archived_receiver_verified':True,'independent_new_receiver_verified':True,'staged_library_and_loose_pngs_absent_at_each_receiver_reopen':True,
                    'licence_or_release_approval':False}
            out=root/'report.json';out.write_bytes(encode(result));digest=sha(out);publish(out,fd,dest.name)
            return dict(output=str(dest),sha256=digest,fresh_processes=pids,independent_new_receiver_verified=True)
