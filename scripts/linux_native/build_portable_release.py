# SPDX-License-Identifier: GPL-3.0-or-later
"""Build a source-identified Linux x86_64 CPython 3.12 runtime distribution."""
import argparse
import gzip
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile

ROOT=Path(__file__).resolve().parents[2]
NATIVE=("surface-core","surface-layers","surface-exchange","surface-portable",
        "surface-rebind","lineage-probe","surface-grip","surface-catalog")
WHEELS={
    "numpy-2.4.1-cp312-cp312-manylinux_2_27_x86_64.manylinux_2_28_x86_64.whl":
       "7ad270f438cbdd402c364980317fb6b117d9ec5e226fff5b4148dd9aa9fc6e02",
    "pillow-12.0.0-cp312-cp312-manylinux_2_27_x86_64.manylinux_2_28_x86_64.whl":
       "b87843e225e74576437fd5b6a4c2205d422754f84a06942cfaf1dc32243e45a8"
}
BLENDER=dict(version="5.3.0",build_hash="02f0899d78e3",archive_sha256=
    "dacb8264197a3f7fda6001285a5a506fc97ee943881261c2c3bd63c882f22e05",archive_bytes=406944100,
    url="https://mirror.blender.org/release/Blender5.3/blender-5.3.0-linux-x64.tar.xz",
    bundled=False)

PYTHON_WRAPPER="""#!/bin/sh
set -eu
base=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd -P)
python=${SURFACE_PYTHON:-python3.12}
unset PYTHONHOME PYTHONUSERBASE PYTHONSTARTUP
export PYTHONNOUSERSITE=1 PYTHONDONTWRITEBYTECODE=1
export PYTHONPATH="$base/lib/site-packages"
"$python" -s -B -c 'import sys,platform; assert platform.python_implementation()=="CPython" and sys.version_info[:2]==(3,12) and platform.machine()=="x86_64", "Use CPython 3.12 Linux x86_64"'
exec "$python" -s -B "$@"
"""
LAUNCHER="""#!/bin/sh
set -eu
base=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd -P)
exec "$base/bin/surface-python" "$base/tools/blenderctl/launcher.py" "$@"
"""
BIN_LAUNCHER="""#!/bin/sh
set -eu
base=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd -P)
exec "$base/blenderctl" "$@"
"""
DOCS="""# Surface Workflow Linux 可移动 CLI（自包含运行代码与原生工具）
此包为固定 Git 提交生成的 **Linux x86_64 / CPython 3.12** 独立运行候选，不是全部 Windows 受管功能、签收或生产入库许可。原版 Windows 路由不适用时继续返回明确拒绝。

## 解包、依赖和校验
1. 下载同一发布产物中的 .tar.gz 与 SHA256SUMS.txt，从可信固定版本核对 `sha256sum -c SHA256SUMS.txt`。只解压至全新的自有目录；不要覆盖旧安装或生产工程。
2. 使用已安装的 **CPython 3.12 x86_64**（3.12.x ABI）以及符合 release-manifest.json 中必要共享库/GLIBC 要求的 Linux。NumPy 2.4.1 与 Pillow 12.0.0 的固定官方 manylinux wheels 已在构建时验证并解包进 lib/site-packages；无需在目标机器 pip 下载。可通过 SURFACE_PYTHON 指定可信 CPython 3.12 绝对路径。
3. 另需固定的官方 Blender 5.3.0 Linux x64（build 02f0899d78e3）。此大体积外部程序未重复放入归档；release-manifest.json 给出官方归档地址、完整 SHA256 和精确版本。核完归档再解压，使用命令要求的 --blender 绝对路径；不要用不确定的 PATH 版替代。Linux 无窗口操作不是视口或物理GPU验证。
4. 在解包根目录运行 `./bin/surface-python scripts/linux_native/verify_portable_release.py --root "$PWD"` 校验全部文件和执行位、八个 ELF 与实际 Python 模块来源。运行 `./bin/blenderctl discover --product surface --actions --limit 200` 查询本机已声明的具体支持和不支持范围。用各子命令 --help 后在独立工作副本上试，不要拿工具列表冒充全面验收。

## 使用
- `bin/blenderctl` 或根目录 `blenderctl` 均为不依赖原源码检出位置的相对路径启动器。可以移动完整解包目录；不创建或复制不可移动 venv，运行时 Python 从相对 lib/site-packages 导入。旧版在途作业有原安装路径与签名绑定，不保证在移动或升级安装后接续；应当保留原安装，包验证只针对移动后新起的作业。
- 八个 native 可执行文件位于 bin/。需要底层参数时显式传 --core、--layers 或 --exchange-core，并以对应 bin 文件的实际绝对路径调用。
- dist/ 下是同一次源码构建产生的 Blender 扩展 ZIP、配套技能 ZIP 与其摘要。是否安装扩展另按项目规范，不改变已安装正式插件。
- 已通过哪些工序以该固定版本的实际 CI、对应技能和 docs/LINUX-CLI.md、docs/LINUX-PROJECT.md 为准。源生图、材质、场景和交换操作的参数由实际 CLI 及项目白模约束确定。
- 原生 ELF 编译、依赖链接和启动检查，不代表八套所有 Windows 受管业务已移植。真实包验证记录列明实际代表性生产链和未覆盖的环节。未经批准不覆盖旧文件、不发布正式资产、不启用受管权限。
"""

