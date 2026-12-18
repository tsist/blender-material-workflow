"""Launch standalone stock Blender through the project's discovered executable."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

HERE = Path(__file__).resolve().parent
WORKSPACE = HERE.parents[3]


def sha(path):
    with Path(path).open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def write_json(path, value):
    with Path(path).open("x", encoding="utf-8") as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2, allow_nan=False)
        stream.write("\n")


def new_root(path):
    path = Path(path)
    if not path.is_absolute():
        raise ValueError("--out must be an absolute new directory")
    path = path.resolve()
    path.mkdir(parents=True, exist_ok=False)
    return path


def discover():
    exe = shutil.which("pwsh") or shutil.which("powershell")
    command = ("[Console]::OutputEncoding=[Text.Encoding]::UTF8; "
               "$d = & .\\blenderctl.ps1 discover | ConvertFrom-Json; "
               "if (!$d.ok) { throw 'discover failed' }; "
               "$d.data.selected_blender | ConvertTo-Json -Compress")
    info = json.loads(subprocess.check_output([exe, "-NonInteractive", "-Command", command],
                                              cwd=WORKSPACE, timeout=90))
    blender = Path(info["file"])
    if info["version"] != "5.3.0" or not blender.is_absolute() or not blender.is_file():
        raise RuntimeError("Expected the project's Blender 5.3.0")
    return blender


def launch(blender, out, script, task, *args):
    sandbox = out / "_processes" / task
    sandbox.mkdir(parents=True)
    env = {k: v for k, v in os.environ.items()
           if not k.startswith(("BLENDER_USER_", "BLENDER_SYSTEM_", "PYTHONPATH", "PYTHONHOME"))}
    env.update(BLENDER_USER_RESOURCES=str(sandbox), BLENDER_USER_CONFIG=str(sandbox / "config"),
               BLENDER_USER_SCRIPTS=str(sandbox / "scripts"), TEMP=str(sandbox), TMP=str(sandbox),
               PYTHONDONTWRITEBYTECODE="1")
    cmd = [str(blender), "--background", "--factory-startup", "--disable-autoexec",
           "--offline-mode", "--python-exit-code", "1", "--python", str(Path(script).resolve()),
           "--", task, str(out), *map(str, args)]
    log = sandbox / "host.log"
    with log.open("xb") as stream:
        run = subprocess.run(cmd, cwd=sandbox, env=env, stdout=stream, stderr=subprocess.STDOUT,
                             timeout=900)
    if run.returncode:
        print(log.read_bytes()[-2600:].decode("utf8", errors="replace"), file=sys.stderr)
        raise RuntimeError(f"{task} failed ({run.returncode}), see {log}")


def check_host(bpy):
    build = bpy.app.build_hash.decode()
    if (not bpy.app.background or bpy.app.version != (5, 3, 0)
            or build != "02f0899d78e3" or bpy.app.online_access
            or bpy.context.preferences.filepaths.use_scripts_auto_execute):
        raise RuntimeError("Unexpected receiver build or runtime policy")
    addons = sorted(x.module for x in bpy.context.preferences.addons)
    if any("workflow" in key or key.startswith("bl_ext.user") for key in addons):
        raise RuntimeError("Non-factory add-on in stock receiver")
    return {"build": build, "online": False, "autoexec": False, "addons": addons,
            "pid": os.getpid()}
