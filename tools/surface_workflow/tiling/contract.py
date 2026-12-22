"""Size, channel and data conventions shared by production and clean reconstruction."""
import struct
import sys

from ..jobs import require

BASIC = {"base_color", "roughness", "metallic", "normal"}
EXTRA = {"ao", "height", "mask", "wear", "anisotropy", "coat_weight", "coat_roughness",
         "transmission", "subsurface", "anisotropic_rotation"}
PARAMS = {"anisotropy", "coat_weight", "coat_roughness", "transmission", "subsurface",
          "anisotropic_rotation", "ior", "normal_strength", "coat_ior", "coat_normal_strength",
          "subsurface_scale", "subsurface_radius"}
NORMALS = {"normal", "detail_normal", "coat_normal", "coat_normal_full"}
SPLIT = {"detail_normal", "displacement"}


def check(ok, why):
    require(ok, why, "INVALID_REQUEST")


def number(value, low, high):
    return type(value) in (int, float) and low <= value <= high


def dimensions(value):
    return (value, value) if type(value) is int else tuple(value)


def _vector(value, length, lo, hi):
    return type(value) is list and len(value) == length and all(number(x, lo, hi) for x in value)


def pixel_filter_width(studio, engine):
    """Resolve on each engine switch, including an EEVEE-first proof."""
    width = studio.get("filter_width", 1.15)
    return studio.get("eevee_filter_width", width) if engine == "BLENDER_EEVEE" else width


def _studio(s):
    check(type(s) is dict and not set(s) - {"rig", "yaw", "pitch", "focus", "samples", "device",
          "frame", "proof", "exposure", "close_span", "tilt", "floor", "spin","lights","world",
          "subdivision","paper","filter_width","eevee_filter_width","eevee_shadow_pool_mb","uv_smooth",
          "roll","proof_size","proof_samples"},
          "unexpected studio settings")
    for key, lo, hi in (("proof_size",128,2048), ("proof_samples",1,512)):
        if key in s:
            check(s.get("proof") is True and type(s[key]) is int and lo <= s[key] <= hi,
                  f"studio {key} requires proof and an integer in {lo}..{hi}")
    check(s.get("uv_smooth","NONE") in ("NONE","PRESERVE_BOUNDARIES","SMOOTH_ALL"),
          "studio uv_smooth must be NONE, PRESERVE_BOUNDARIES or SMOOTH_ALL")
    check(number(s.get("roll", 0), -180, 180), "studio roll")
    check(type(s.get("subdivision",2)) is int and 0 <= s.get("subdivision",2) <= 4,
          "studio subdivision must be 0..4 for materials without true displacement")
    for key in ("filter_width", "eevee_filter_width"):
        if key in s:
            check(number(s[key], .5, 2), f"studio {key} must be 0.5..2 pixels")
    if "eevee_shadow_pool_mb" in s:
        pool = s["eevee_shadow_pool_mb"]
        check(type(pool) is int and pool in (16,32,64,128,256,512,1024,1536,2048),
              "studio eevee_shadow_pool_mb must be a supported Blender 5.3 pool size")
    if "paper" in s:
        check(_vector(s["paper"],3,0,1) and s.get("floor") is not None, "studio paper needs RGB and floor")
    check(s.get("rig", "neutral") in ("neutral", "strip", "amber", "glaze"), "studio rig")
    check(number(s.get("tilt", 0), -180, 180) and number(s.get("spin", 0), -360, 360), "studio rotation")
    check(s.get("floor") is None or number(s["floor"], -2., -.90), "studio ground")
    if "world" in s:
        check(_vector(s["world"],3,0,4), "studio world radiance")
    if "lights" in s:
        lamps = s["lights"]
        check(type(lamps) is list and 1 <= len(lamps) <= 16, "studio lights")
        for row in lamps:
            check(type(row) is list and len(row)==5 and _vector(row[0],3,-100,100)
                  and sum(x*x for x in row[0])>1 and number(row[1],0,1e5)
                  and all(number(x,.001,100) for x in row[2:4]) and _vector(row[4],3,0,1),
                  "studio light requires [position, watts, width, height, linear RGB]")
    check(s.get("device", "AUTO") in ("AUTO", "CPU"), "studio device")
    check(type(s.get("proof", False)) is bool, "studio proof")
    check(number(s.get("yaw", 0), -360, 360) and number(s.get("pitch", 0), -85, 85), "studio orientation")
    check(number(s.get("frame", 2.23), 2.0, 4.0) and number(s.get("close_span", .74), .1, 2.0),
          "studio framing")
    check(number(s.get("exposure", 0), -3, 3), "studio exposure")
    check(_vector(s.get("focus", [0, 0]), 2, -.95, .95), "studio focus")
    samples = s.get("samples", 24)
    check(type(samples) is int and 1 <= samples <= 512, "studio samples")


