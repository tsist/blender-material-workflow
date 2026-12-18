import hashlib
import json
import os
from pathlib import Path
import subprocess

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2].parent
AUDIT=ROOT/"runtime"/"audit"/"material-b2-grip-20261217"
EXE=AUDIT/"target"/"release"/"surface-grip.exe"


def load(path):
    return json.loads(path.read_text(encoding="utf8"))


def dump(path,data):
    with path.open("x",encoding="utf8") as stream:
        json.dump(data,stream,ensure_ascii=False,allow_nan=False,indent=1)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def host(out,task):
    cfg=load(AUDIT/"discover.json")["data"]["selected_blender"]
    assert cfg["version"]=="5.3.0"
    blender=Path(cfg["file"]).resolve(strict=True)
    assert blender.is_relative_to(ROOT/"runtime"/"blender")
    sandbox=out/"host"/task
    sandbox.mkdir(parents=True)
    env={k:v for k,v in os.environ.items() if not k.startswith(
        ("BLENDER_USER_", "BLENDER_SYSTEM_", "PYTHONPATH", "PYTHONHOME"))}
    env.update(BLENDER_USER_RESOURCES=str(sandbox),BLENDER_USER_CONFIG=str(sandbox/"config"),
               BLENDER_USER_SCRIPTS=str(sandbox/"scripts"),TEMP=str(sandbox),TMP=str(sandbox),
               PYTHONDONTWRITEBYTECODE="1")
    cmd=[str(blender),"--background","--factory-startup","--disable-autoexec","--offline-mode",
         "--python-exit-code","1","--python",str(HERE/"host.py"),"--",task,str(out)]
    log=sandbox/"run.log"
    with log.open("xb") as stream:
        result=subprocess.run(cmd,cwd=sandbox,env=env,stdout=stream,stderr=subprocess.STDOUT,timeout=600)
    if result.returncode:
        raise RuntimeError(log.read_bytes()[-2200:].decode("utf8",errors="replace"))
