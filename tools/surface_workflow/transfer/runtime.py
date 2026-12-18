"""Run B3 surface's actual planning, writing, native comparison and child ledger privately."""
import os
import re
import subprocess
import uuid

from .. import api
from ..jobs import Runtime, read, require, write
from .frozen import HERE_T


def environment(path):
    env = {k:v for k,v in os.environ.items()
           if not k.startswith(("BLENDER_USER_", "BLENDER_SYSTEM_", "PYTHONHOME", "PYTHONPATH"))}
    for key, sub in dict(TMP="tmp", TEMP="tmp", TMPDIR="tmp", BLENDER_USER_RESOURCES="prefs",
                         BLENDER_USER_CONFIG="prefs/config", BLENDER_USER_DATAFILES="prefs/datafiles",
                         BLENDER_USER_SCRIPTS="prefs/scripts", BLENDER_USER_EXTENSIONS="prefs/extensions",
                         BLENDER_USER_CACHE="cache").items():
        (path/sub).mkdir(exist_ok=True, parents=True)
        env[key] = str(path/sub)
    env.update(PYTHONDONTWRITEBYTECODE="1", OMP_NUM_THREADS="2", OPENBLAS_NUM_THREADS="1")
    return env


class Private(Runtime):
    def __init__(self, blender, directory, timeout, owner, uv=None):
        super().__init__(blender, directory, timeout)
        # Public Ledger always looks under jobs_dir/surface/requests. A verified
        # child must NEVER be addressable there, even between write and restore.
        self.root = directory / "sealed"
        self.owner = owner
        self.uv = uv
        self.proofs = {}

    def invoke(self, path, mode, file, expected, **args):
        path.mkdir(parents=True)
        token = dict(id=uuid.uuid4().hex, owner=self.owner, mode=mode, source=str(file),
                     expected=expected)
        key = write(path/"job.json", dict(token=token, **args))
        command = [str(self.blender), "--background", "--factory-startup", "--disable-autoexec",
                   "--offline-mode", "--threads", "2", "--python-exit-code", "1", "--python",
                   str(HERE_T/"worker.py"), "--", key]
        with (path/"host.log").open("xb") as log:
            proc = subprocess.run(command, cwd=path, env=environment(path), stdout=subprocess.PIPE,
                                  stderr=subprocess.STDOUT, timeout=self.timeout)
            log.write(proc.stdout)
        stamps = re.findall(rb"(?m)^SURFACE_TRANSFER ([a-f0-9]{64})\r?$", proc.stdout)
        require(proc.returncode == 0 and len(stamps) == 1, f"{mode} failed, see {path/'host.log'}",
                "WORKER_FAILED")
        stamp = stamps[0].decode("ascii")
        result = read(path/"result.json", stamp)
        require(result["job_sha256"] == key and result["token"] == token,
                "different worker or job", "CONFLICT")
        self.proofs[mode] = stamp
        return result["data"]

    def host(self, mode, source, expected, **args):
        data = self.invoke(self.root/mode, mode, source, expected, uv=self.uv["uv"], **args)
        require(data["uv"] == self.uv, "changed UV layer, selection or coordinates")
        return data["observation"]

    def surface_run(self, name, request):
        result = api.dispatch(self, "run", dict(request_id=name, request=str(request)))
        require(result["phase"] == "verified" and not result.get("replay"), "expected new private run")
        return dict(workers=self.proofs, job_id=result["job_id"], state_sha256=result["state_sha256"],
                    receipt_sha256=result["receipt_sha256"])
