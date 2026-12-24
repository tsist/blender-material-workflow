# SPDX-License-Identifier: GPL-3.0-or-later
"""A real, paused multi-target batch; no production inputs, no Blender mocks."""
import argparse,copy,hashlib,json,os,shutil,subprocess,sys
from pathlib import Path
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[1]
def key(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def emit(p,r):p.write_text(json.dumps(r,ensure_ascii=False),'utf-8');return key(p)
def check(ok,msg):
    if not ok:raise RuntimeError(msg)
def run(a):
    d=a.evidence;d.mkdir(mode=0o700,parents=True,exist_ok=False)
    jobs=d/'private';jobs.mkdir(mode=0o700);source=d/'original.blend'
    def cmd(argv,good=True):
        r=subprocess.run(list(map(str,argv)),capture_output=True,text=True,timeout=1150)
        check((r.returncode==0)==good,'Unexpected result: '+(r.stdout+r.stderr)[-4400:])
        return r.stdout if good else r.stdout+r.stderr
    command=[ROOT/'blenderctl','surface-batch','--jobs',jobs,'--core',a.core,'--blender',a.blender]
    def go(*argv):return json.loads(cmd(command+list(argv)))
    def refuse(text, *argv):
        result=cmd(command+list(argv),False);check(text.lower() in result.lower(),result[-1400:])
    def snap(root):return {str(p.relative_to(root)):key(p) for p in root.rglob('*') if p.is_file()}
    cmd([a.blender,'-b','-t','1','--factory-startup','--offline-mode','--disable-autoexec','--python-exit-code','5',
         '--python',HERE/'project_fixture.py','--','--sequence',source])
    source.chmod(0o400);origin=key(source);id0=source.stat()
    layers=json.loads((ROOT/'tools/surface_workflow/layers/minimal.json').read_bytes())
    def target(obj,name,l):return dict(object=obj,slot=0,expected_material=None,edit=dict(op='compose',name=name,layers=l))
    red=copy.deepcopy(layers);red['recipe']['layers'][0]['inputs'][0]['source']['value']=[.6,.01,.01]
    q=dict(schema='surface.compose-batch.v1',source=dict(path=str(source),sha256=origin),
        targets=[target('Review Sphere','Blue Coat',layers),target('Unrelated Cube','Red Coat',red)])
    manifest=d/'approved.json';expected=emit(manifest,q)
    de=copy.deepcopy(q);de['targets'][1]['object']='Review Sphere';wrong=d/'wrong.json';digest=emit(wrong,de)
    refuse('Duplicate target','plan',wrong,digest);check(not any(jobs.iterdir()),'Duplicate registered a job')
    de['targets'][1]['object']='No Such Target';digest=emit(wrong,de);refuse('refused','plan',wrong,digest)
    check(not any(jobs.iterdir()),'Missing second target left partial batch or candidate')
    refuse('No registered batch','status');check(not any(jobs.iterdir()),'Unknown status wrote a file')
    plan=go('plan',manifest,expected);check(plan['phase']=='ready' and plan['completed']==0 and not plan['accepted'],'Bad plan')
    check(go('plan',manifest,expected)['replay'] and not list(jobs.rglob('candidate.blend')),'Duplicate plan duplicated writes')
    before=snap(jobs);refuse('digest mismatch','advance','0'*64);check(snap(jobs)==before,'Stale advance changed job')
    first=go('advance',plan['state_sha256'],'--max-steps','1')
    check(first['phase']=='paused' and first['completed']==1 and not first['final'],'Partial result was promoted or missing')
    prior=first['steps'][0]['candidate'];path=Path(prior['path']);digest_prior=key(path)
    check(prior['sha256']==digest_prior and key(source)==origin and len(list(jobs.rglob('candidate.blend')))==1,'Bad first source or number of candidates')
    before=snap(jobs);check(go('status')==first and snap(jobs)==before,'Status wrote or replaced anything')
    # A prior candidate changed after verification must block all further writes.
    private_copy=d/'private-temporary-recovery.blend';shutil.copyfile(path,private_copy)
    with path.open('ab') as f:f.write(b'x')
    refuse('candidate changed','resume',first['state_sha256'])
    check(len(list(jobs.rglob('candidate.blend')))==1 and key(source)==origin,'Altered-test input caused another candidate')
    shutil.copyfile(private_copy,path);private_copy.unlink();check(key(path)==digest_prior,'Test recovery failed')
    # Arm second target before owner exits. Finish that exact child through the normal native CLI
    # to reproduce a real process interruption between child verification and outer checkpoint.
    armed=go('prepare-next',first['state_sha256'])
    check(armed['phase']=='armed' and not armed['final'] and armed['pending']['from']==prior,'Bad prepared checkpoint')
    w=armed['pending'];native=[ROOT/'blenderctl','surface-project','--jobs',jobs/'batch/jobs','--core',a.core,'--blender',a.blender]
    interrupted=json.loads(cmd(native+['run',w['id'],w['plan'],w['plan_sha256']]))['data']
    check(interrupted['phase']=='verified' and len(list(jobs.rglob('candidate.blend')))==2,'Native checkpoint not reached')
    before=snap(jobs);refuse('digest mismatch','resume',first['state_sha256']);check(snap(jobs)==before,'Stale resume duplicated a subprocess')
    final=go('resume',armed['state_sha256'])
    check(final['phase']=='verified' and final['completed']==2 and not final['accepted'] and
        final['final']['candidate']['sha256']==interrupted['receipt']['candidate_sha256'] and
        final['steps'][1]['receipt_sha256']==interrupted['receipt_sha256'],'Did not reuse exact child receipt')
    check(not list(jobs.rglob('branch-*.json')) and len(list(jobs.rglob('candidate.blend')))==2,'Published a branch or duplicated candidates')
    # Exercise a genuine persisted proof + last verified child with no final pointer.
    # Model only the interrupted outer metadata write in this disposable test fixture.
    state_file=jobs/'batch/state.json';committed_state=state_file.read_bytes()
    pending_final=json.loads(committed_state);pending_final['final']=None;pending_final['phase']='paused'
    state_file.write_text(json.dumps(pending_final,sort_keys=True,separators=(',',':'),ensure_ascii=False))
    pending_key=key(state_file);known_proof=key(jobs/'batch/final-proof.json')
    checked=go('resume',pending_key)
    check(checked==final and key(jobs/'batch/final-proof.json')==known_proof and state_file.read_bytes()==committed_state,
          'Interrupted final publication did not retain exact logical proof')
    before=snap(jobs);duplicate=go('resume',final['state_sha256'])
    check(duplicate['replay'] and duplicate['final']==final['final'] and go('status')==final and snap(jobs)==before,'Completed replay made another output')
    d2=go('plan',manifest,expected);check(d2['replay'] and d2['final']==final['final'],'Identical manifest did not replay')
    wrong=copy.deepcopy(q);wrong['targets'][0]['edit']['name']='Other Finish';other=d/'other.json';wrong_digest=emit(other,wrong)
    refuse('different request','plan',other,wrong_digest);check(snap(jobs)==before,'Conflicting request changed batch')
    check(key(source)==origin and key(path)==digest_prior and source.stat().st_mode==id0.st_mode and source.stat().st_mtime_ns==id0.st_mtime_ns,'Source or first checkpoint changed')
    last=Path(final['final']['candidate']['path']);check(key(last)==final['final']['candidate']['sha256'],'Final digest mismatch')
    public=d/'public-result';public.mkdir(mode=0o700)
    for src,name in ((source,'source.blend'),(path,'first-only.blend'),(last,'combined.blend'),(jobs/'batch/final-proof.json','verified.json')):
        shutil.copyfile(src,public/name);check(key(src)==key(public/name),'Evidence copy mismatch')
    emit(public/'batch-states.json',dict(ready=plan,paused=first,armed=armed,complete=final,replay=duplicate,
        interrupted_verified_receipt=interrupted['receipt_sha256']))
    # A native job canceled legitimately OUTSIDE the batch cannot still be counted verified.
    r=final['steps'][0];before_files={p:key(p) for p in (source,path,last,jobs/'batch/state.json',jobs/'batch/final-proof.json')}
    canceled=json.loads(cmd(native+['cancel',r['id'],r['receipt_sha256']]))['data'];check(canceled['phase']=='canceled','Cancel failed')
    after_cancel=snap(jobs);refuse('candidate changed','status');refuse('candidate changed','resume',final['state_sha256'])
    check(after_cancel==snap(jobs) and all(key(p)==v for p,v in before_files.items()),'Conflict mutated an immutable sample or batch')
    verify=[a.blender,'-b','-t','1','--factory-startup','--offline-mode','--disable-autoexec','--python-exit-code','5','--python',
           HERE/'multi_project_reopen_probe.py','--',public/'source.blend',public/'first-only.blend',public/'combined.blend']
    checklog=cmd(verify);(public/'independent-reopen.txt').write_text(checklog)
    print('COMPOSE_BATCH_REAL',json.dumps(dict(targets=2,first_sha256=digest_prior,final_sha256=key(last),
        source_unchanged=True,reused_verified_second=True,stale_and_conflicting_state_refused=True,
        independent=checklog[-1600:]),ensure_ascii=False))
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--core',type=Path,required=True);p.add_argument('--blender',type=Path,required=True)
    p.add_argument('--evidence',type=Path,required=True);run(p.parse_args())