def sha(path):
    with path.open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()

def call(argv,**kw):return subprocess.check_output([str(i) for i in argv],cwd=ROOT,**kw)
def put(path,content,mode=0o644):
    path.parent.mkdir(parents=True,exist_ok=True)
    with path.open("xb") as f:f.write(content.encode() if isinstance(content,str) else content)
    path.chmod(mode)
def source_blob(path):
    raw=path.read_bytes();return hashlib.sha1(b"blob "+str(len(raw)).encode()+b"\0"+raw).hexdigest()
def runtime_source(name):
    if name in {"LICENSE","README.md","README.zh-CN.md","SECURITY.md","THIRD_PARTY_NOTICES.md","CHANGELOG.md"}:return True
    if not name.startswith(("tools/","scripts/","skills/","docs/")):return False
    p=Path(name)
    if any(s in {".git","target","__pycache__",".venv"} for s in p.parts):return False
    # Include all actual Python/data/docs assets and checked-in contract/build
    # metadata. Native Rust implementation files are not a runtime dependency.
    return p.suffix.lower() not in {".rs",".ps1",".exe",".dll",".pdb",".lib",".obj"}

def pack(root, a, output):
    commit=call(["git","rev-parse","HEAD"]).decode().strip()
    assert re.fullmatch("[0-9a-f]{40}",commit) and commit==a.expected_head
    subprocess.run(["git","merge-base","--is-ancestor",a.qualified_base,commit],cwd=ROOT,check=True)
    subprocess.run(["git","diff","--quiet","HEAD"],cwd=ROOT,check=True)
    records={}
    for entry in call(["git","ls-files","--stage","-z"]).split(b"\0"):
        if not entry:continue
        head,raw=entry.split(b"\t",1);mode,blob,stage=head.decode().split()
        name=raw.decode("utf8")
        if not runtime_source(name):continue
        assert stage=="0" and mode in ("100644","100755") and ".." not in Path(name).parts,name
        src=ROOT/name
        assert src.is_file() and not src.is_symlink() and source_blob(src)==blob,name
        dest=root/name
        put(dest,src.read_bytes(),0o755 if mode=="100755" else 0o644)
        records[name]=dict(git_blob=blob,mode=mode)
    assert (root/"tools/blenderctl/launcher.py").exists()
    put(root/"blenderctl",LAUNCHER,0o755);put(root/"bin/blenderctl",BIN_LAUNCHER,0o755)
    put(root/"bin/surface-python",PYTHON_WRAPPER,0o755);put(root/"INSTALL.zh-CN.md",DOCS)
    native={}
    for name in NATIVE:
        src=a.native/name
        assert src.is_file() and not src.is_symlink() and os.access(src,os.X_OK)
        with src.open("rb") as f:
            header=f.read(20);assert header[:6]==b"\x7fELF\x02\x01" and header[18:20]==b"\x3e\x00",name
        dest=root/"bin"/name;put(dest,src.read_bytes(),0o755)
        versions=call(["readelf","--version-info",dest],text=True)
        glibc=sorted({m for m in re.findall(r"GLIBC_(\d+\.\d+(?:\.\d+)?)",versions)},
                     key=lambda v:tuple(map(int,v.split("."))))
        dynamic=call(["readelf","-d",dest],text=True)
        deps=re.findall(r"Shared library:\s*\[([^\]]+)\]",dynamic)
        native[name]=dict(sha256=sha(dest),max_glibc_symbol_version=glibc[-1] if glibc else None,
                          dynamic_needed=deps)
    vendor=root/"lib/site-packages";vendor.mkdir(parents=True)
    wheels=[]
    for file,digest in WHEELS.items():
        wheel=a.wheels/file;assert sha(wheel)==digest
        wheels.append(str(wheel))
    subprocess.run([sys.executable,"-m","pip","install","--no-index","--no-deps","--no-compile",
                    "--target",str(vendor),*wheels],cwd=root,check=True)
    # Entry point scripts emitted by pip use the builder interpreter path and
    # are unnecessary here. Actual Python libraries and package licenses stay.
    if (vendor/"bin").is_dir():shutil.rmtree(vendor/"bin")
    for p in vendor.glob("*.dist-info/direct_url.json"):p.unlink()
    subprocess.run([sys.executable,str(ROOT/"scripts/build_release.py"),"--output",str(root/"dist")],cwd=ROOT,check=True)
    subprocess.run([sys.executable,str(ROOT/"scripts/build_release.py"),"--output",str(root/"dist"),"--verify"],cwd=ROOT,check=True)
    read=subprocess.check_output([str(root/"blenderctl"),"discover","--product","surface","--actions","--limit","200"],cwd=root)
    discovered=json.loads(read)["data"]["actions"]["items"]
    action_info=[dict(action_id=r["action_id"],cli_command=r["cli_command"],
                      host_supported=r["host_supported"],host_scope=r.get("host_scope","")) for r in discovered]
    files={}
    for f in sorted(root.rglob("*")):
        assert not f.is_symlink(),f
        if f.is_file():
            name=f.relative_to(root).as_posix();mode=0o755 if f.stat().st_mode & 0o111 else 0o644;f.chmod(mode)
            assert "__pycache__" not in f.parts,name
            files[name]=dict(sha256=sha(f),bytes=f.stat().st_size,mode=oct(mode))
    manifest=dict(schema="surface.linux-runtime.v1",surface_version="0.9.0",source_commit=commit,
        qualified_base=a.qualified_base,target="linux-x86_64",python="CPython 3.12.x",blender=BLENDER,
        wheel_sha256=WHEELS,source_files=records,native=native,actions=action_info,payload=files,
        builder=dict(rustc=call(["rustc","--version"]).decode().strip(),cargo=call(["cargo","--version"]).decode().strip(),
                     glibc=call(["ldd","--version"]).decode().splitlines()[0]),
        scope="Build artifact; implemented discovery rows are not blanket workflow acceptance; run the isolated package verification")
    put(root/"release-manifest.json",json.dumps(manifest,sort_keys=True,indent=2,ensure_ascii=False))
    archive=output/(root.name+".tar.gz")
    with archive.open("xb") as raw,gzip.GzipFile(filename="",fileobj=raw,mode="wb",mtime=0) as compressed,tarfile.open(mode="w",fileobj=compressed) as tar:
        for file in sorted([root,*root.rglob("*")]):
            assert file.is_dir() or file.is_file()
            arc=root.name+("/"+file.relative_to(root).as_posix() if file!=root else "")
            info=tar.gettarinfo(str(file),arcname=arc)
            info.uid=info.gid=0;info.uname=info.gname="root";info.mtime=0
            info.mode=0o755 if file.is_dir() else file.stat().st_mode&0o777
            if file.is_file():
                with file.open("rb") as f:tar.addfile(info,f)
            else:tar.addfile(info)
    put(output/"SHA256SUMS.txt",sha(archive)+"  "+archive.name+"\n")
    put(output/"release-manifest.json",(root/"release-manifest.json").read_bytes())
    print("PACKAGED",archive.name,archive.stat().st_size,sha(archive),len(files),len(NATIVE))

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for key in ("native","wheels","output"):p.add_argument("--"+key,type=Path,required=True)
    p.add_argument("--expected-head",required=True);p.add_argument("--qualified-base",required=True)
    a=p.parse_args()
    assert sys.platform=="linux" and platform.machine()=="x86_64" and sys.version_info[:2]==(3,12)
    a.output.mkdir(mode=0o700)
    with tempfile.TemporaryDirectory(prefix="surface-package-",dir=a.output.parent) as tmp:
        root=Path(tmp)/("surface-workflow-0.9.0-linux-x86_64-"+a.expected_head[:12]);root.mkdir()
        pack(root,a,a.output)
if __name__=="__main__":main()
