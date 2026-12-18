"""Offline input boundary for surface.assembly.v1. Standard library only."""
from array import array
from base64 import b64decode
from hashlib import sha256
import json
from pathlib import Path
import re
import stat
import struct
import zlib


HOST = "5.3.0 02f0899d78e3"
REQUIRED = {"base_color", "roughness", "metallic"}
SHEEN = {"sheen_weight", "sheen_roughness", "sheen_tint"}
COLOR = {"base_color", "sheen_tint"}
OPTIONAL = {"normal", "ao", "ior", "coat_weight", "coat_roughness", "height"} | SHEEN
# Exhaustive RGB16 ramp, factory Linear Rec.709 on this exact HOST. Only
# code 65535 crosses 1. Require independent proof for every such sample.
SRGB_WHITE = 1.0000240802764893


def check(condition, message):
    if not condition:
        raise ValueError(message)


def white_endpoint(image, rgba, images):
    """Verify the actual encoded endpoints without changing the packed image."""
    rgb = rgba.reshape(-1, 4)[:, :3]
    over = rgb > 1
    if not over.any():
        return 0
    check(image.is_float and image.colorspace_settings.name == "sRGB"
          and image.packed_file and image.packed_file.data[:8] == b"\x89PNG\r\n\x1a\n"
          and image.packed_file.data[24] == 16 and (rgb[over] == SRGB_WHITE).all(),
          "UNVERIFIED_SRGB_ENDPOINT")
    witness = image.copy()
    try:
        witness.colorspace_settings.name = "Non-Color"
        raw = rgba.copy()
        witness.pixels.foreach_get(raw.reshape(-1))
        check((raw.reshape(-1, 4)[:, :3][over] == 1).all(), "NOT_FULL_SCALE")
    finally:
        images.remove(witness, do_unlink=False)
    return int(over.sum())


def sha(path):
    h = sha256()
    with path.open("rb") as src:
        for data in iter(lambda: src.read(1 << 20), b""):
            h.update(data)
    return h.hexdigest()


def digest(s):
    check(isinstance(s, str) and re.fullmatch("[0-9a-f]{64}", s), "INVALID_SHA256")
    return s


def compare_bevel(a, b):
    """Only derived UV on unselected beveled parts. All stored UV use exact hashes."""
    check(a.keys() == b.keys(), "BEVEL_OBJECTS")
    maxima = {}
    for name, layers in a.items():
        check(layers.keys() == b[name].keys(), "BEVEL_LAYERS")
        maxima[name] = {}
        for layer, encoded in layers.items():
            values = array("i", b64decode(encoded, validate=True))
            cold = array("i", b64decode(b[name][layer], validate=True))
            check(len(values) == len(cold), "BEVEL_SIZE")
            ulps = max((abs(x-y) for x, y in zip(values, cold)), default=0)
            check(ulps <= 1, "BEVEL_UV_DRIFT")
            maxima[name][layer] = ulps
    return maxima


def unique(pairs):
    obj = dict(pairs)
    check(len(obj) == len(pairs), "DUPLICATE_FIELD")
    return obj


def save(path, value):
    with path.open("x", encoding="utf8") as out:
        json.dump(value, out, ensure_ascii=False, sort_keys=True, allow_nan=False, indent=2)


def fields(obj, keys):
    check(type(obj) is dict and set(obj) == set(keys.split()), "UNEXPECTED_FIELDS " + keys)


