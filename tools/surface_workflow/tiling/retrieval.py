"""Pin the selected pack for the lifetime of the append and independent reopen."""
from contextlib import ExitStack
import os
from pathlib import Path
from stat import FILE_ATTRIBUTE_REPARSE_POINT
import uuid

from .. import builtin_library
from ..jobs import require, sha


def _direct(path):
    """A hard link to the production file is not an isolated candidate copy."""
    require(path.is_file() and path.stat().st_nlink == 1, "candidate requires an independent file")
    for node in (path, *path.parents):
        require(not (node.lstat().st_file_attributes & FILE_ATTRIBUTE_REPARSE_POINT),
                "candidate files and directories must not be links")


def candidate_root(value, source):
    # Never pass an empty string to builtin_library._root: it means default_root().
    require(type(value) is str and value.strip(), "expected candidate_root", "INVALID_REQUEST")
    base = builtin_library._root(value)
    require(base.is_dir() and base.parent != base and source.is_relative_to(base),
            "candidate source must be inside its pack")
    configured = os.environ.get("SURFACE_BUILTIN_LIBRARY")
    reserved = [Path(configured).resolve()] if configured else []
    if os.environ.get("BLENDER_USER_DATAFILES"):
        reserved.append(Path(os.environ["BLENDER_USER_DATAFILES"]).resolve()
                        / "surface_workflow/builtin_library")
    if os.environ.get("APPDATA"):
        reserved.append(Path(os.environ["APPDATA"]) / "Blender Foundation/Blender/5.3/datafiles"
                        / "surface_workflow/builtin_library")
    require(not any(base.is_relative_to(d) or source.is_relative_to(d) for d in reserved),
            "use a separate candidate pack, not the built-in library")
    _direct(base / "index.json")
    _direct(source)
    return base


def entry(root, source, stamp):
    rows = [a for a in builtin_library.list_assets(root)
            if root / a["file"] == source and a["sha256"] == stamp]
    require(len(rows) == 1, "need a unique matching content pack entry")
    return rows[0]


def append(job, obj):
    """Host-side lookup and append must use the same explicit root, even for colliding IDs."""
    token = job["token"]
    source, stamp = Path(token["source"]), token["expected"]
    candidate = "candidate_root" in job
    require(candidate == ("index_sha256" in job), "incomplete candidate pack")
    if candidate:
        root = candidate_root(job["candidate_root"], source)
        require(sha(root / "index.json") == job["index_sha256"], "candidate index changed", "CONFLICT")
    else:
        root = builtin_library.default_root()
    row = entry(root, source, stamp)
    mat = builtin_library.use_asset(row["id"], root=root, obj=obj, reuse=not candidate,
                                    expected_sha256=stamp)
    return row, mat


def execute(rt, p):
    from ..transfer.frozen import Frozen, check_hash, local
    with ExitStack() as stack:
        files = Frozen(stack)
        q = files.json(local(p["request"], ".json"), check_hash(p["expected_sha256"]))
        old = {"source", "expected_sha256"}
        require(set(q) in (old, old | {"candidate_root", "index_sha256"}),
                "expected source and expected_sha256, optionally both candidate_root and index_sha256",
                "INVALID_REQUEST")
        source = local(q["source"], ".blend")
        stamp = check_hash(q["expected_sha256"])
        binding = {}
        folder = rt.root / "receivers" / uuid.uuid4().hex
        require(folder.resolve() == folder, "indirect path")
        if "candidate_root" in q:
            base = candidate_root(q["candidate_root"], source)
            processes = rt.root / "processes"
            require(processes.resolve() == processes and not processes.is_relative_to(base)
                    and not folder.is_relative_to(base), "jobs must be outside the candidate pack")
            index = files.pin(base / "index.json", check_hash(q["index_sha256"]))
            selected = entry(base, source, stamp)
            binding = dict(candidate_root=str(base), index_sha256=index)
        files.pin(source, stamp)
        folder.mkdir(parents=True)
        proof = rt.host("tile-retrieve", source, stamp, folder=str(folder), **binding)
        fresh = folder / "receiver.blend"
        if binding:
            require(proof["asset"] == selected and Path(proof["file"]) == fresh,
                    "different candidate selected", "CONFLICT")
            proof.update(binding)
        proof["cold"] = rt.host("tile-check-receiver", fresh, files.pin(fresh, proof["sha256"]),
                                asset=proof["asset"])
        return dict(job=str(folder), result=proof, timings=rt.timings)
