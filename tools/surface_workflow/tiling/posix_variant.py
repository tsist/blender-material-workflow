"""Linux data-only variant preparation. Never opens .blend or runs Blender.

A hash covers exactly the bytes inspected here. It is not a writer lock or
an authorization for future use: the consuming job must recheck every hash.
"""
from contextlib import ExitStack, contextmanager
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import uuid

from ..jobs import require, _pairs, encode
from .contract import check_map_header


def local(value, suffix):
    p = Path(value)
    require(p.is_absolute() and not str(value).startswith("//") and ".." not in p.parts
            and p.suffix.lower() == suffix and "\\" not in str(value) and "\0" not in str(value),
            "direct absolute local " + suffix + " path required")
    return p


@contextmanager
def directory(path):
    """Walk every component without following links; hold the final directory."""
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    with ExitStack() as held:
        fd = os.open("/", flags)
        held.callback(os.close, fd)
        for part in path.parts[1:]:
            require(part not in ("", ".", ".."), "direct directory required")
            fd = os.open(part, flags, dir_fd=fd)
            held.callback(os.close, fd)
        yield fd


@contextmanager
def regular_at(dfd, name, limit):
    require(Path(name).name == name and name not in (".", ".."), "expected direct filename")
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
    with os.fdopen(os.open(name, flags, dir_fd=dfd), "rb") as f:
        info = os.fstat(f.fileno())
        require(stat.S_ISREG(info.st_mode) and info.st_size <= limit, "expected bounded regular file")
        yield f, info.st_size


def checked_at(dfd, name, expected, limit, prefix=None):
    require(isinstance(expected, str) and re.fullmatch("[0-9a-f]{64}", expected),
            "expected lowercase SHA-256", "INVALID_REQUEST")
    with regular_at(dfd, name, limit) as (f, _):
        h = hashlib.sha256()
        kept = bytearray()
        used = 0
        while data := f.read(min(1 << 20, limit + 1 - used)):
            used += len(data)
            require(used <= limit, "file grew beyond limit")
            h.update(data)
            kept.extend(data if prefix is None else data[:max(0, prefix - len(kept))])
        require(h.hexdigest() == expected, "digest mismatch: " + name, "CONFLICT")
        return bytes(kept)


class VariantInputs:
    def __init__(self, held, manifest):
        self.base = manifest.parent
        self.fd = held.enter_context(directory(self.base))

    def json(self, path, expected):
        require(path.parent == self.base and path.suffix.lower() == ".json", "expected manifest")
        raw = checked_at(self.fd, path.name, expected, 8 << 20)
        result = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=_pairs)
        require(isinstance(result, dict), "expected a JSON object")
        encode(result)  # reject non-finite values
        return result

    def maps(self, entries, size, micro):
        for key, row in entries.items():
            name = key + ".png"
            require(isinstance(row, dict) and set(row) == {"path", "sha256"}
                    and row["path"] == str(self.base / name), "expected canonical sibling map")
            # Upstream validate() supplies the finite channel allowlist.
            require(name == Path(name).name, "unexpected map filename")
            header = checked_at(self.fd, name, row["sha256"], 160 << 20, 29)
            check_map_header(header, key, size, micro)


def publish_request(path, request):
    """Make complete JSON visible only at a previously absent output name."""
    payload = json.dumps(request, indent=2, ensure_ascii=False, allow_nan=False).encode()
    temp = ".variant-" + uuid.uuid4().hex + ".tmp"
    with directory(path.parent) as fd:
        stage = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=fd)
        try:
            with os.fdopen(stage, "wb") as f:
                f.write(payload)
                f.flush()
                os.fsync(f.fileno())
            os.link(temp, path.name, src_dir_fd=fd, dst_dir_fd=fd, follow_symlinks=False)
        finally:
            os.unlink(temp, dir_fd=fd)
    return hashlib.sha256(payload).hexdigest()
