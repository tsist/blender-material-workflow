"""Build explicit layer inputs once. Rust decodes the files and validates every binding."""
from copy import deepcopy
from pathlib import Path
import struct

from ..jobs import require
from ..transfer.frozen import check_hash, local


def fields(obj, required, optional=""):
    must = set(required.split())
    require(isinstance(obj, dict) and must <= obj.keys() <= must | set(optional.split()),
            f"expected {required}; optional {optional}", "INVALID_REQUEST")


def png_info(path):
    require(path.is_file() and path.stat().st_size <= 67108864 and path.stat().st_nlink == 1,
            "expected a direct PNG within 64 MiB")
    with path.open("rb") as stream:
        header = stream.read(25)
    require(len(header) == 25 and header[:16] == b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR",
            "expected PNG header")
    return struct.unpack(">IIB", header[16:])


def expand(spec, uv, files):
    fields(spec, "id registration layers", "revision images normal height unbound")
    require(type(spec["layers"]) is list and 1 <= len(spec["layers"]) <= 32,
            "expected 1..32 layers")
    inputs = spec.get("images", {})
    require(isinstance(inputs, dict) and len(inputs) <= 64, "expected up to 64 named images")
    images, paths, layers = {}, {}, []
    for key, row in inputs.items():
        fields(row, "path sha256 role", "landmarks")
        path = local(row["path"], ".png")
        size = path.stat().st_size
        require(size <= 67108864, "PNG limit exceeded", "RESOURCE_LIMIT")
        files.pin(path, check_hash(row["sha256"]))
        w, h, bits = png_info(path)
        images[key] = dict(id=key, uv=uv, registration=spec["registration"], role=row["role"],
                           bits=bits, size_px=[w,h], sha256=row["sha256"],
                           landmarks=row.get("landmarks", []), bindings=[])
        paths[key] = str(path)
    for i, layer in enumerate(spec["layers"]):
        fields(layer, "id channels", "kind enabled strength")
        lid, channels = layer["id"], layer["channels"]
        require(isinstance(lid, str) and isinstance(channels, dict) and channels, "missing channels")
        ports = []
        for channel, value in channels.items():
            port = lid + "." + channel
            if isinstance(value, dict) and "image" in value:
                fields(value, "image component", "encoding")
                key = value["image"]
                require(isinstance(key, str) and key in images, "unknown image on "+port)
                source = dict(kind="image", **value)
                images[key]["bindings"].append(dict(port=port, component=value["component"]))
            elif isinstance(value, dict):
                fields(value, "scale low high")
                source = dict(kind="checker", **value)
            else:
                source = dict(kind="constant", value=value)
            ports.append(dict(channel=channel, port=port, source=source))
        layers.append(dict(id=lid, kind=layer.get("kind", "over" if i else "base"),
                           strength=layer.get("strength", 1.0), enabled=layer.get("enabled", True),
                           inputs=ports))
    recipe = dict(schema="surface.layers.v1", id=spec["id"], revision=spec.get("revision", 1),
                  registration=spec["registration"], uv=uv, images=list(images.values()), layers=layers,
                  unbound=spec.get("unbound", []))
    if "normal" in spec:
        fields(spec["normal"], "space green triangulation")
        recipe["normal"] = dict(spec["normal"], basis_uv=uv)
    if "height" in spec:
        recipe["height"] = spec["height"]
    return dict(op="layers.prepare", recipe=recipe, paths=paths)


def refit(body, uv):
    result = deepcopy(body)
    r = result["recipe"]
    r["uv"] = uv
    if r.get("normal"):
        r["normal"]["basis_uv"] = uv
    for image in r["images"]:
        image["uv"] = uv
    return result


def validate(rt, body):
    from ..layers._graph import image_filters
    r = body["recipe"]
    require(all(layer["kind"] in {"base","over","roughness"} for layer in r["layers"]),
            "ordinary layers only")
    proof = rt.native("layers", body=body)["recipe"]
    image_filters(r)
    return dict(recipe_sha256=proof["sha256"], consumers=proof["consumers"], unbound=r["unbound"],
                unprobed=[row["id"] for row in r["images"] if not row.get("landmarks")],
                registration=r["registration"], uv=r["uv"])
