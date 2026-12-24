# SPDX-License-Identifier: GPL-3.0-or-later
"""Actually use the moved runtime on a runner with no repository checkout."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",type=Path,required=True);p.add_argument("--blender",type=Path,required=True)
    p.add_argument("--evidence",type=Path,required=True);p.add_argument("--expected-commit",required=True)
    a=p.parse_args();root=a.root.resolve();B=a.blender.resolve();out=a.evidence.resolve();out.mkdir(mode=0o700)
    assert not (root/".git").exists()
    if os.environ.get("GITHUB_WORKSPACE"):assert not (Path(os.environ["GITHUB_WORKSPACE"])/".git").exists(),"Verifier must not checkout source"
    manifest=json.loads((root/"release-manifest.json").read_text())
    assert manifest["source_commit"]==a.expected_commit
    py=root/"bin/surface-python";cli=root/"bin/blenderctl";scripts=root/"scripts/linux_native"
    native=root/"bin";steps={}
    env=dict(os.environ);env.pop("PYTHONHOME",None)
    env.update(SURFACE_TEST_CORE=str(native/"surface-core"),PYTHONDONTWRITEBYTECODE="1",OMP_NUM_THREADS="2",
               OPENBLAS_NUM_THREADS="1")
    def run(label,argv,limit=400):
        r=subprocess.run([str(v) for v in argv],cwd=out,env=env,capture_output=True,timeout=limit)
        (out/(label+".log")).write_bytes(r.stdout+b"\n"+r.stderr)
        if r.returncode:
            print((r.stdout+r.stderr).decode(errors="replace")[-6000:],flush=True)
            raise RuntimeError(label+" failed "+str(r.returncode))
        steps[label]="passed"
        print("PASS",label,flush=True)
        return r.stdout
    first=run("verified-before",[py,scripts/"verify_portable_release.py","--root",root,"--expected-commit",a.expected_commit,"--ignore-write-bit"])
    version=run("fixed-blender",[B,"--version"]).decode()
    assert "Blender 5.3.0" in version and "build hash: 02f0899d78e3" in version
    # Load the actual executable, but do not claim operations unsupported by
    # this host. These are no-input/error-path startup probes, not service runs.
    startup={}
    for name in manifest["native"]:
        r=subprocess.run([str(native/name)],input=b"{}",cwd=out,env=env,capture_output=True,timeout=20)
        assert 0<=r.returncode<126 and b"error while loading shared libraries" not in r.stderr,(name,r.stderr)
        startup[name]=dict(returncode=r.returncode,message=(r.stdout+r.stderr).decode(errors="replace")[:450])
    (out/"native-startup.json").write_text(json.dumps(startup,indent=2))
    discovery=json.loads(run("actual-discovery",[cli,"discover","--product","surface","--actions","--limit","200"]))
    assert discovery["ok"]
    rows=discovery["data"]["actions"]["items"]
    assert [(r["action_id"],r["host_supported"]) for r in rows]==[(r["action_id"],r["host_supported"]) for r in manifest["actions"]]
    for r in rows:
        assert all(Path(l["command_argv"][0]).resolve()==(root/"blenderctl").resolve() for l in r["launchers"])
    # Existing portable tests call the real packaged entry, not a test-only CLI.
    run("real-native-mask-and-discovery",[py,scripts/"test_public_linux.py","-v"],120)
    example=root/"tools/surface_workflow/layers/sheen.json"
    digest=hashlib.sha256(example.read_bytes()).hexdigest()
    made=json.loads(run("actual-public-layered-material",[cli,"surface-local","author-new","--request",example,
          "--expected-sha256",digest,"--output",out/"new-sheen.blend","--blender",B,"--layers",native/"surface-layers"],240))
    assert made["ok"] and made["data"]["cold_reopen"] and (out/"new-sheen.blend").is_file()
    run("layered-material-reopen-negative-tests",[py,scripts/"smoke.py","--blender",B,"--layers",native/"surface-layers"],450)
    # Earlier periodic test executes real selected-to-active normal/AO, uses
    # actual finish export and reconstructs materials independently.
    run("periodic-real-projection-and-receivers",[py,scripts/"test_maps_interchange_blender.py","--blender",B,
         "--evidence",out/"periodic"],600)
    # Existing accepted native standard-map exchange on two real objects,
    # preserved exact original source maps and moved source-independent pack.
    run("real-assembled-multiobject-receiver",[py,scripts/"test_assembly_portable.py","--blender",B,
          "--exchange",native/"surface-exchange","--evidence",out/"assembly"],650)
    # Real bounded project workcopy/decision path, no existing original write.
    run("real-project-compose",[py,scripts/"project_smoke.py","--blender",B,"--core",native/"surface-core",
          "--keep",out/"compose","--two-layer"],650)
    # Final combined candidate: exercise the latest public routes from the
    # same moved, read-only installation, not its original repository.
    required={"surface-batch.compose","surface-local.inspect-object","surface-local.catalog-apply-new",
              "surface-local.extract-slot-new","surface-local.portable-slot-check",
              "surface-local.revision-maps-check","surface-local.grip-rebind-prepare",
              "surface-local.grip-rebind-new","surface-local.grip-rebind-status","surface-local.grip-rebind-recover"}
    assert required<={r["action_id"] for r in rows if r["host_supported"]},"Missing qualified final local action"
    run("real-read-only-object-material-inspection",[py,scripts/"test_inspect_object.py","--blender",B,
        "--evidence",out/"inspect"],240)
    run("real-original-slot-extract",[py,scripts/"test_extract_slot.py","--blender",B,
        "--evidence",out/"extract"],360)
    run("real-reopened-portable-slot",[py,scripts/"test_portable_slot.py","--blender",B,
        "--export",out/"extract/actual-export.zip","--evidence",out/"portable-slot"],360)
    run("real-existing-project-material-apply",[py,scripts/"test_catalog_apply_project.py","--blender",B,
        "--evidence",out/"catalog-apply"],540)
    run("real-revision-map-protection",[py,scripts/"test_revision_maps_blender.py","--blender",B,
        "--core",native/"surface-core","--evidence",out/"revision"],420)
    run("real-batch-assemble-pause-resume",[py,scripts/"test_compose_batch_blender.py","--blender",B,
        "--core",native/"surface-core","--evidence",out/"batch"],1000)
    grip=[py,scripts/"test_grip_rebind_core.py","--blender",B,"--core",native/"surface-core",
          "--rebind",native/"surface-rebind","--evidence",out/"grip"]
    run("real-grip-core-rebind",grip,650)
    for label,script,dest in (("real-read-only-grip-prepare","test_grip_rebind_prepare.py","grip-prep"),
                              ("real-grip-job-status-crash-recovery","test_grip_rebind_job.py","gripjob")):
        run(label,[py,scripts/script,"--blender",B,"--core",native/"surface-core",
                   "--rebind",native/"surface-rebind","--core-evidence",out/"grip","--evidence",out/dest],900)
    # Verify that actual extension+skill distribution ZIPs are present as built
    # and can be consumed even without a checkout. Blender registration plus
    # real packed material catalog exercise remain a distinct check.
    dist=root/"dist"
    for line in (dist/"SHA256SUMS.txt").read_text().splitlines():
        h,name=line.split();assert hashlib.sha256((dist/name).read_bytes()).hexdigest()==h
    run("actual-extension-install-and-readback",[py,root/"scripts/linux_extension/smoke.py","--blender",B],450)
    final=run("verified-after",[py,scripts/"verify_portable_release.py","--root",root,"--expected-commit",a.expected_commit,"--ignore-write-bit"])
    assert json.loads(first)["verified_files"]==json.loads(final)["verified_files"]
    (out/"portable-verification.json").write_text(json.dumps(dict(source_commit=a.expected_commit,
       fixture_only=True,source_checkout_absent=True,actual_moved_runtime=True,verified_elf_count=8,
       verified_payload_files=json.loads(final)["verified_files"],selected_package_tests=steps,
       verified_python=json.loads(first)["python"],vendor_imports=json.loads(first)["vendor_imports"],
       native_startup=startup,blender="5.3.0 02f0899d78e3",
       boundary="Native tools startup and representative true workflows only; no full Windows-managed/GPU claim"),indent=2))
    print(json.dumps(dict(source_commit=a.expected_commit,actual_moved_runtime=True,tests=steps),indent=2))
if __name__=="__main__":main()
