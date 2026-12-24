"""Local-only protocol, native process and isolated Blender launcher."""
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import stat
import sys
import subprocess
import time
import uuid

HERE = Path(__file__).resolve().parent
CORE = HERE / "native/target/release/surface-core.exe"


def compose_scope():
    """Set only by the dedicated Linux Compose CLI and its fixed child process."""
    root = os.environ.get("SURFACE_PRIVATE_COMPOSE_JOBS")
    if sys.platform != "linux" or not root:
        return None
    path = Path(root)
    require(path.is_absolute() and path.resolve(strict=True) == path and path.is_dir()
            and path.stat().st_uid == os.geteuid() and stat.S_IMODE(path.stat().st_mode) == 0o700,
            "expected private local Compose jobs", "CONFLICT")
    marker = path/".surface-linux-compose-0.9"
    meta = marker.lstat()
    expected = f"surface-linux-compose-0.9 {path.stat().st_dev} {path.stat().st_ino}\n".encode()
    require(stat.S_ISREG(meta.st_mode) and meta.st_uid == os.geteuid() and meta.st_nlink == 1 and
            not meta.st_mode & 0o077 and meta.st_size == len(expected) and marker.read_bytes() == expected,
            "unregistered Compose jobs", "CONFLICT")
    return path


def core_path():
    return Path(os.environ["SURFACE_LINUX_CORE"]) if compose_scope() else CORE


class Failure(Exception):
    def __init__(self, message, code="VALIDATION_FAILED"):
        super().__init__(str(message))
        self.code = code


def require(condition, message, code="VALIDATION_FAILED"):
    if not condition:
        raise Failure(message, code)


def sha(path):
    with open(path, "rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False,
                      separators=(",", ":")).encode("utf-8")


def digest(value):
    return hashlib.sha256(encode(value)).hexdigest()


def _pairs(pairs):
    result = {}
    for k, v in pairs:
        require(k not in result, "duplicate field: " + k, "INVALID_REQUEST")
        result[k] = v
    return result


def read(path, expected=None):
    with open(path, "rb") as stream:
        raw = stream.read(8_388_609)
    require(len(raw) <= 8_388_608, "JSON limit exceeded", "RESOURCE_LIMIT")
    if expected:
        require(hashlib.sha256(raw).hexdigest() == expected, "digest mismatch", "CONFLICT")
    value = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=_pairs)
    require(isinstance(value, dict), "expected a JSON object", "INVALID_REQUEST")
    encode(value)  # reject nonfinite numbers
    return value


def write(path, data, *, replace=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    stage = path.with_suffix("." + uuid.uuid4().hex + ".tmp")
    content = encode(data)
    with stage.open("xb") as stream:
        stream.write(content)
        stream.flush()
        os.fsync(stream.fileno())
    try:
        if replace or os.name == "nt":
            # A non-replacing NT rename already rejects an existing destination.
            (stage.replace if replace else stage.rename)(path)
        else:
            # POSIX rename replaces; only publish if the destination is still absent.
            os.link(stage, path, follow_symlinks=False)
    finally:
        stage.unlink(missing_ok=True)
    return hashlib.sha256(content).hexdigest()


@contextmanager
def lock(path):
    if sys.platform == "linux" and (scope := compose_scope()) is not None:
        import fcntl
        require(path.is_relative_to(scope/"surface") and path.parent.resolve() == path.parent,
                "out-of-scope Compose lock", "CONFLICT")
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        fd = os.open(path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC, 0o600)
        try:
            meta = os.fstat(fd)
            require(stat.S_ISREG(meta.st_mode) and meta.st_uid == os.geteuid()
                    and meta.st_nlink == 1 and not (meta.st_mode & 0o077),
                    "expected a private regular lock file", "CONFLICT")
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as exc:
                raise Failure("operation still active, use lookup", "CONFLICT") from exc
            current = path.stat(follow_symlinks=False)
            require((current.st_dev, current.st_ino) == (meta.st_dev, meta.st_ino),
                    "lock path was replaced", "CONFLICT")
            yield
        finally:
            os.close(fd)
        return
    require(os.name == "nt", "offline job locking is not supported on this platform", "UNSUPPORTED")
    import msvcrt
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+b") as file:
        file.seek(0)
        try:
            msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError as exc:
            raise Failure("operation still active, use lookup", "CONFLICT") from exc
        try:
            yield
        finally:
            file.seek(0)
            msvcrt.locking(file.fileno(), msvcrt.LK_UNLCK, 1)


class Runtime:
    def __init__(self, blender, jobs_dir, timeout):
        if os.name != "nt":
            scope = compose_scope()
            current = Path(jobs_dir)
            require(scope is not None and current.is_absolute() and current.resolve(strict=True) == current,
                    "offline job runner is not supported on this platform", "UNSUPPORTED")
            # The root is used by project_cli; the child gets exactly its own existing process directory.
            require(current == scope or (current.parent == scope/"surface/processes" and
                    len(current.name) == 32 and all(c in "0123456789abcdef" for c in current.name)),
                    "unregistered Linux Compose directory", "CONFLICT")
        self.blender = blender
        self.root = Path(jobs_dir).resolve() / "surface"
        self.timeout = timeout
        self.timings = []

    def native(self, op, **payload):
        core = core_path()
        require(core.is_file(), "build surface-core first (build.ps1)", "NOT_FOUND")
        start = time.perf_counter()
        run = subprocess.run([str(core)], input=encode(dict(op=op, **payload)),
                             capture_output=True, cwd=core.parent, timeout=self.timeout)
        require(run.returncode == 0, "native process failed", "WORKER_FAILED")
        reply = json.loads(run.stdout)
        self.timings.append(dict(operation=op, wall_ms=round((time.perf_counter()-start)*1000, 3),
                                 core_ms=reply["elapsed_us"]/1000))
        require(reply.get("ok"), reply.get("error", "missing response"))
        return reply["data"]

    def host(self, mode, source, expected, **payload):
        start = time.perf_counter()
        uid = uuid.uuid4().hex
        root = self.root / "processes" / uid
        root.mkdir(parents=True)
        token = dict(id=uid, mode=mode, source=str(source), expected=expected)
        write(root / "job.json", dict(token=token, **payload))
        env = {k: v for k, v in os.environ.items()
               if not k.startswith(("BLENDER_USER_", "BLENDER_SYSTEM_", "PYTHONPATH", "PYTHONHOME"))}
        env.update(BLENDER_USER_RESOURCES=str(root), BLENDER_USER_CONFIG=str(root / "config"),
                   BLENDER_USER_SCRIPTS=str(root / "scripts"), TMP=str(root), TEMP=str(root),
                   PYTHONDONTWRITEBYTECODE="1")
        command = [self.blender, "--background", "--factory-startup", "--disable-autoexec",
                   "--offline-mode", "--python-exit-code", "1", "--python", str(HERE/"worker.py"),
                   "--", str(root)]
        if compose_scope():
            command[1:1] = ["-t", "1"]
        with (root / "host.log").open("xb") as stream:
            p = subprocess.run(command, cwd=root, env=env, stdout=stream, stderr=subprocess.STDOUT,
                               timeout=self.timeout)
        self.timings.append(dict(operation=mode, wall_ms=round((time.perf_counter()-start)*1000, 3),
                                 process=uid))
        path = root / "result.json"
        require(path.is_file(), f"worker produced no receipt, see {root / 'host.log'}", "WORKER_FAILED")
        result = read(path)
        require(result.get("token") == token, "mismatched worker response")
        require(p.returncode == 0 and result.get("ok"), result.get("error", "worker failed"))
        return result["observation"]
