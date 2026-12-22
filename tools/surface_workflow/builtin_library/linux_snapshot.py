# SPDX-License-Identifier: GPL-3.0-or-later
"""Once verified, the local material is consumed from a private, bounded snapshot."""
from contextlib import contextmanager
import hashlib
import os
from pathlib import Path
import stat
from tempfile import TemporaryDirectory

# Limit private staging disk use, independent of the content-pack manifest.
MAX_BYTES = 2 * 1024**3


def _open_regular(path):
    if path.anchor != "/" or ".." in path.parts or len(path.parts) < 2:
        raise ValueError("内容文件须使用本地绝对路径")
    directories = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC
    parent = os.open("/", directories)
    try:
        for component in path.parts[1:-1]:
            child = os.open(component, directories, dir_fd=parent)
            os.close(parent)
            parent = child
        fd = os.open(path.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC,
                     dir_fd=parent)
    finally:
        os.close(parent)
    return os.fdopen(fd, "rb")


@contextmanager
def checked_source(path, limit, name, expected=None):
    """Capture just one regular file. No consumer opens the mutable original path."""
    with TemporaryDirectory(prefix="surface-library-") as folder:
        snapshot = Path(folder) / name
        digest = hashlib.sha256() if expected is not None else None
        with _open_regular(path) as src:
            before = os.fstat(src.fileno())
            if not stat.S_ISREG(before.st_mode) or not 0 < before.st_size <= limit:
                raise ValueError("内容文件须为普通文件且不得超过大小上限")
            remaining = before.st_size
            with snapshot.open("xb") as output:
                while remaining:
                    block = src.read(min(1 << 20, remaining))
                    if not block:
                        raise ValueError("读取期间内容文件已变化")
                    output.write(block)
                    if digest is not None:
                        digest.update(block)
                    remaining -= len(block)
                after = os.fstat(src.fileno())
                if (src.read(1) or (before.st_size, before.st_mtime_ns, before.st_ctime_ns) !=
                        (after.st_size, after.st_mtime_ns, after.st_ctime_ns)):
                    raise ValueError("读取期间内容文件已变化")
                if digest is not None and digest.hexdigest() != expected:
                    raise ValueError("材质文件已变化，请核对内容包")
        snapshot.chmod(0o400)
        yield snapshot


def verified_blend(path, expected):
    return checked_source(path, MAX_BYTES, "material.blend", expected)


def catalog_index(path):
    return checked_source(path, 8 << 20, "index.json")


def thumbnail(path, remaining):
    if path.suffix.lower() not in {".png", ".jpg", ".jpeg"}:
        raise ValueError("不支持的缩略图格式")
    return checked_source(path, min(8 << 20, remaining), "preview" + path.suffix.lower())
