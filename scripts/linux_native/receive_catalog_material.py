# SPDX-License-Identifier: GPL-3.0-or-later
"""Put one TRUSTED installed Surface library material on a NEW UV sample on Linux.

No existing scenes, jobs, user-authored scripts or catalog writes. The operator
must trust both checksum-pinned native Blender content and the executable. A hash
identifies bytes; it is not evidence that a downloaded Blender file is safe.
"""
import argparse
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
import tempfile

from author import checked, publish
from surface_workflow import builtin_library as catalog
from surface_workflow.jobs import Failure, encode, require, sha
from surface_workflow.tiling.posix_variant import checked_at, directory, local


def stage(index, index_sha256, asset_id, asset_sha256, folder):
    """Revalidate the complete index, then snapshot just its selected material."""
    path = local(index, ".json")
    require(path.name == "index.json", "Use the installed pack's index.json")
    with directory(path.parent) as fd:
        raw = checked_at(fd, path.name, index_sha256, 2 << 20)
    (folder/"index.json").write_bytes(raw)
    rows = catalog.list_assets(folder)
    row = next((r for r in rows if r["id"] == asset_id), None)
    require(row and row["sha256"] == asset_sha256, "Selected catalog ID or asset digest changed")
    matches = [r for r in rows if (r["file"],r["sha256"]) == (row["file"],asset_sha256)]
    require(len(matches) == 1, "Expected a unique catalog file entry")
    src = path.parent / row["file"]
    # The official loader already validated every relative catalog path. Read
    # through held directory descriptors without following links on the input.
    with directory(src.parent) as fd:
        raw = checked_at(fd, src.name, asset_sha256, 64 << 20)
    require(raw, "Empty content library")
    dest = folder / row["file"]
    dest.parent.mkdir(parents=True, exist_ok=True)
    with dest.open("xb") as out:
        out.write(raw)
    return row


def receive(a):
    require(sys.platform=="linux" and platform.machine()=="x86_64","Linux x86_64 required")
    require(a.blender.is_absolute() and a.blender.is_file(),"Specify the trusted Blender 5.3.0 executable")
    dst = local(a.output, ".blend")
    worker = Path(__file__).with_name("receive_catalog_worker.py").resolve()
    with directory(dst.parent) as fd, tempfile.TemporaryDirectory(prefix="surface-catalog-receiver-") as tmp:
        meta=os.fstat(fd)
        require(meta.st_uid==os.geteuid() and not meta.st_mode & 0o022,"Use a private output directory")
        try:
            os.stat(dst.name,dir_fd=fd,follow_symlinks=False)
        except FileNotFoundError:
            pass
        else:
            raise Failure("Destination already exists","CONFLICT")
        root=Path(tmp)
        pack=root/"pack"; pack.mkdir(mode=0o700)
        row=stage(a.index,a.expected_index,a.asset,a.expected_asset,pack)
        receiver=root/"receiver.blend"
        (root/"selected.json").write_bytes(encode(row))
        for mode in ("assign","check"):
            profile=root/("profile-"+mode); profile.mkdir()
            env={k:v for k,v in os.environ.items() if not k.startswith(("BLENDER_","PYTHON","XDG_","SURFACE_"))}
            env.update(HOME=str(profile),TMPDIR=str(profile),BLENDER_USER_RESOURCES=str(profile/"blender"),
                       XDG_CONFIG_HOME=str(profile/"config"),XDG_CACHE_HOME=str(profile/"cache"),
                       XDG_DATA_HOME=str(profile/"data"),OMP_NUM_THREADS="1")
            checked([str(a.blender.resolve(strict=True)),"-b","-t","1","--factory-startup","--disable-autoexec",
                     "--offline-mode","--python-exit-code","3","--python",str(worker),"--",mode,str(root)],
                    cwd=profile,env=env)
            if mode=="assign":
                # Remove the complete staged library before reopening the receiver.
                (pack/row["file"]).unlink()
                (pack/"index.json").unlink()
        report=json.loads((root/"verified.json").read_bytes())
        require(sha(receiver)==report["receiver_sha256"],"Changed candidate")
        publish(receiver,fd,dst.name)
        return dict(output=str(dst),asset=a.asset,asset_sha256=a.expected_asset,
                    catalog_sha256=a.expected_index,accepted=False,**report)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--index",type=Path,required=True)
    p.add_argument("--expected-index",required=True)
    p.add_argument("--asset",required=True,help="exact catalog ID")
    p.add_argument("--expected-asset",required=True,help="trusted material-only .blend SHA-256")
    p.add_argument("--blender",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True,help="NEW .blend path in private directory")
    try:
        print(json.dumps(receive(p.parse_args()),ensure_ascii=False))
    except (ValueError,TypeError,KeyError,OSError,RuntimeError,Failure,subprocess.TimeoutExpired) as exc:
        p.exit(1, str(exc)+"\n")


if __name__=="__main__":
    main()