def local(path, *, folder=False):
    """Only regular local files, with no aliases through directory junctions or links."""
    check(path.is_absolute() and ".." not in path.parts and not path.drive.startswith("\\")
          and all(":" not in p and not p.endswith((" ", ".")) for p in path.parts[1:]),
          "LOCAL_ABSOLUTE_PATH_REQUIRED")
    try:
        for item in [*reversed(path.parents), path]:
            meta = item.lstat()
            check(not stat.S_ISLNK(meta.st_mode)
                  and not getattr(meta, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT,
                  "UNSAFE_LINK")
        check(path.resolve(strict=True) == path, "UNSAFE_ALIAS")
        if folder:
            check(stat.S_ISDIR(meta.st_mode), "INVALID_DIRECTORY")
        else:
            check(stat.S_ISREG(meta.st_mode) and meta.st_nlink == 1, "UNSAFE_FILE_OR_HARDLINK")
    except OSError as exc:
        raise ValueError("MISSING_OR_INACCESSIBLE " + path.name) from exc
    return path


def png(data, role, n):
    # A bounded PNG profile. Do not pass arbitrary metadata, animation, ICC,
    # embedded text, trailing bytes or a damaged compressed stream to Blender.
    rgb = role in COLOR or role == "normal"
    check(data.startswith(b"\x89PNG\r\n\x1a\n"), "PNG_MAGIC")
    cursor = 8
    seen = set()
    length = n * (1 + n * (6 if rgb else 2))
    pixels = zlib.decompressobj()
    total = 0
    while cursor + 12 <= len(data):
        size, kind = struct.unpack_from(">I4s", data, cursor)
        start = cursor + 8
        end = start + size
        check(end + 4 <= len(data) and zlib.crc32(data[start-4:end]) ==
              struct.unpack_from(">I", data, end)[0], "PNG_CRC")
        body = data[start:end]
        cursor = end + 4
        if not seen:
            check(kind == b"IHDR" and body == struct.pack(">IIBBBBB", n, n, 16, 2 if rgb else 0,
                  0, 0, 0), "PNG_FORMAT " + role)
        elif kind == b"IDAT":
            try:
                scan = pixels.decompress(body, length - total + 1)
                row = length // n
                check(all(b <= 4 for b in scan[(-total) % row::row]), "PNG_FILTER")
                total += len(scan)
            except zlib.error as exc:
                raise ValueError("PNG_COMPRESSION") from exc
            check(total <= length and not pixels.unused_data, "PNG_SCANLINES")
        elif kind == b"IEND":
            check(not size and cursor == len(data) and pixels.eof and total == length, "PNG_END")
            check(role != "sheen_tint" or b"sRGB" in seen, "SHEEN_SRGB_REQUIRED")
            return
        else:
            check(kind not in seen and b"IDAT" not in seen, "PNG_ORDER")
            if kind == b"pHYs":
                check(size == 9 and body[8] in (0, 1), "PNG_PHYS")
            elif kind == b"sRGB":
                check(role in COLOR and size == 1 and body[0] <= 3, "PNG_COLORSPACE")
            elif kind == b"gAMA":
                check(body == struct.pack(">I", 45455 if role in COLOR else 100000),
                      "PNG_COLORSPACE")
            elif kind == b"cHRM":
                check(role in COLOR and body == struct.pack(">8I", 31270, 32900, 64000,
                      33000, 30000, 60000, 15000, 6000), "PNG_COLORSPACE")
            else:
                raise ValueError("UNSUPPORTED_PNG_CHUNK")
        seen.add(kind)
    raise ValueError("PNG_TRUNCATED")


def validate(d, white_sha):
    fields(d, "schema host white_sha256 author_sha256 targets")
    check(d["schema"] == "surface.assembly.v1" and d["host"] == HOST, "SCHEMA_OR_HOST")
    check(digest(d["white_sha256"]) == white_sha, "MANIFEST_WHITE_SHA")
    digest(d["author_sha256"])
    check(type(d["targets"]) is list and 1 <= len(d["targets"]) <= 64, "TARGET_COUNT")
    slots, files = set(), set()
    for index, t in enumerate(d["targets"]):
        fields(t, "object slot uv resolution maps")
        for name in (t["object"], t["uv"]):
            check(isinstance(name, str) and name.strip() and len(name.encode()) <= 255
                  and not re.search(r"[\\/:<>\x00-\x1f]", name), "UNSAFE_IDENTIFIER")
        check(type(t["slot"]) is int and t["slot"] >= 0, "INVALID_SLOT")
        key = (t["object"], t["slot"])
        check(key not in slots, "DUPLICATE_SLOT")
        slots.add(key)
        check(type(t["resolution"]) is int and 64 <= t["resolution"] <= 2048, "RESOLUTION")
        maps = t["maps"]
        check(type(maps) is dict and REQUIRED <= set(maps) <= REQUIRED | OPTIONAL, "MAP_ROLES")
        # A changed or wired sheen input exports the entire lobe. Old packages
        # without it retain the original path and optional-role contract.
        check(not SHEEN.intersection(maps) or SHEEN <= set(maps), "INCOMPLETE_SHEEN")
        check("height" not in maps or "normal" in maps, "MISSING_PRE_BUMP_NORMAL")
        for role, desc in maps.items():
            if "height" in maps and role in ("height","normal"):
                fields(desc, "path sha256 resolution " + ("stage" if role=="normal" else "zero metres_per_unit"))
                check(type(desc["resolution"]) is int and 64 <= desc["resolution"] <= 2048
                      and desc["path"] == f"t{index:03}_{role}.png", "BUMP_GRID_OR_ROLE")
                if role == "normal":
                    check(desc["stage"] == "pre_bump", "PRE_BUMP_NORMAL_REQUIRED")
                else:
                    check(type(desc["zero"]) in (int,float) and 0 <= desc["zero"] <= 1
                          and type(desc["metres_per_unit"]) in (int,float)
                          and 9.9999999e-9 <= desc["metres_per_unit"] <= 1, "BUMP_RANGE")
            else:
                fields(desc, "path sha256")
            digest(desc["sha256"])
            name = desc["path"]
            if role in SHEEN:
                check(name == f"t{index:03}_{role}.png", "SHEEN_ROLE_PATH " + role)
            check(isinstance(name, str) and re.fullmatch(r"[A-Za-z0-9_-]{1,92}\.png", name)
                  and not re.fullmatch(r"(?i)(con|prn|aux|nul|com[0-9]|lpt[0-9])\.png", name),
                  "UNSAFE_MAP_PATH")
            check(name.lower() not in files, "DUPLICATE_MAP_PATH")
            files.add(name.lower())


def inputs(params, stage=None):
    fields(params, "white white_sha256 manifest expected_sha256")
    white_sha = digest(params["white_sha256"])
    manifest_sha = digest(params["expected_sha256"])
    check(all(isinstance(params[k], str) for k in ("white", "manifest")), "PATH_STRING")
    src = local(Path(params["manifest"]))
    check(src.name == "manifest.json" and src.stat().st_size <= 1 << 20, "MANIFEST_FILE")
    raw = src.read_bytes()
    check(sha256(raw).hexdigest() == manifest_sha, "MANIFEST_SHA")
    d = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=unique)
    validate(d, white_sha)
    white = local(Path(params["white"]))
    check(white.suffix.lower() == ".blend", "WHITE_FORMAT")
    if stage:
        stage.mkdir()
        with (stage / "white.blend").open("xb") as out, white.open("rb") as stream:
            for block in iter(lambda: stream.read(1 << 20), b""):
                out.write(block)
        white = stage / "white.blend"
    check(sha(white) == white_sha, "WHITE_SHA")
    for target in d["targets"]:
        for role, entry in target["maps"].items():
            file = local(src.parent / entry["path"])
            check(file.stat().st_size <= 32 << 20, "PNG_LIMIT")
            data = file.read_bytes()
            check(sha256(data).hexdigest() == entry["sha256"], "MAP_SHA " + file.name)
            if stage or role in SHEEN or "resolution" in entry:
                png(data, role, entry.get("resolution",target["resolution"]))
            if stage:
                with (stage / entry["path"]).open("xb") as out:
                    out.write(data)
    return d