def _relief(p, keys):
    if "relief" not in p:
        check(not keys & SPLIT, "displacement and detail_normal require relief")
        return
    r = p["relief"]
    check(isinstance(r, dict) and not set(r) - {"zero", "scale_m", "units_per_metre", "subdivision",
                                               "split_sigma_px", "method", "full_precision"}, "unexpected relief fields")
    check(r.get("full_precision", True) is True, "relief.full_precision must be true")
    check("height" in keys and number(r.get("zero"), 0, 1) and number(r.get("scale_m"), 1e-9, 1e3),
          "relief requires full height and physical displacement zero and scale_m")
    check(number(r.get("units_per_metre", 1.), 1e-5, 1e4), "invalid units_per_metre")
    level = r.get("subdivision", 5)
    check(type(level) is int and 1 <= level <= 6, "preview subdivision must be 1..6")
    check(r.get("method", "DISPLACEMENT") in ("DISPLACEMENT", "BOTH"), "invalid displacement method")
    if "split_sigma_px" in r:
        check(not keys & SPLIT and number(r["split_sigma_px"], .25, 24),
              "automatic split requires sigma .25..24 pixels and no existing split maps")
        check(all(r[k] == p["height"][k] for k in ("zero", "scale_m")), "split must preserve height units")
    else:
        check(keys >= SPLIT and p["mode"] == "maps", "supply displacement + detail_normal or split_sigma_px")


def _micro(p, keys):
    check(("micro" in p) == ("microheight" in keys), "micro and microheight must be supplied together")
    if "micro" not in p:
        return
    check(p["mode"] == "maps" and "relief" in p and "roughness" in keys and
          "turn_radius" not in p.get("end_projection", {}), "micro requires maps with relief and roughness, no turned ends")
    m = p["micro"]
    check(type(m) is dict and set(m) == {"resolution", "repeat", "depth_m", "coat_depth_m",
          "roughness", "minimum"}, "expected all six micro fields")
    size = m["resolution"]
    check(type(size) is list and len(size) == 2 and all(type(x) is int and 64 <= x <= 4096 for x in size),
          "micro.resolution requires [width,height], each 64..4096")
    check(type(m["repeat"]) is int and 1 <= m["repeat"] <= 64, "micro.repeat requires an integer 1..64")
    check(number(m["depth_m"], 1e-9, 1e3), "invalid micro.depth_m")
    coat = m["coat_depth_m"]
    check(number(coat, 0, 0) or number(coat, 1e-9, 1e3), "invalid micro.coat_depth_m")
    check(not coat or "coat_normal" in keys or "coat_normal_strength" in p["params"],
          "micro.coat_depth_m requires a coat normal path")
    edges = m["roughness"]
    check(_vector(edges, 2, 0, 1) and edges[0] < edges[1] and
          struct.pack("f", edges[0]) != struct.pack("f", edges[1]),
          "micro.roughness needs distinct increasing float thresholds in [0,1]")
    check(number(m["minimum"], 0, 1), "invalid micro.minimum")


def map_dimensions(key, size, micro=None):
    if key == "microheight":
        check(micro is not None, "missing micro settings")
        return tuple(micro["resolution"])
    return dimensions(size)


