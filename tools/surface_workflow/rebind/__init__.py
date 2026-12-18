"""Grip-corner preflight. No registration and no file or scene mutation on import."""
from copy import deepcopy
from pathlib import Path
import subprocess

from ..jobs import digest, require, sha, encode
from .. import lineage

LOG = "surface_corner_events"
IDENTITY = "surface_grip_contract"
PLANES = ("add", "erase")
REBIND = Path(__file__).resolve().parent / "native/target/release/surface-rebind.exe"
INHERITED_MATERIAL = "Grip inherited"


def project(executable, before, after, events, chart):
    """Use trusted installed binary. No executable path is read from a project."""
    require(isinstance(chart, dict) and set(chart) == {"world_mm", "uv", "pairs"},
            "missing explicit chart")
    request = dict(schema="surface.rebind.corners.v1", source=before["geometry"],
                   target=after["geometry"], events=events,
                   original={k: before["fields"][k]["values"] for k in PLANES}, **chart)
    proc = subprocess.run([str(executable)], input=encode(request), capture_output=True,
                          timeout=60, check=True)
    mapped = lineage.decode(proc.stdout)
    require(mapped["state"] == "ready", mapped.get("reason", "projection failed"))
    # Reconfirm every parent/child against the actual binary domains. The scalar
    # coverage stays local to the recipient and is always recomputed by grip.
    def flags(body):
        return {t["face"]: tuple(body["fields"][k]["values"][i][0] for k in ("contact","guard"))
                for i,t in enumerate(body["geometry"]["triangles"])}
    a, b = flags(before), flags(after)
    for p in chart["pairs"]:
        require(a[p["from"]] == b[p["to"]], "contact or guard changed at mapped face")
    return mapped


def stages(record):
    """Recover inherited baselines first. Carry all local pins including explicit 0."""
    edits, upgrades, values, modes = [], {}, {}, {}
    for site, keys in (("material", ("roughness",)), ("mask", ("strength", "falloff"))):
        side = record[site]
        base = side["base"]["definition"]
        mode = modes[site] = side["mode"]
        current = {k: base["items"][k]["value"] for k in keys}
        values.update(current)
        for k in keys:
            v = side["local"]["items"][k]["value"]
            if k in side["pins"]:
                edits.append(dict(op="pin", site=site, id=k, value=v, origin=side["pins"][k]))
            else:
                require(v == current[k], "ambiguous unpinned edit")
        if base["revision"] != 1:
            require(mode == "linked" and base["revision"] > 1, "unsupported baseline")
            upgrades[site] = dict(revision=base["revision"], values=current)
    return dict(edits=edits, upgrades=upgrades, values=values, modes=modes)


def compose(path, obj, slot, name, recipe, spec, modes, roughness, branch):
    return dict(schema="surface.request.v2", branch=branch, generation=0, source=str(path),
                expected_sha256=sha(path), object=obj, slot=slot, expected_material=None,
                edit=dict(op="compose", name=name, grip=spec, modes=modes,
                          layers=dict(op="layers.prepare", recipe=recipe, paths={}),
                          target_roughness=roughness))


def revision(receipt, *, obj, slot, material, name, branch, edits, upgrades):
    require(receipt["report"]["independent_reopen"] is True and
            sha(receipt["candidate"]) == receipt["candidate_sha256"], "stale v2 receipt")
    return dict(schema="surface.request.v2", branch=branch, generation=0,
                source=receipt["candidate"], expected_sha256=receipt["candidate_sha256"],
                object=obj, slot=slot, expected_material=material,
                edit=dict(op="revise", name=name,
                          expected_record=receipt["report"]["family"]["record_sha256"],
                          edits=edits, upgrades=upgrades))


def validate_final(donor, staged, fresh, *, restore_receipt_sha256, fresh_sha256):
    """Required cold gate before treating any candidate as a successful transfer."""
    # These two commitments come from separate trusted callers: the restore
    # transaction and the cold snapshot worker. Never derive them from fresh.
    source = fresh["source"]
    receipt = source["receipt"]
    require(digest(receipt) == restore_receipt_sha256, "wrong restore receipt")
    require(digest(fresh) == fresh_sha256, "cold snapshot changed")
    report = receipt["report"]
    target = fresh["body"]["target"]
    require(report["independent_reopen"] is True and
            report["instance"] == receipt["permit"]["instance_id"] and
            report["instance"] != donor["source"]["receipt"]["report"]["instance"] and
            source["object"] == target["object"] and source["slot"] == target["slot"] and
            report["family"]["record_sha256"] == fresh["author"]["family"]["record_sha256"] and
            report["weight"] == fresh["author"]["weight"] == fresh["grip"]["maps"]["weight"]["sha256"],
            "restore receipt does not match cold target")
    old, new = donor["author"], fresh["author"]
    require(staged["state"]=="staged" and staged["snapshot_sha256"]==digest(donor),
            "stale donor or staging record")
    require(staged["others"]==fresh["others"], "non-target assignments or material changed")
    require(staged["stamp"]==digest(fresh["journal"]) and
            staged["evidence"]==fresh["journal"]["provenance"], "lost target journal")
    a, b=old["family"]["record"],new["family"]["record"]
    for site in ("mask","material"):
        require(a[site]==b[site],site+" baseline, local or pin differs")
    require(a["instance_id"]!=b["instance_id"] and
            b["binding"]==staged["evidence"]["lineage"]["binding"] and
            a["binding"]["mapping_sha256"]==staged["evidence"]["from"] and
            a["raster"]["source_sha256"]==donor["grip"]["maps"]["coverage"]["sha256"],
            "wrong parent, site or target binding")
    base=deepcopy(old["base"])
    base["uv"]=fresh["body"]["target"]["uv"]
    require(base==new["base"] and new["gate"]==old["gate"], "unrelated layer change")
    expected=staged["expected"]
    require(new["map_hashes"]=={k:v["raw_sha256"] for k,v in expected["maps"].items()}
            and fresh["grip"]["local"]==expected["local"] and
            b["raster"]["source_sha256"]==fresh["grip"]["maps"]["coverage"]["sha256"],
            "cold weight, source planes or mapping drift")
    require(sha(receipt["candidate"]) == receipt["candidate_sha256"], "restore candidate changed")
    return dict(state="verified",old_record=old["family"]["record_sha256"],
                restore_receipt_sha256=restore_receipt_sha256,fresh_sha256=fresh_sha256,
                candidate=receipt["candidate"],candidate_sha256=receipt["candidate_sha256"],
                current_record=new["family"]["record_sha256"],
                slot=fresh["body"]["target"], journal_sha256=staged["stamp"],
                strength=new["family"]["strength"],pins=b["mask"]["pins"],
                events=[e["id"] for e in fresh["journal"]["events"]],
                others=staged["others"], report=report)
