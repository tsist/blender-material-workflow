"""Surface B2 lineage. No bpy imports, registration or global mutable state."""
import hashlib
import json
import subprocess
from pathlib import Path


SCHEMA = "surface.lineage.v1"


def _unique(pairs):
    out = {}
    for k, value in pairs:
        if k in out:
            raise ValueError(f"duplicate JSON key: {k}")
        out[k] = value
    return out


def decode(data):
    return json.loads(data, object_pairs_hook=_unique,
                      parse_constant=lambda x: (_ for _ in ()).throw(ValueError(x)))


def encode(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                      allow_nan=False).encode("utf8")


def run(executable, request):
    """Test bridge. The binary path is trusted caller configuration, never recipe data."""
    exe = Path(executable)
    if not exe.is_absolute() or not exe.is_file():
        raise ValueError("expected absolute lineage-probe path")
    proc = subprocess.run([str(exe)], input=encode(request), capture_output=True, timeout=90,
                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if proc.returncode:
        raise ValueError(proc.stderr.decode("utf8", "replace")[:1024])
    return decode(proc.stdout)


def require_ready(response):
    if response.get("state") != "ready":
        raise ValueError(response.get("issues", "invalid response"))
    return response


def apply_request(current, *, edits=(), upgrades=None):
    """Wrap complete local state and its previously observed digest for Rust."""
    return dict(schema=SCHEMA, op="apply", record=current["record"],
                expected_sha256=current["record_sha256"], edits=list(edits), upgrades=upgrades or {})


def snapshot(execute, definition):
    return require_ready(execute(dict(schema=SCHEMA, op="snapshot", definition=definition)))["snapshot"]


def _receipt(data, snap):
    d = snap["definition"]
    return dict(kind=d["kind"], id=d["id"], revision=d["revision"],
                sha256=snap["sha256"], file_sha256=hashlib.sha256(data).hexdigest())


def candidate_bytes(execute, definition):
    """Return immutable working-package bytes + external identity. No files are written."""
    snap = snapshot(execute, definition)
    data = encode({"schema": "surface.lineage.candidate.v1", "snapshot": snap})
    return data, _receipt(data, snap)


def resolve_candidate(execute, candidates, expected):
    """Require one unique source by definition ID, kind and revision, plus both hashes.

    candidates is an iterable of bytes supplied by the caller, not paths from JSON.
    expected comes from a trusted receipt frozen separately from the candidate.
    """
    selected = []
    for data in candidates:
        if not isinstance(data, bytes) or len(data) > 16 * 1024 * 1024:
            raise ValueError("invalid candidate")
        doc = decode(data)
        if set(doc) != {"schema", "snapshot"} or doc["schema"] != "surface.lineage.candidate.v1":
            raise ValueError("unknown candidate format")
        snap = doc["snapshot"]
        identity = _receipt(data, snap)
        if all(identity[k] == expected[k] for k in ("kind", "id", "revision")):
            selected.append((identity, snap))
    if len(selected) != 1:
        raise ValueError("source identity missing or ambiguous")
    actual, snap = selected[0]
    if actual != expected or snapshot(execute, snap["definition"]) != snap:
        raise ValueError("source content changed")
    return snap
