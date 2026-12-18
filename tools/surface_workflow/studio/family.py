"""Small value-only profile over surface_lineage. Grip owns the geometry and final weight."""
from copy import deepcopy
from functools import wraps
import hashlib
import json
import re

from ..lineage import SCHEMA, apply_request


_FIELDS = {"material": {"roughness"}, "mask": {"strength", "falloff"}}
_VALUES = set.union(*_FIELDS.values())
_SPEC = {"uv", "size", "bindings", "anchor", "anchors", "parameters", "mode", "instance",
         "site", "preset", "coverage_png", "effects", "neighbours", "reference", "prior",
         "rebind", "probes", "exports", "gravity_world"}
_SIGNALS = {"contact", "coverage", "guard", "add", "erase", "seam", "source", "impact", "exposure", "wet"}


def _public(fn):
    @wraps(fn)
    def checked(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except ValueError:
            raise
        except Exception as exc:
            raise ValueError(f"family.{fn.__name__}: {exc}") from exc
    return checked


def _need(condition, reason):
    if not condition:
        raise ValueError(reason)


def _keys(obj, where, allowed, required=()):
    _need(isinstance(obj, dict), f"{where}: expected object")
    extra, missing = set(obj) - set(allowed), set(required) - set(obj)
    _need(not extra and not missing, f"{where}: unknown {extra}, missing {missing}")


def _name(value, key):
    _need(isinstance(value, str) and value.strip() and "\x00" not in value, f"{key}: missing name")
    return value


def _id(value):
    # The Rust identifier grammar is narrower than Blender's display names.
    _name(value, "identifier")
    if re.fullmatch("[a-zA-Z0-9_.-]{1,160}", value) and not value.startswith("utf8."):
        return value
    return "utf8." + hashlib.sha256(value.encode("utf8")).hexdigest()


def _value(key, value):
    upper = 20 if key == "falloff" else 1
    _need(type(value) in (float, int) and 0 <= value <= upper, f"{key}: expected number in [0,{upper}]")
    return value


def _ready(native, op, **body):
    response = native(dict(schema=SCHEMA, op=op, **body))
    _need(isinstance(response, dict), f"lineage {op}: missing result")
    if response.get("state") != "ready":
        raise ValueError(f"lineage {op}: " + json.dumps(response.get("issues", response), ensure_ascii=False))
    return response


def _snapshot(native, definition):
    return _ready(native, "snapshot", definition=definition)["snapshot"]


def _collect(result):
    record = result["record"]
    # The generic core also accepts other profiles, rebinds and strokes. This
    # adapter must never silently treat those as a three-value grip update.
    _need(not (record["layers"] or record["events"] or record["rebindings"]),
          "unsupported private layers, strokes or rebindings in value-only family")
    _keys(record["payload"], "family payload", {"grip"}, ("grip",))
    source = record["payload"]["grip"]
    link = record["binding"]
    guard, site = _id(source["anchor"]), _id(source["site"])
    _need(link["target"] == _id(source["target"]) and link["mask_site"] == site
          and record["instance_id"] == _id(source["instance"])
          and {k: v["id"] for k, v in link["inputs"].items()} ==
          {"guard": guard, "contact": _id(source["bindings"]["contact"]),
           "coverage": _id(source["bindings"]["coverage"])}, "family input identity mismatch")
    material, mask = record["material"]["local"], record["mask"]["local"]
    _need(material["id"] == "surface.grip.finish" and material["order"] == [guard, site, "roughness"]
          and material["items"][guard]["value"] == source["bindings"]["guard"]
          and mask["id"] == "mask.grip" and mask["order"] == ["strength", "falloff"],
          "unexpected family profile")
    values = {}
    for site, fields in _FIELDS.items():
        _need(set(record[site]["pins"]) <= fields, f"unsupported {site} pin")
        items = record[site]["local"]["items"]
        values.update({k: _value(k, items[k]["value"]) for k in fields})
    return dict(record=record, record_sha256=result["record_sha256"], **values)


def _binding(spec, target, raster, modes):
    _keys(spec, "grip", _SPEC, ("bindings", "anchor", "anchors"))
    _keys(spec["bindings"], "bindings", _SIGNALS, ("guard", "contact"))
    names = {k: _name(v, k) for k, v in spec["bindings"].items()}
    if "coverage_png" in spec:
        png = spec["coverage_png"]
        _keys(png, "coverage_png", {"path", "sha256"}, ("path", "sha256"))
        _need("coverage" not in names, "ambiguous coverage input")
        _name(png["path"], "coverage_png.path")
        _need(re.fullmatch("[a-f0-9]{64}", png["sha256"]), "invalid coverage_png.sha256")
        names["coverage"] = "png." + png["sha256"]
    _need("coverage" in names, "missing coverage input")
    if "size" in spec:
        _need(spec["size"] == [raster["width"], raster["height"]], "coverage raster size mismatch")
    _need(spec.get("preset", "mask.grip@1") == "mask.grip@1", "unsupported grip preset")
    site = _name(spec.get("site", "grip.mask"), "site")
    guard = _name(spec["anchor"], "anchor")
    _need(guard != site and "roughness" not in (guard, site), "anchor or site collision")
    _need(isinstance(spec["anchors"], list), "anchors must be a list")
    anchors = {}
    for a in spec["anchors"]:
        fields = {"id", "object", "slot", "attribute", "order"}
        _keys(a, "anchor", fields | {"depends_on"}, fields)
        key = _name(a["id"], "anchor.id")
        _need(key not in anchors and key != site and a["object"] == target and
              type(a["slot"]) is int and a["slot"] >= 0 and type(a["order"]) is int and a["order"] < 0,
              f"invalid or duplicate upstream anchor: {key}")
        anchors[key] = a
    _need(guard in anchors and anchors[guard]["attribute"] == names["guard"], "guard anchor missing or unbound")
    for a in anchors.values():
        deps = a.get("depends_on", [])
        _need(a["slot"] == anchors[guard]["slot"] and isinstance(deps, list) and
              all(k in anchors and anchors[k]["order"] < a["order"] for k in deps), "invalid anchor dependency")
    _keys(modes, "modes", _FIELDS)
    for key, mode in modes.items():
        _need(mode in ("independent", "linked"), f"invalid mode for {key}")
    _need("mode" not in spec or spec["mode"] == modes.get("mask", "independent"), "grip mode mismatch")
    return names, guard, site


@_public
def bind(native, *, instance: str, target: str, mapping: str, spec: dict, roughness: float,
         modes: dict, raster: dict) -> dict:
    """Use a preflighted grip spec and the actual unweighted coverage raster, never W."""
    names, guard, site = _binding(spec, target, raster, modes)
    params = spec.get("parameters", {})
    _keys(params, "parameters", {"strength", "falloff", "enabled"})
    enabled = params.get("enabled", True)
    _need(type(enabled) is bool, "grip enabled must be boolean")
    anchor, port = _id(guard), _id(site)
    inputs = {
        "contact": dict(kind="face_set", semantic="contact", unit="bool"),
        "coverage": dict(kind="scalar_field", semantic="coverage", unit="ratio"),
        "guard": dict(kind="anchor", semantic="exclusion", unit="face_attribute"),
    }
    material = dict(kind="material", id="surface.grip.finish", revision=1, name="提手表面",
                    order=[anchor, port, "roughness"], items={
        anchor: dict(kind="anchor", semantic="exclusion", unit="face_attribute", value=names["guard"]),
        port: dict(kind="mask_port", semantic="mask.grip", unit="ratio", value=int(enabled), depends=[anchor]),
        "roughness": dict(kind="parameter", semantic="target_roughness", unit="ratio",
                          value=_value("roughness", roughness), depends=[port])})
    mask = dict(kind="mask", id="mask.grip", revision=1, name="提手抛光", inputs=inputs,
                order=["strength", "falloff"], items={
        k: dict(kind="parameter", semantic=k, unit=unit, value=_value(k, params.get(k, default)))
        for k, unit, default in (("strength", "ratio", 1), ("falloff", "mm", 3))})
    binding = dict(target=_id(target), mapping_sha256=mapping, mask_site=port, inputs={
        k: dict(v, id=anchor if k == "guard" else _id(names[k])) for k, v in inputs.items()})
    # Retain exact display names, never workstation paths or a cached effective raster.
    provenance = dict(target=target, instance=instance, bindings=names, anchor=guard, site=site,
                      anchors=deepcopy(spec["anchors"]))
    if "instance" in spec:
        provenance["grip_instance"] = _name(spec["instance"], "grip.instance")
    if "uv" in spec:
        provenance["uv"] = _name(spec["uv"], "grip.uv")
    stations = {key: dict(base=_snapshot(native, definition), mode=modes.get(key, "independent"))
                for key, definition in (("material", material), ("mask", mask))}
    return _collect(_ready(native, "bind", instance_id=_id(instance), binding=binding, raster=raster,
                           payload={"grip": provenance}, **stations))


@_public
def check(native, prior: dict) -> dict:
    """Revalidate all serialized state, then compare the three concrete values."""
    keys = _VALUES | {"record", "record_sha256"}
    _keys(prior, "family", keys, keys)
    actual = _collect(_ready(native, "inspect", record=prior["record"]))
    _need(actual["record_sha256"] == prior["record_sha256"], "family record digest mismatch")
    _need(actual["record"] == prior["record"], "noncanonical family record")
    for key in _VALUES:
        _need(_value(key, prior[key]) == actual[key], f"family {key} mismatch")
    return actual


@_public
def revise(native, prior: dict, edits: list, upgrades: dict) -> dict:
    """Never use a pinned local value as an omitted upstream field."""
    current = check(native, prior)
    _need(isinstance(edits, list), "edits must be a list")
    for e in edits:
        _need(isinstance(e, dict) and e.get("op") in ("pin", "release"), "expected pin or release")
        keys = {"op", "site", "id"}
        if e["op"] == "pin":
            keys.update(("value", "origin"))
        _keys(e, "edit", keys, keys)
        _need(e["site"] in _FIELDS and e["id"] in _FIELDS[e["site"]], "unknown edit site or field")
        if e["op"] == "pin":
            _value(e["id"], e["value"])
            _name(e["origin"], "pin.origin")
    _keys(upgrades, "upgrades", _FIELDS)
    updates = {}
    for site, change in upgrades.items():
        _keys(change, site, {"revision", "values"}, ("revision",))
        fields = change.get("values", {})
        _keys(fields, f"{site}.values", _FIELDS[site])
        base = current["record"][site]["base"]
        new = deepcopy(base["definition"])
        revision = change["revision"]
        _need(type(revision) is int and new["revision"] < revision < 2**64,
              f"{site}: revision must increase")
        new["revision"] = revision
        for key, value in fields.items():
            new["items"][key]["value"] = _value(key, value)
        updates[site] = dict(from_sha256=base["sha256"], to=_snapshot(native, new))
    request = apply_request(current, edits=edits, upgrades=updates)
    result = _ready(native, **{k:v for k,v in request.items() if k != "schema"})
    return _collect(result)