def validate(data):
    p = dict(data)
    mode = p.get("mode")
    check(p.get("schema") == "surface.tile.v1" and mode in ("material", "projection", "maps", "verify"),
          "expected surface.tile.v1 and material/projection/maps/verify")
    fields = {"schema","mode","preview","engines"}
    if "studio" in p:
        _studio(p["studio"])
        fields.add("studio")
    preview = p.setdefault("preview", 512)
    engines = p.setdefault("engines", ["CYCLES"])
    check(type(preview) is int and (preview == 0 or 128 <= preview <= 2048), "preview 0 or 128..2048")
    check(type(engines) is list and 1 <= len(engines) <= 2 and len(set(engines)) == len(engines)
          and set(engines) <= {"CYCLES","BLENDER_EEVEE"}, "invalid engines")
    if mode == "verify":
        check(set(p) == fields | {"manifest","expected_sha256"}, "verify fields")
        return p
    fields |= {"name","resolution","size_m","params","height","relief","mapping","end_projection","tangent"}
    if "end_projection" in p:
        e = p["end_projection"]
        fields_end = {"scale","centre","start","end"}
        check(type(e) is dict and fields_end <= set(e) <= fields_end | {"bottom_centre","height_priority","turn_radius","turn_sampling","turn_frame","corner_bias","normal_core"} and
              _vector(e["scale"],2,.001,64) and _vector(e["centre"],2,-64,64)
              and ("bottom_centre" not in e or _vector(e["bottom_centre"],2,-64,64))
              and ("height_priority" not in e or ("relief" in p and number(e["height_priority"],0,.9)))
              and ("corner_bias" not in e or ("turn_radius" not in e and number(e["corner_bias"],0,1)))
              and ("turn_sampling" not in e or ("turn_radius" in e and e["turn_sampling"] in ("SINGLE","DUAL")))
              and ("turn_frame" not in e or ("turn_radius" in e and e["turn_frame"] in ("SURFACE","TOOL")))
              and ("turn_radius" not in e or (number(e["turn_radius"],.0005,.15) and
                   p.get("tangent") == "RADIAL_Z" and "relief" not in p))
              and number(e["start"],0,1) and number(e["end"],0,1)
              and e["end"]-e["start"] >= .001, "invalid end projection")
    if "mapping" in p:
        m = p["mapping"]
        check(isinstance(m, dict) and set(m) == {"scale", "offset"} and
              _vector(m["scale"], 2, .001, 1024) and _vector(m["offset"], 2, -1024, 1024), "mapping")
    name = p["name"]
    check(isinstance(name, str) and 0 < len(name.encode()) <= 63 and name.strip() == name and
          all(ord(c) >= 32 for c in name), "invalid material name")
    resolution = p["resolution"]
    if mode == "maps" and type(resolution) is list:
        check(len(resolution) == 2 and all(type(v) is int and 64 <= v <= 8192 for v in resolution)
              and resolution[0]*resolution[1] <= 8192*4096, "map dimensions exceed 32 Mi texels")
    else:
        check(type(resolution) is int and 64 <= resolution <= 4096, "resolution 64..4096")
    size = p["size_m"]
    check(type(size) is list and len(size) == 2 and all(number(x, 1e-5, 1e4) for x in size), "size_m")
    if mode == "maps":
        fields.update(("maps", "micro"))
        check(type(p["maps"]) is dict, "maps dictionary")
        keys = set(p["maps"])
    else:
        fields |= {"source","expected_sha256","uv","samples","margin","channels","signals"}
        fields |= {"material"} if mode == "material" else {"high","ray_distance","cage_extrusion"}
        p.setdefault("uv", "UVMap")
        p.setdefault("margin", 0)
        p.setdefault("samples", 16)
        p.setdefault("channels", sorted(BASIC))
        check(type(p["channels"]) is list and len(set(p["channels"])) == len(p["channels"]), "channels")
        keys = set(p["channels"])
    allowed = BASIC | EXTRA | (SPLIT | {"coat_normal","coat_normal_full","microheight"} if mode == "maps" else set())
    check(keys >= BASIC and keys <= allowed, "need base_color, roughness, metallic, normal; check extras")
    if "height" in keys:
        h = p.get("height")
        check(isinstance(h, dict) and set(h) == {"zero", "scale_m"} and number(h["zero"],0,1)
              and number(h["scale_m"],1e-9,1e3), "height needs zero [0,1] and positive scale_m")
    else:
        check("height" not in p, "height metadata without height map")
    _relief(p, keys)
    if "coat_normal_full" in keys:
        check("coat_normal" in keys and "relief" in p and keys >= SPLIT,
              "coat_normal_full requires a coating residual and its explicit displacement split")
    if "turn_radius" in p.get("end_projection", {}):
        check("anisotropy" in keys, "turned end needs a mapped anisotropy signal")
    check("relief" not in p or "subdivision" not in p.get("studio",{}),
          "set subdivision in relief only when using displacement")
    params = p.setdefault("params", {})
    check(isinstance(params, dict) and set(params) <= PARAMS and not set(params) & keys, "unknown or duplicate parameter")
    if "tangent" in p:
        check(p["tangent"] in ("UV_MAP","RADIAL_Z")
              and ("anisotropy" in keys or params.get("anisotropy",0)),
              "tangent requires anisotropy and UV_MAP or RADIAL_Z")
    for key, value in params.items():
        if key == "subsurface_radius":
            check(_vector(value, 3, .0001, 100), "invalid subsurface_radius")
            continue
        lo, hi = {"ior":(1,4), "coat_ior":(1,4), "normal_strength":(0,10),
                  "coat_normal_strength":(0,10), "subsurface_scale":(1e-9,100)}.get(key, (0,1))
        check(number(value, lo, hi), "invalid " + key)
    _micro(p, keys)
    if "normal_core" in p.get("end_projection", {}):
        core = p["end_projection"]["normal_core"]
        check(mode == "maps" and "relief" in p
              and ("coat_normal" not in keys or "coat_normal_full" in keys)
              and _vector(core, 2, 0., .15) and core[1] - core[0] >= .001
              and params.get("normal_strength", 1.) <= 1. and params.get("coat_normal_strength", 1.) <= 1.,
              "normal_core needs ordered radii, displaced maps, a matching full direction "
              "for each residual and strengths up to one")
    check(not set(p) - fields, "unexpected tile fields: " + str(sorted(set(p)-fields)))
    return p


