# SPDX-License-Identifier: GPL-3.0-or-later
"""Inspect a pinned trusted artist project twice; publish ONLY a previously absent JSON."""
import hashlib,json,os,re,subprocess,tempfile
from pathlib import Path
from mesh_pair_bake_new import pinned,pair_resources
from surface_workflow.jobs import require,_pairs,encode
from surface_workflow.tiling.posix_variant import directory,local,regular_at
from author import publish

def snapshot(ref,target=None,ext='.blend',cap=512<<20):
    require(type(ref) is dict and set(ref)=={'path','sha256'} and isinstance(ref['sha256'],str)
            and re.fullmatch('[a-f0-9]{64}',ref['sha256']),'Expected a direct pinned blend source')
    p=local(ref['path'],ext); h=hashlib.sha256()
    with directory(p.parent) as fd,regular_at(fd,p.name,cap) as (src,n):
        st=os.fstat(src.fileno())
        identity=lambda x:(x.st_dev,x.st_ino,x.st_size,x.st_mode,x.st_mtime_ns,x.st_ctime_ns)
        require(st.st_uid==os.geteuid() and st.st_nlink==1 and 0<n<=cap,'Expected owned single-link source')
        out=target.open('xb') if target else None
        try:
            seen=0
            while block:=src.read(1<<20):
                seen+=len(block);require(seen<=n,'Source size changed');h.update(block)
                if out: out.write(block)
        finally:
            if out:out.close()
        require(seen==n and h.hexdigest()==ref['sha256'] and
                identity(st)==identity(os.stat(p.name,dir_fd=fd,follow_symlinks=False)),'Source changed or digest mismatch')
        return identity(st)

def inspect(a):
    raw=pinned(a.request,'.json',a.expected_sha256,1<<20)
    req=json.loads(raw.decode('utf-8-sig'),object_pairs_hook=_pairs);encode(req)
    require(type(req)is dict and set(req)=={'schema','source','object'} and req['schema']=='surface.inspect-object.v1',
            'Expected surface.inspect-object.v1')
    name=req['object'];require(type(name)is str and name.isprintable() and name.strip()==name and 0<len(name.encode())<=255,
            'Expected exact mesh object name')
    ref=req['source'];require(type(ref)is dict and set(ref)=={'path','sha256'} and isinstance(ref['sha256'],str) and re.fullmatch('[0-9a-f]{64}',ref['sha256']), 'Expected pinned source')
    local(ref['path'],'.blend')
    binary=a.blender;require(binary.is_absolute() and binary.is_file() and os.access(binary,os.X_OK),'Need trusted Blender')
    dest=local(a.output,'.json')
    with directory(dest.parent) as fd:
        st=os.fstat(fd);require(st.st_uid==os.geteuid() and not st.st_mode&0o022,'Private output directory required')
        try:os.stat(dest.name,dir_fd=fd,follow_symlinks=False)
        except FileNotFoundError:pass
        else:raise FileExistsError('Output already exists')
        with tempfile.TemporaryDirectory(dir=dest.parent,prefix='.surface-inspect-') as temp:
            root=Path(temp);reports=[];pids=[];ids=[]
            for i in range(2):
                d=root/str(i);d.mkdir(mode=0o700)
                pair_resources(root,128)
                ids.append(snapshot(req['source'],d/'input.blend'));(d/'input.blend').chmod(0o400)
                pair_resources(root,128)
                env={k:v for k,v in os.environ.items() if not k.startswith(('BLENDER_','PYTHON','XDG_','SURFACE_'))}
                env.update(HOME=str(d),TMPDIR=str(d),BLENDER_USER_RESOURCES=str(d/'blender'),XDG_CACHE_HOME=str(d/'cache'),XDG_CONFIG_HOME=str(d/'config'))
                pr=subprocess.run([str(binary.resolve()),'-b','-t','1','--factory-startup','--disable-autoexec','--offline-mode',
                   '--python-exit-code','5','--python',str(Path(__file__).with_name('inspect_object_worker.py').resolve()),
                   '--',str(d),name],cwd=d,env=env,capture_output=True,timeout=240)
                require(pr.returncode==0,'Blender inspection failed: '+(pr.stdout+pr.stderr).decode(errors='replace')[-1400:])
                snapshot_meta=snapshot({'path':str(d/'input.blend'),'sha256':req['source']['sha256']})
                require(snapshot_meta[3]&0o777==0o400,'Inspection snapshot permissions changed')
                f=d/'read.json';require(f.stat().st_size<=16<<20,'Inspection report exceeds limit')
                item=json.loads(f.read_bytes());pids.append(item.pop('pid'));reports.append(item)
                (d/'input.blend').unlink()  # our own temporary copy, not the author file
            require(reports[0]==reports[1] and pids[0]!=pids[1] and ids[0]==ids[1]==snapshot(req['source']),
                    'Original identity changed or independent object reports differ')
            result={'schema':'surface.object-inspection.v1','source_sha256':req['source']['sha256'],'request_sha256':a.expected_sha256,
                    'fresh_processes':pids,'object_report':reports[0],'source_unchanged':True,'external_file_contents_checked':False}
            data=encode(result);require(len(data)<=16<<20,'Report exceeds limit');out=root/'verified.json';out.write_bytes(data)
            publish(out,fd,dest.name)
            return dict(output=str(dest),sha256=hashlib.sha256(data).hexdigest(),object=name,slots=len(reports[0]['slots']),
                        fresh_processes=pids,source_unchanged=True)
