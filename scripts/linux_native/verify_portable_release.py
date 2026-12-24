# SPDX-License-Identifier: GPL-3.0-or-later
"""Read-only verification of the actual extracted Linux runtime content."""
import argparse
import hashlib
import json
import platform
from pathlib import Path
import subprocess
import sys

NATIVE={"surface-core","surface-layers","surface-exchange","surface-portable",
        "surface-rebind","lineage-probe","surface-grip","surface-catalog"}
def sha(p):
    with p.open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()
def blob(p):
    r=p.read_bytes();return hashlib.sha1(b"blob "+str(len(r)).encode()+b"\0"+r).hexdigest()
def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--root",type=Path,required=True)
    p.add_argument("--expected-commit");p.add_argument("--ignore-write-bit",action="store_true",
        help="Only for a deliberately read-only test copy; executable bits must still agree")
    a=p.parse_args();root=a.root.resolve(strict=True)
    manifest=json.loads((root/"release-manifest.json").read_text())
    assert manifest["schema"]=="surface.linux-runtime.v1" and manifest["target"]=="linux-x86_64"
    if a.expected_commit:assert a.expected_commit==manifest["source_commit"]
    payload=manifest["payload"];actual=set()
    for f in root.rglob("*"):
        assert not f.is_symlink()
        if f.is_file():actual.add(f.relative_to(root).as_posix())
    assert actual==set(payload)|{"release-manifest.json"},(actual-set(payload),set(payload)-actual)
    for name,row in payload.items():
        f=root/name;assert f.stat().st_size==row["bytes"] and sha(f)==row["sha256"],name
        mode=f.stat().st_mode&0o777;expected=int(row["mode"],8)
        if a.ignore_write_bit:mode|=expected&0o222
        assert mode==expected,(name,oct(mode),row["mode"])
    for name,row in manifest["source_files"].items():
        assert blob(root/name)==row["git_blob"],name
    assert set(manifest["native"])==NATIVE
    links={}
    for name in sorted(NATIVE):
        f=root/"bin"/name
        assert sha(f)==manifest["native"][name]["sha256"] and f.stat().st_mode&0o111
        with f.open("rb") as r:
            b=r.read(20);assert b[:6]==b"\x7fELF\x02\x01" and b[18:20]==b"\x3e\x00"
        result=subprocess.run(["ldd",str(f)],capture_output=True,text=True,check=True)
        assert "not found" not in result.stdout,result.stdout
        links[name]=[s.strip() for s in result.stdout.splitlines() if s.strip()]
    assert platform.machine()=="x86_64" and sys.version_info[:2]==(3,12)
    import numpy,PIL
    vendor=root/"lib/site-packages"
    assert numpy.__version__=="2.4.1" and PIL.__version__=="12.0.0"
    assert Path(numpy.__file__).resolve().is_relative_to(vendor) and Path(PIL.__file__).resolve().is_relative_to(vendor)
    print(json.dumps(dict(source=manifest["source_commit"],qualified_base=manifest["qualified_base"],
         verified_files=len(payload),native=list(links),native_dependencies=links,
         python=sys.version,python_deps={"numpy":numpy.__version__,"pillow":PIL.__version__},
         vendor_imports=True,blender_requirement=manifest["blender"]),indent=2))
if __name__=="__main__":main()