def validate_maps(maps, size, files, micro=None):
    if sys.platform == "linux":
        # Metadata only: this does not implement a write-denying transaction lock.
        from .posix_variant import local, directory, checked_at
        for key, row in maps.items():
            check(isinstance(row, dict) and set(row) == {"path","sha256"}, "map requires path and sha256")
            path = local(row["path"], ".png")
            with directory(path.parent) as fd:
                header = checked_at(fd, path.name, row["sha256"], 160 << 20, 29)
            files.pin(path, row["sha256"])
            check_map_header(header, key, size, micro)
        return
    from ..transfer.frozen import local, check_hash
    for key, row in maps.items():
        check(isinstance(row, dict) and set(row) == {"path","sha256"}, "map requires path and sha256")
        path = local(row["path"], ".png")
        check(path.is_file() and path.stat().st_size <= 160 << 20, "missing or oversized PNG")
        files.pin(path, check_hash(row["sha256"]))
        with path.open("rb") as f:
            raw = f.read(29)
        check_map_header(raw, key, size, micro)


def check_map_header(raw, key, size, micro):
    check(len(raw) == 29 and raw[:16] == b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR" and
          struct.unpack(">II",raw[16:24]) == map_dimensions(key, size, micro) and raw[24] in (8,16)
          and raw[25] in ((2,) if key in NORMALS | {"base_color"} else (0,2)),
          "expected matching RGB or gray opaque PNG: " + key)
    if key == "microheight":
        check(raw[24:26] == bytes((16, 0)), "microheight requires single-channel gray PNG16")
    if key == "displacement":
        check(raw[24] == 16, "displacement requires 16-bit data")
