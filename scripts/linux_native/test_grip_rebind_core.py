# SPDX-License-Identifier: GPL-3.0-or-later
"""Public actual Blender + native Linux core qualification for the grip rebind.

Not the old managed Windows transfer/status/recover; no state-machine claim.
"""
import argparse,hashlib,json,os,shutil,subprocess,sys
from pathlib import Path
from mesh_pair_bake_new import pair_resources
HERE=Path(__file__).resolve().parent
def need(ok,msg):
    if not ok:raise RuntimeError(msg)
def sha(p):
    with p.open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()
def read(p):return json.loads(p.read_bytes())
def invoke(a):
    out=a.evidence.resolve();out.mkdir(mode=0o700)
    b=a.blender.resolve(strict=True);core=a.core.resolve(strict=True);r=a.rebind.resolve(strict=True)
    keys=sha(core),sha(r);before={}
    for p in (core,r):
        with p.open("rb") as f:need(f.read(4)==b"\x7fELF","Expected real native ELF")
    def run(mode):
        pair_resources(out,512)
        profile=out/("profile-"+mode);profile.mkdir(mode=0o700)
        env={k:v for k,v in os.environ.items() if not k.startswith(("BLENDER_","PYTHON","XDG_","SURFACE_"))}
        env.update(HOME=str(profile),TMPDIR=str(profile),BLENDER_USER_RESOURCES=str(profile/"blender"),
            XDG_CONFIG_HOME=str(profile/"config"),XDG_CACHE_HOME=str(profile/"cache"),
            XDG_DATA_HOME=str(profile/"data"),OMP_NUM_THREADS="1",OPENBLAS_NUM_THREADS="1")
        p=subprocess.run([str(b),"-b","-t","1","--factory-startup","--offline-mode","--disable-autoexec",
            "--python-exit-code","3","--python",str(HERE/"grip_rebind_local_worker.py"),"--",mode,str(out),
            str(core),keys[0],str(r),keys[1]],cwd=profile,env=env,capture_output=True,text=True,timeout=240)
        (out/(mode+".log")).write_text(p.stdout+"\n"+p.stderr)
        need(p.returncode==0,mode+" failed: "+(p.stdout+p.stderr)[-3200:])
        need((sha(core),sha(r))==keys,"Native binaries changed")
    run("fixture")
    inp=read(out/"inputs.json")
    for tag,p,k in (("donor",Path(inp["donor"]["path"]),inp["donor"]["sha256"]),
                    ("target",Path(inp["target"]["source"]),inp["target"]["sha256"])):
        need(sha(p)==k,"Wrong authored fixture");p.chmod(0o400);before[p]=k
    run("donor");source=read(out/"donor-snapshot/snapshot.json")
    for k in ("contact","guard","coverage","baseline","weight","add","erase"):
        p=Path(source["grip"]["maps"][k]["path"]);before[p]=sha(p);p.chmod(0o400)
    run("map");mapped=read(out/"mapped/proof.json")
    need(set(mapped["negative"])=={"incomplete","shifted_uv","wrong_corner"} and
         "incomplete" in mapped["negative"]["incomplete"] and "UV anchor drift" in mapped["negative"]["shifted_uv"]
         and "reversed" in mapped["negative"]["wrong_corner"],"Actual native negatives mismatch")
    run("compose");run("restore");restored=read(out/"restored/proof.json")
    for p,k in before.items():need(sha(p)==k,"Original input or seven maps changed")
    iso=out/"independent";iso.mkdir(mode=0o700)
    shutil.copyfile(Path(restored["candidate"]),iso/"recipient.blend")
    need(sha(iso/"recipient.blend")==restored["candidate_sha256"],"Wrong final candidate")
    (iso/"expected.json").write_text(json.dumps(dict(donor=source,mapped=mapped,restored=restored,target=inp["target"])))
    held=out/"prior-evidence";held.mkdir(mode=0o700)
    for n in ("source","donor-snapshot","mapped","composed","restored"):
        (out/n).rename(held/n)
    for p,k in before.items():
        need(not p.exists() and sha(held/p.relative_to(out))==k,"Source not isolated or changed")
    run("cold")
    final=read(iso/"verified.json")
    need(final["independent_reopen"] and final["family_restored"] and final["original_target_uv_and_slots"]
         and final["parents"]==12 and final["children"]==36 and final["actual_source_size"]==[64,64]
         and final["actual_target_size"]==[96,64] and all(p["nonzero"]>=0 for p in final["seven"].values())
         and final["protected_violations"]==0 and sha(iso/"recipient.blend")==final["candidate_sha256"],
         "Actual final independently reopened grip rebind failed")
    report=dict(schema="surface.local-grip-rebind.qualification.v1",candidate_sha256=final["candidate_sha256"],
        source_unchanged=True,original_paths_absent=True,core_sha256=keys[0],rebind_sha256=keys[1],
        parents=final["parents"],children=final["children"],events=final["events"],pins=final["pins"],
        negative=final["negative"],source_size=final["actual_source_size"],target_size=final["actual_target_size"],
        seven={k:{"sha256":v["sha256"],"raw_sha256":v["raw_sha256"],"nonzero":v["nonzero"]} for k,v in final["seven"].items()},
        original_uv_and_slots=True,guard_violations=final["protected_violations"],native_family_restored=True,
        independent_reopen=True,managed_windows_transfer=False,lifecycle_recovery_qualified=False,accepted=False)
    (out/"report.json").write_text(json.dumps(report,indent=2))
    print("REAL_GRIP_REBIND_CORE",json.dumps(report),flush=True)
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--blender",type=Path,required=True);p.add_argument("--core",type=Path,required=True)
    p.add_argument("--rebind",type=Path,required=True);p.add_argument("--evidence",type=Path,required=True);invoke(p.parse_args())
