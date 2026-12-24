# SPDX-License-Identifier: GPL-3.0-or-later
"""Bake an explicitly pinned numeric periodic relief into a NEW portable package.

Linux x86_64 only. This data-only command never opens a supplied Blender file,
node graph, script or Windows transaction. It accepts bounded integer micrometre
height samples and linear base colour / scalar optical constants.
"""
import argparse
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tempfile
import zipfile

from author import publish
from surface_workflow.jobs import Failure, require, sha, encode, _pairs
from surface_workflow.tiling.posix_variant import checked_at, directory, local

CHANNELS = ("base_color","roughness","metallic","normal","ao","height")


def validated(raw):
    p=json.loads(raw.decode("utf-8-sig"),object_pairs_hook=_pairs)
    require(type(p) is dict and set(p)=={"schema","name","size_mm","heights_um","resolution","samples",
                                       "base_color_linear","roughness","metallic"} and
            p["schema"]=="surface.periodic-grid.v1","Expected surface.periodic-grid.v1","INVALID_REQUEST")
    encode(p)
    n=p["name"]
    require(isinstance(n,str) and n==n.strip() and 0<len(n.encode())<=63 and n.isprintable(),
            "Invalid material name","INVALID_REQUEST")
    size=p["size_mm"]
    require(type(size) is list and len(size)==2 and all(type(v) is int and 20<=v<=1000 for v in size),
            "Tile size in whole millimetres, 20..1000 per axis","INVALID_REQUEST")
    require(type(p["resolution"]) is int and p["resolution"] in (64,128,256,512) and
            type(p["samples"]) is int and 8<=p["samples"]<=64,"Bounded resolution 64..512 and samples 8..64")
    grid=p["heights_um"]
    require(type(grid) is list and 4<=len(grid)<=64 and all(type(r) is list for r in grid),
            "Height grid: 4..64 rows")
    ny,nx=len(grid),len(grid[0])
    require(4<=nx<=64 and all(len(r)==nx for r in grid),"Rectangular height grid: 4..64 columns")
    require(all(type(v) is int and abs(v)<=min(size)*1000//4 for r in grid for v in r),
            "Expected bounded integer micrometre samples")
    lo=min(v for r in grid for v in r); hi=max(v for r in grid for v in r)
    require(hi-lo<=min(size)*1000//4,"Relief over one quarter of shortest tile side")
    # Include the wraparound edge. Keep gradients below the tangent-grazing
    # limit and geometry within a single height at each XY.
    for j,row in enumerate(grid):
        for i,v in enumerate(row):
            require(abs(v-row[(i+1)%nx])*nx<=size[0]*1500 and
                    abs(v-grid[(j+1)%ny][i])*ny<=size[1]*1500,
                    "Adjacent/wrap height slope exceeds 1.5")
    def scalar(x):
        return type(x) in (float,int) and 0<=x<=1
    require(type(p["base_color_linear"]) is list and len(p["base_color_linear"])==3 and
            all(scalar(v) for v in p["base_color_linear"]) and scalar(p["roughness"]) and scalar(p["metallic"]),
            "Linear PBR constants must be in [0,1]")
    return p


def gate(root):
    mem=next(int(l.split()[1]) for l in Path("/proc/meminfo").read_text().splitlines()
             if l.startswith("MemAvailable:"))
    require(mem>=2*1024**2 and shutil.disk_usage(root).free>=3*1024**3,
            "Need 2 GiB available memory and 3 GiB free working storage","RESOURCE_LIMIT")


def bake(a):
    require(sys.platform=="linux" and platform.machine()=="x86_64","Linux x86_64 required")
    source=local(a.request,".json")
    with directory(source.parent) as sfd:
        raw=checked_at(sfd,source.name,a.expected_sha256,1<<20)
    p=validated(raw)
    require(a.blender.is_absolute() and a.blender.is_file() and os.access(a.blender,os.X_OK),
            "Specify a trusted Blender 5.3.0 executable")
    dest=local(a.output,".zip")
    with directory(dest.parent) as fd:
        meta=os.fstat(fd)
        require(meta.st_uid==os.geteuid() and not meta.st_mode&0o022,"Use a private output directory")
        try:
            os.stat(dest.name,dir_fd=fd,follow_symlinks=False)
        except FileNotFoundError:
            pass
        else:
            raise Failure("Destination already exists","CONFLICT")
        gate(dest.parent)
        with tempfile.TemporaryDirectory(prefix=".surface-periodic-",dir=dest.parent) as tmp:
            root=Path(tmp)
            (root/"input.json").write_bytes(raw)
            worker=Path(__file__).with_name("periodic_bake_worker.py").resolve()
            def run(mode):
                gate(root)
                profile=root/("profile-"+mode); profile.mkdir(mode=0o700)
                env={k:v for k,v in os.environ.items() if not k.startswith(("BLENDER_","PYTHON","XDG_","SURFACE_"))}
                env.update(HOME=str(profile),TMPDIR=str(profile),BLENDER_USER_RESOURCES=str(profile/"blender"),
                           XDG_CONFIG_HOME=str(profile/"config"),XDG_CACHE_HOME=str(profile/"cache"),
                           XDG_DATA_HOME=str(profile/"data"),OMP_NUM_THREADS="1",OPENBLAS_NUM_THREADS="1")
                proc=subprocess.run([str(a.blender.resolve(strict=True)),"-b","-t","1","--factory-startup",
                        "--disable-autoexec","--offline-mode","--python-exit-code","3","--python",str(worker),
                        "--",mode,str(root)],cwd=profile,env=env,capture_output=True,timeout=360)
                require(proc.returncode==0,
                        "Blender "+mode+" failed: "+(proc.stdout+proc.stderr).decode(errors="replace")[-4000:],
                        "WORKER_FAILED")
            run("produce")
            package=root/"package"
            info=json.loads((root/"produced.json").read_bytes()); m=json.loads((package/"manifest.json").read_bytes())
            require(m["schema"]=="surface.tile.package.v1" and m["accepted"] is False and
                    sha(package/"manifest.json")==info["manifest_sha256"] and
                    sha(package/"material.blend")==m["material_sha256"] and
                    set(m["recipe"]["maps"])==set(CHANNELS),"Wrong output package")
            for k,r in m["recipe"]["maps"].items():
                require(r["path"]==k+".png" and sha(package/r["path"])==r["sha256"],"Wrong map bytes "+k)
            n=p["resolution"]
            require(info["bake"]["coverage"]==dict(covered=n*n,total=n*n,missing=0) and
                    info["bake"]["device"]=="CPU" and info["bake"]["normal_space"]=="TANGENT_POS_Y" and
                    info["bake"]["channels"]["normal"]["pass_type"]=="NORMAL" and
                    info["bake"]["channels"]["ao"]["pass_type"]=="AO" and
                    info["bake"]["channels"]["height"]["pass_type"]=="BVH_CENTER_RAY" and
                    info["bake"]["channels"]["height"]["coverage"]==n*n and
                    info["bake"]["channels"]["height"]["cycles_reference"]["pass_type"]=="EMIT" and
                    info["bake"]["channels"]["height"]["cycles_comparison"]["centre_height_sha256"]==
                        m["recipe"]["maps"]["height"]["sha256"],"Expected complete CPU and centre-ray projection")
            # The independent process receives only its packed material library
            # and the expected recipe, never a source geometry file or PNGs
            # at the locations used by the producer.
            iso=root/"isolated"; iso.mkdir()
            shutil.copyfile(package/"material.blend",iso/"material.blend")
            (root/"expected.json").write_bytes(encode(dict(recipe=m["recipe"],library_sha=m["material_sha256"])))
            # Archive the verified output first, then remove the actual
            # source PNGs, generated high and original material-only library.
            archive=root/"result.zip"
            files={f.name:f for f in package.iterdir()}
            expected_names={k+".png" for k in CHANNELS}|{"material.blend","manifest.json","USAGE.md"}
            require(set(files)==expected_names,"Unexpected output file set")
            files.update({"source-grid.json":root/"input.json","bake-proof.json":root/"produced.json",
                          "source-geometry.json":root/"geometry.json",
                          "cycles-height-reference.png":root/"cycles-height-reference.png"})
            require(sum(f.stat().st_size for f in files.values())<=64<<20,"Output package exceeds 64 MiB")
            with zipfile.ZipFile(archive,"x",compression=zipfile.ZIP_DEFLATED,compresslevel=4) as z:
                for name,path in sorted(files.items()): z.write(path,name)
            shutil.rmtree(package)
            (root/"created-high.blend").unlink()
            (root/"input.json").unlink()
            (root/"cycles-height-reference.png").unlink()
            run("reopen")
            cold=json.loads((root/"verified.json").read_bytes())
            require(cold["independent_append"] and cold["packed"] and cold["isolated_library_only"] and
                    set(cold["active_maps"])=={"base_color","roughness","metallic","normal"} and
                    set(cold["auxiliary"])=={"ao","height"} and not cold["previews"],"Independent verification failed")
            cold["diagnostics"]="seams.json"
            checks={"seams.json":root/"diagnostics"/"seams.json","triage.json":root/"diagnostics"/"triage.json"}
            require(sum(f.stat().st_size for f in checks.values())<=4<<20,"Diagnostic budget exceeded")
            with zipfile.ZipFile(archive,"a",compression=zipfile.ZIP_DEFLATED,compresslevel=4) as z:
                z.writestr("reopen-proof.json",encode(cold))
                for name,path in sorted(checks.items()): z.write(path,name)
            with zipfile.ZipFile(archive) as z:
                require(z.testzip() is None and set(z.namelist())==set(files)|set(checks)|{"reopen-proof.json"},
                        "Archive verification failed")
            key=sha(archive)
            publish(archive,fd,dest.name)
            return dict(output=str(dest),sha256=key,request_sha256=a.expected_sha256,accepted=False,
                        bake=info["bake"],reopen=dict(packed=True,independent_append=True),channels=list(CHANNELS))


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--request",type=Path,required=True)
    p.add_argument("--expected-sha256",required=True)
    p.add_argument("--blender",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True,help="NEW ZIP package in a private directory")
    a=p.parse_args()
    try:
        print(json.dumps(bake(a),ensure_ascii=False))
    except (Failure,ValueError,KeyError,TypeError,RuntimeError,OSError,subprocess.TimeoutExpired) as err:
        p.exit(1,str(err)+"\n")


if __name__=="__main__":
    main()
