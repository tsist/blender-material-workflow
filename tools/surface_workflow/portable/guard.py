"""Pure Python framing for local, separately pinned materials. Never follow an embedded path."""
from hashlib import sha256
import json
from pathlib import Path
import re
import struct
import zlib
from collections import Counter

TRACE = "surface_catalog_instance_v1"
COPY = "surface_portable_local_v1"
LAYERS = "surface_layers_edit"
STUDIO = "surface_studio_edit"
STATE = "surface_layers_state"
AUTHOR = "surface_studio_sha256"
POLICY = dict(use="local-technical-trial-only", license="unconfirmed",
              redistribute=False, publish_allowed=False)
HOST = "5.3.0 02f0899d78e3"
SCHEMA = "surface.portable.v1"


def need(condition, message):
    if not condition:
        raise ValueError(message)


def encode(obj):
    return json.dumps(obj, allow_nan=False, sort_keys=True, ensure_ascii=False,
                      separators=(",", ":")).encode()


def digest(obj):
    return sha256(obj if isinstance(obj, bytes) else encode(obj)).hexdigest()


def decode(raw):
    def unique(pairs):
        d = dict(pairs)
        need(len(d) == len(pairs), "DUPLICATE_JSON_KEY")
        return d
    obj = json.loads(raw, object_pairs_hook=unique)
    encode(obj)
    return obj


def hashed(value):
    need(isinstance(value, str) and re.fullmatch("[a-f0-9]{64}", value), "EXPECTED_SHA256")
    return value


def file_hash(path):
    with Path(path).open("rb") as f:
        import hashlib
        return hashlib.file_digest(f, "sha256").hexdigest()


def keys(value, fields):
    need(isinstance(value, dict) and set(value) == set(fields.split()), "UNSUPPORTED_FIELDS")


def safe(obj):
    """Only slash-free strings are valid in this profile. Blender image paths are checked separately."""
    if isinstance(obj, str):
        need(not any(c in obj for c in ("/", "\\", "\0")) and
             not re.search(r"(?i)file:|%2f|%5c|%userprofile%|\$home|[a-z]:[.\\/~]", obj),
             "LOCAL_PATH_IN_METADATA")
    elif isinstance(obj, dict):
        for key, value in obj.items():
            safe(key)
            safe(value)
    elif isinstance(obj, list):
        for value in obj:
            safe(value)


def relative(path):
    path = path.replace("\\", "/") if path.startswith("//") else path
    need(re.fullmatch(r"//layers/[0-9a-f]{32}/source\.png", path), "INVALID_PACKED_PATH")
    return path


def storage(path):
    """Read-only Blender 5.3 large-header check. Even bytes past NUL do not get a free pass."""
    need(path.stat().st_size <= 8 << 20, "BLEND_LIMIT")
    raw = path.read_bytes()
    need(raw.startswith(b"BLENDER17-01v0503"), "UNSUPPORTED_STORAGE")
    need(not re.search(rb"(?i)[a-z]:[\\/]|file:[\\/]|\\\\[a-z0-9_.-]+\\|[a-z]\0:\0[\\/]\0"
                       rb"|/(?:users|home|tmp|var|mnt)/|\\(?:users|jobs|extract)\\", raw),
         "LOCAL_PATH_IN_BLEND")
    offset, tags = 17, Counter()
    header = struct.Struct("<4sIQQQ")
    while offset < len(raw):
        need(offset+header.size <= len(raw), "BAD_BLOCK")
        code, _, _, size, _ = header.unpack_from(raw, offset)
        offset += header.size + size
        if code != b"DATA":
            tags[code] += 1
        if code == b"ENDB":
            need(size == 0 and offset == len(raw), "BLEND_TRAILER")
    need(offset == len(raw) and tags == Counter([b"GLOB", b"MA\0\0", b"IM\0\0", b"NT\0\0",
         b"TX\0\0", b"TX\0\0", b"DNA1", b"ENDB"]), "EXTRA_BLEND_BLOCKS")
    return {k.rstrip(b"\0").decode():v for k,v in tags.items()}


