# SPDX-License-Identifier: GPL-3.0-or-later
"""Read-only comparison of actual declared exchange pixels, pinned to one white mesh and two author files."""
import hashlib,json,os,re,stat,subprocess,tempfile
from pathlib import Path
from author import publish
from inspect_object import snapshot
from mesh_pair_bake_new import pinned,pair_resources
from surface_workflow.exchange.assembly_receive import contract
from surface_workflow.jobs import require,encode,sha,digest,_pairs
from surface_workflow.tiling.posix_variant import local,directory

def raw_json(raw):
    r=json.loads(raw.decode('utf-8-sig'),object_pairs_hook=_pairs);encode(r);return r
def identity(x):
    s=x.stat(follow_symlinks=False);return [s.st_dev,s.st_ino,s.st_size,s.st_mode,s.st_mtime_ns,s.st_ctime_ns]
def path_read(path,ext,expected,limit,tracked):
    path=local(str(path),ext);s=identity(path);raw=pinned(path,ext,expected,limit)
    require(identity(path)==s and stat.S_ISREG(s[3]) and path.stat().st_nlink==1,"Input changed or has another link")
    if path in tracked:require(tracked[path]==s,"Changed between reads")
    tracked[path]=s;return raw
def rgba_info(path):
    # The native comparator validates complete bytes and dimensions of a plain 8/16-bit protection image.
    b=path.read_bytes()[:33];require(len(b)==33 and b[:8]==b"\x89PNG\r\n\x1a\n" and b[24] in (8,16) and b[25]==0,"Expected 8/16-bit grayscale protection PNG")
    return b[24]
def inspect_meshes(d,blender,target_rows,source_refs):
    (d/'targets.json').write_bytes(encode(target_rows));proofs=[];ids=[]
    for side,ref in source_refs.items():
        pair_resources(d,128);f=d/(side+".blend");st=snapshot(ref,f,cap=128<<20);f.chmod(0o400)
        held=d/("profile-"+side);held.mkdir(mode=0o700)
        env={k:v for k,v in os.environ.items() if not k.startswith(("BLENDER_","PYTHON","XDG_","SURFACE_"))}
        env.update(HOME=str(held),TMPDIR=str(held),BLENDER_USER_RESOURCES=str(held/"blender"),XDG_CONFIG_HOME=str(held/"config"),XDG_CACHE_HOME=str(held/"cache"))
        cmd=[str(blender),'-b','-t','1','--factory-startup','--offline-mode','--disable-autoexec','--python-exit-code','5',
            '--python',str(Path(__file__).with_name('revision_geometry_worker.py').resolve()),'--',str(d),side]
        p=subprocess.run(cmd,cwd=held,env=env,capture_output=True,timeout=240)
        require(p.returncode==0,"Geometry check failed: "+(p.stdout+p.stderr).decode(errors="replace")[-1600:])
        require(f.stat().st_mode&0o777==0o400 and sha(f)==ref["sha256"],"Read-only project snapshot changed")
        proofs.append(raw_json((d/(side+'-read.json')).read_bytes()));ids.append(st);f.unlink()
    require(proofs[0]==proofs[1]==proofs[2],"White/author model transform, original geometry, face slot or UV differs")
    require(all(snapshot(ref,cap=128<<20)==id0 for ref,id0 in zip(source_refs.values(),ids)),"Original model changed")
    return proofs[0]

