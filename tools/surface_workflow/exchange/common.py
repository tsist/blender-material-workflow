"""Portable interchange contract. Safe to import without Blender or Surface Workflow."""
from hashlib import sha256
import json
import re
import struct
from pathlib import Path
import subprocess


SCHEMA = "surface.exchange.v1"
HOST = "5.3.0 02f0899d78e3"
PORTS = {"base_color": "Base Color", "roughness": "Roughness", "metallic": "Metallic",
         "ao": "AO", "normal": "Normal"}
NORMAL = dict(space="tangent", convention="OpenGL", xyz=["+X", "+Y", "+Z"],
              rgb="2*sample-1", basis="Blender MikkTSpace", strength=1.0,
              encoding="normalize before UNORM16", max_input_length_error=0.005,
              height="included_if_present_no_second_bump")
PROFILE = dict(model="Blender 5.3 default Principled BSDF", alpha="opaque", ior=1.5,
               ao="layer stack AO, separate, not lighting or multiplied into base color",
               geometry_units="m", normal_units="unit vector", others="unitless [0,1]",
               tile=1001, origin="bottom_left", png_first_row="top",
               projection="flat", extension="EXTEND", interpolation="Linear",
               margin_px=4, margin_type="EXTEND")


def check(ok, message):
    if not ok:
        raise ValueError(message)


def sha(file):
    h = sha256()
    with open(file, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def encode(obj):
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, allow_nan=False,
                      separators=(",", ":")).encode("utf8")


def save(path, obj):
    with open(path, "xb") as stream:
        stream.write(encode(obj))


def read(path, expected=None):
    def unique(pairs):
        data = dict(pairs)
        check(len(data) == len(pairs), "DUPLICATE_FIELD")
        return data
    with open(path, "rb") as f:
        data = f.read(8_388_609)
    check(len(data) <= 8_388_608, "JSON_LIMIT")
    if expected is not None:
        check(sha256(data).hexdigest() == expected, "SHA_MISMATCH " + Path(path).name)
    return json.loads(data.decode("utf-8-sig"), object_pairs_hook=unique)


def native(tool, *args):
    p = subprocess.run([str(tool), *map(str, args)], capture_output=True, timeout=90)
    check(p.returncode == 0, "RUST " + p.stderr.decode("utf8", "replace").strip())
    return json.loads(p.stdout)


def spec(key):
    return dict(path=key + ".png", role=key, format="PNG", bits=16,
                components="RGB" if key in ("base_color", "normal", "sheen_tint") else "Y",
                space="sRGB" if key in ("base_color", "sheen_tint") else "Non-Color")


def local(root, name):
    file = root / name
    check(not file.is_symlink() and file.resolve() == file and file.is_file(), "MISSING_OR_UNSAFE " + name)
    return file


def required_sha(value):
    check(isinstance(value, str) and re.fullmatch("[0-9a-f]{64}", value), "EXPECTED_SHA256_REQUIRED")
    return value


def verified(path, digest, core=None):
    path = Path(path).absolute()
    root = path.parent
    d = read(local(root, "manifest.json"), required_sha(digest))
    check(path.name == "manifest.json" and d["schema"] == SCHEMA and d["host"] == HOST,
          "WRONG_VERSION")
    check(d["profile"] == PROFILE and d["slot"] == 0, "UNSUPPORTED_PROFILE")
    n = d["resolution"]
    check(type(n) is int and 64 <= n <= 2048, "BAD_RESOLUTION")
    maps = d["maps"]
    # Original v1 manifests always included a separate AO output. Only an explicit
    # author channel list permits its absence, never a missing file.
    channels = d["source"].get("channels")
    if channels is None:
        check(set(maps) in [set(PORTS), set(PORTS) - {"normal"}], "BAD_ROLES")
    else:
        check(type(d["source"].get("face_gate")) is bool, "BAD_FACE_GATE")
        check(set(PORTS) - {"ao", "normal"} <= set(maps) <= set(PORTS)
              and channels == sorted(maps), "BAD_ROLES")
    check(d["normal"] == (dict(NORMAL, uv=d["uv"]) if "normal" in maps else None), "NORMAL_BASIS")
    check(d["geometry"]["path"] == "geometry.json", "GEOMETRY_PATH")
    geo = local(root, "geometry.json")
    g = read(geo, required_sha(d["geometry"]["sha256"]))
    check(g["uv_name"] == d["uv"] and g["object"] == d["object"], "UV_OR_OBJECT_MISMATCH")
    check(0 < len(g["triangles"]) <= 8192 and len(g["uv"]) <= 24576 and
          all(0 <= x <= 1 for pair in g["uv"] for x in pair), "UDIM_OR_MESH_LIMIT")
    for i, j, k in g["triangles"]:
        a, b, c = (g["uv"][x] for x in (i, j, k))
        check((b[0]-a[0])*(c[1]-a[1]) - (b[1]-a[1])*(c[0]-a[0]) > 1e-12,
              "MIRRORED_OR_DEGENERATE_UV")
    if core:
        check(native(core, "chart", geo) == d["geometry"]["chart"], "CHART_CHANGED")
    for key, desc in maps.items():
        check(all(desc[k] == v for k, v in spec(key).items()), "CHANNEL_CONTRACT " + key)
        f = local(root, key + ".png")
        check(f.stat().st_size == desc["bytes"] <= 32*1024*1024 and sha(f) == desc["sha256"],
              "MAP_SHA " + key)
        with f.open("rb") as stream:
            head = stream.read(26)
        check(head == b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR" +
              struct.pack(">IIBB", n, n, 16, 2 if desc["components"] == "RGB" else 0),
              "PNG_FORMAT " + key)
        if key == "normal":
            check(len(desc["direction_marks"]) == 4, "NORMAL_MARKS_REQUIRED")
        if core:
            native(core, "verify", key, n, f, desc["scanline_sha256"])
    return d, g