def trace_check(trace, pins):
    safe(trace)
    keys(trace, "schema definition instance target slot link receipt_sha256 placement_sha256 parent")
    need(trace["schema"] == "surface.catalog.instance.v1" and trace["link"] == "DATA"
         and type(trace["slot"]) is int and trace["slot"] == 0 and trace["target"] == pins["object"],
         "WRONG_ASSIGNMENT")
    d = trace["definition"]
    keys(d, "route id sha256 source use redistribute revision")
    need(d["redistribute"] is False and d["use"] == POLICY["use"], "DISTRIBUTION_DENIED")
    route = pins["route"]
    need(route in ("bundle", "native") and d["route"] == route and
         d["id"] == {"bundle": "workshop.blue-grip", "native": "workshop.case-blue"}[route]
         and type(d["revision"]) is int and d["revision"] == 1 and
         hashed(d["sha256"]) == pins["definition_sha256"], "WRONG_DEFINITION")
    if route == "native":
        hashed(trace["placement_sha256"])
    else:
        need(trace["placement_sha256"] is None, "UNEXPECTED_PLACEMENT")
    for value in (trace["parent"], trace["instance"]):
        need(isinstance(value, str) and re.fullmatch("[0-9a-f]{32}", value), "REVISED_INSTANCE_REQUIRED")
    need(trace["parent"] != trace["instance"], "DUPLICATE_INSTANCE")
    hashed(trace["receipt_sha256"])
    source = d["source"]
    keys(source, "head_sha256 candidate_sha256 generation branch request receipt_sha256 review_sha256")
    need(source["branch"] == "cabinet" and source["request"] == "compose" and
         type(source["generation"]) is int and source["generation"] >= 1, "UNSUPPORTED_SOURCE")
    for field in ("head_sha256", "candidate_sha256", "receipt_sha256", "review_sha256"):
        hashed(source[field])
    need(digest(trace) == pins["trace_sha256"], "WRONG_PROVENANCE")


def png(data, *, old=False):
    """Reject even unknown ancillary chunks. Never decode or pass on untrusted text from an input."""
    need(len(data) <= 16 << 20 and data[:8] == b"\x89PNG\r\n\x1a\n", "BAD_PNG")
    pos, tags, metadata = 8, [], []
    while pos < len(data):
        n = int.from_bytes(data[pos:pos+4], "big")
        tag, payload = data[pos+4:pos+8], data[pos+8:pos+8+n]
        pos += n+12
        need(pos <= len(data) and zlib.crc32(tag+payload) == int.from_bytes(data[pos-4:pos], "big"),
             "BAD_PNG_CRC")
        if tag in (b"tEXt", b"zTXt", b"iTXt", b"eXIf", b"iCCP"):
            keyword = payload.partition(b"\0")[0] if tag in (b"tEXt", b"iTXt", b"zTXt") else b""
            metadata.append("File" if keyword.lower() in (b"file",b"filename") else tag.decode())
        elif tag in (b"cICP", b"oFFs"):
            need(n == (4 if tag == b"cICP" else 9), "BAD_PNG_ANCILLARY")
        elif tag in (b"gAMA", b"sRGB", b"pHYs", b"cHRM", b"sBIT"):
            need(n == {b"gAMA":4, b"sRGB":1, b"pHYs":9, b"cHRM":32, b"sBIT":3}[tag],
                 "BAD_PNG_ANCILLARY")
        else:
            need(tag in (b"IHDR", b"IDAT", b"IEND"), "UNKNOWN_PNG_CHUNK")
        tags.append(tag.decode())
        if tag == b"IEND":
            need(pos == len(data) and n == 0 and tags[0] == "IHDR" and "IDAT" in tags, "PNG_TRAILING_DATA")
            need(old or "File" not in metadata, "PNG_PATH_DENIED")
            need(old or not metadata, "PNG_METADATA_DENIED")
            return dict(chunks=sorted(set(tags)), metadata=metadata)
    raise ValueError("BAD_PNG_END")