def revision(a):
    tracked={};request=path_read(a.request,'.json',a.expected_sha256,1<<20,tracked);req=raw_json(request)
    require(type(req)is dict and set(req)=={"schema","white","before","after","changes"} and
        req["schema"]=="surface.revision-maps.v1","Expected surface.revision-maps.v1")
    for p in (a.blender,a.core):require(p.is_absolute() and p.resolve(strict=True)==p and p.is_file() and os.access(p,os.X_OK),"Use direct trusted native tools")
    tools={str(k):[identity(k),sha(k)] for k in (a.blender,a.core)}
    white=req["white"];require(set(white)=={"path","sha256"},"Expected actual white project and digest")
    dest=local(a.output,'.json');refs={'white':white}
    for side in ('before','after'):
        row=req[side];require(type(row)is dict and set(row)=={'manifest','manifest_sha256','author','author_sha256'},"Expected manifest and actual author project "+side)
        refs[side]={'path':row['author'],'sha256':row['author_sha256']}
    for ref in refs.values():local(ref['path'],'.blend');contract.digest(ref['sha256'])
    require(refs["before"]["sha256"]!=refs["after"]["sha256"],"Same author version")
    with directory(dest.parent) as fd:
        ds=os.fstat(fd);require(ds.st_uid==os.geteuid() and not ds.st_mode&0o022,"Private output parent required")
        try:os.stat(dest.name,dir_fd=fd,follow_symlinks=False)
        except FileNotFoundError:pass
        else:raise FileExistsError("Output exists; only a new report may be written")
        pair_resources(dest.parent,128)
        with tempfile.TemporaryDirectory(dir=dest.parent,prefix=".revision-maps-") as td:
            d=Path(td);total=0;sides={};versions={}
            for side in ("before","after"):
                r=req[side];mf=local(r["manifest"],".json");require(mf.name=="manifest.json","Expected the original manifest.json")
                v=raw_json(path_read(mf,'.json',r['manifest_sha256'],1<<20,tracked))
                contract.validate(v,white['sha256']);require(v["author_sha256"]==r['author_sha256'],"Author pin differs from manifest")
                require(len(v["targets"])<=16,"At most 16 slots in this route");release={}
                for idx,t in enumerate(v["targets"]):
                    channels={}
                    for role,entry in t["maps"].items():
                        size=entry.get('resolution',t['resolution']);raw=path_read(mf.parent/entry['path'],'.png',entry['sha256'],32<<20,tracked)
                        total+=len(raw);require(total<=256<<20,"Combined PNG data exceeds 256 MiB");contract.png(raw,role,size)
                        old=d/(side+"-"+str(idx)+"-"+role+".png");old.write_bytes(raw);old.chmod(0o400)
                        channels[role]=(dict(path=str(old),sha256=entry['sha256']),{k:v for k,v in entry.items() if k not in ('path','sha256')},size)
                    release[t['object'],t['slot']]=(t['uv'],t['resolution'],channels)
                sides[side]=release;versions[side]=r['manifest_sha256']
            before,after=sides['before'],sides['after'];require(before.keys()==after.keys(),"Changed object/slot set")
            wanted={}
            require(type(req['changes'])is list and 1<=len(req['changes'])<=len(before),"Explicit changed slots required")
            for i,c in enumerate(req['changes']):
                contract.fields(c,'object slot roles protect');k=(c['object'],c['slot']);roles=c['roles']
                require(type(k[1])is int and k in before and k not in wanted and type(roles)is list and roles and
                    len(set(roles))==len(roles) and set(roles)<=before[k][2].keys(),"Bad change role/slot")
                mask=c['protect'];bits=None
                if mask is not None:
                    contract.fields(mask,'path sha256');m=d/('guard-'+str(i)+'.png')
                    m.write_bytes(path_read(mask['path'],'.png',mask['sha256'],32<<20,tracked));m.chmod(0o400);bits=rgba_info(m)
                    mask=dict(path=str(m),sha256=mask['sha256'])
                wanted[k]=(set(roles),mask,bits)
            reports=[];selections=[]
            for obj,slot in sorted(before):
                k=(obj,slot);uv,n,old=before[k];uv2,n2,new=after[k]
                require(uv==uv2 and n==n2 and old.keys()==new.keys(),"UV, resolution or channel set differs")
                roles,mask,bits=wanted.get(k,(set(),None,None));changes={}
                for role,(x,meta,size) in old.items():
                    y,m2,newsize=new[role];require(meta==m2 and size==newsize,"Map interpretation or dimensions differ")
                    if role not in roles:require(x['sha256']==y['sha256'],"Unexpected change: "+obj+" "+role);continue
                    payload=dict(op='revision',resolution=size,before=x,after=y,protect=mask)
                    p=subprocess.run([str(a.core)],input=encode(payload),capture_output=True,timeout=120)
                    require(p.returncode==0,"Native comparator failed")
                    q=raw_json(p.stdout);require(q.get('ok'),"Native pixel data rejected: "+str(q.get('error')));diff=q['data']
                    require(diff['changed']>0,"Declared role has no pixel change: "+role)
                    require(diff['violations']==0,"Protected pixels changed at "+str(diff['first_violation_xy'])+" (bottom-left): "+obj+" "+role)
                    changes[role]=dict(before=x['sha256'],after=y['sha256'],**diff)
                reports.append(dict(object=obj,slot=slot,uv=uv,resolution=n,changed=changes,unchanged={r:old[r][0]['sha256'] for r in sorted(old.keys()-roles)},
                    protection_sha256=mask['sha256'] if mask else None,protection_bits=bits))
                selections.append(dict(object=obj,slot=slot,uv=uv))
            witness=inspect_meshes(d,a.blender,selections,refs)
            require(all(identity(p)==key for p,key in tracked.items()) and all(identity(Path(p))==k[0] and sha(p)==k[1] for p,k in tools.items()),"Input or tool changed")
            record=dict(schema='surface.revision-maps.proof.v1',request_sha256=a.expected_sha256,
                white_sha256=white['sha256'],author_sha256={k:refs[k]['sha256'] for k in ('before','after')},manifest_sha256=versions,
                core_sha256=tools[str(a.core)][1],blender_sha256=tools[str(a.blender)][1],targets=reports,real_geometry_uv=witness,
                origin='bottom_left',scope='declared exchange map pixels; no lighting, artistic evaluation, or re-bake attribution',accepted=False)
            f=d/'proof.json';f.write_bytes(encode(record));require(identity(dest.parent)[:2]==[ds.st_dev,ds.st_ino],"Output directory replaced")
            publish(f,fd,dest.name);return dict(output=str(dest),report_sha256=sha(f),**record)

