"""Offline B3 path audit. Prints redacted JSON. Exit 2 = complete, publication denied."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import zlib

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
AUDIT = ROOT / "runtime/audit/material-b3-catalog-20261217"
MARK = "B3_PATH_REPORT="


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def read(path):
    return json.loads(path.read_bytes())


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def local(value):
    # Blender // paths are project relative. Backslash UNC and drive roots are local.
    return (value.lower().startswith(("\\", "file:")) or
            value.startswith("/") and not value.startswith("//") or
            bool(re.match(r"^[A-Za-z]:[\\/]", value)))


def fields(obj, key):
    if isinstance(obj, dict):
        for name, value in obj.items():
            yield from fields(value, key+"."+name)
    elif isinstance(obj, list):
        for i, value in enumerate(obj):
            yield from fields(value, key+"."+str(i))
    elif isinstance(obj, str) and local(obj):
        yield key


def inspect_blend(path, expected):
    import bpy
    require(digest(path) == expected, "input digest mismatch")
    status = bpy.ops.wm.open_mainfile(filepath=str(path), load_ui=False, use_scripts=False)
    require("FINISHED" in status and Path(bpy.data.filepath) == path, "open failed")
    weak, metadata, policies = [], [], []
    for block in bpy.data.user_map():
        ref = block.library_weak_reference
        if ref and local(ref.filepath):
            weak.append(dict(type=block.bl_rna.identifier, name=block.name,
                             source_sha256=hashlib.sha256(ref.filepath.encode()).hexdigest()))
    for mat in bpy.data.materials:
        for key, value in mat.items():
            if not isinstance(value, str):
                continue
            if value.strip().startswith(("{","[")):
                value = json.loads(value)
            metadata.extend(fields(value, "Material."+mat.name+"."+key))
            if key in ("surface_catalog_instance_v1","surface_catalog_master_v1"):
                policies.append(value.get("definition",value))
    for text in bpy.data.texts:
        metadata.extend(fields(json.loads(text.as_string()), "Text."+text.name))
    require(policies and all(p.get("redistribute") is False and
            p.get("use") == "local-technical-trial-only" for p in policies), "unexpected local policy")
    paths = bpy.utils.blend_paths(absolute=False, packed=True)
    require(digest(path) == expected, "input changed during inspection")
    return dict(file=path.name, sha256=expected, linked_libraries=len(bpy.data.libraries),
                absolute_path_entries=sum(map(local, paths)), metadata_fields=sorted(metadata),
                weak_sources=sorted(weak, key=lambda x:(x["type"],x["name"])),
                redistribution_denied_records=len(policies))


def inspect_png(path, expected):
    data = path.read_bytes()
    require(hashlib.sha256(data).hexdigest() == expected and data[:8] == b"\x89PNG\r\n\x1a\n",
            "changed or invalid preview")
    pos, hits = 8, []
    while pos < len(data):
        size = int.from_bytes(data[pos:pos+4], "big")
        tag = data[pos+4:pos+8]
        payload = data[pos+8:pos+8+size]
        pos += size+12
        require(pos <= len(data) and zlib.crc32(tag+payload) == int.from_bytes(data[pos-4:pos],"big"),
                "invalid PNG chunk")
        require(tag not in (b"zTXt",b"iTXt"), "unsupported PNG text encoding")
        if tag == b"tEXt":
            key, value = payload.split(b"\0",1)
            if local(value.decode("latin1")):
                hits.append(dict(field="tEXt."+key.decode("latin1"),
                                 source_sha256=hashlib.sha256(value).hexdigest()))
        if tag == b"IEND":
            require(pos == len(data), "trailing data in preview")
            return dict(file=path.name, sha256=expected, metadata_paths=hits)
    raise ValueError("truncated PNG")


def scan(folder):
    import bpy
    require(bpy.app.background and not bpy.app.online_access and bpy.app.version == (5,3,0)
            and bpy.app.build_hash == b"02f0899d78e3", "wrong Blender build or mode")
    source, passed = read(folder/"source.json"), read(folder/"passed.json")
    samples, previews = [], []
    for kind in ("bundle", "native"):
        route = read(folder/(kind+".json"))
        third, = [s["candidate"] for s in route["stages"] if s["step"] == kind+"-c"]
        final = passed["results"][kind]
        previews.append(inspect_png(folder/(kind+".png"), final["preview"]["sha256"]))
        for suffix, rec in (("c",third), ("revise",final["candidate"]), ("only",final["only"])):
            samples.append(inspect_blend(folder/(kind+"-"+suffix+".blend"), rec["sha256"]))
    native = inspect_blend(folder/"library/MAT_BlueGrip_v001.blend", source["master"]["candidate"]["sha256"])
    manifest, recipe = folder/"bundle/manifest.json", folder/"bundle/recipe.json"
    require(digest(manifest) == source["package_sha256"], "manifest changed")
    info = read(manifest)
    require(digest(recipe) == info["recipe"]["sha256"] and info["license"]["redistribute"] is False
            and info["license"]["status"] == "unconfirmed", "unexpected bundle or license")
    bundle = dict(sha256=source["package_sha256"], license=info["license"],
                  metadata_fields=sorted([*fields(info,"manifest"), *fields(read(recipe),"recipe")]))
    reasons = ["local-technical-trial-only", "redistribution-denied"]
    if (bundle["metadata_fields"] or any(p["metadata_paths"] for p in previews) or
        any(row["absolute_path_entries"] or row["metadata_fields"] or row["weak_sources"]
            for row in samples+[native])):
        reasons.append("local-paths")
    if any(row["linked_libraries"] for row in samples+[native]):
        reasons.append("linked-libraries")
    return dict(schema="surface.catalog.path-audit.v1", run=folder.name, build=bpy.app.build_hash.decode(),
                samples=samples, previews=previews, native_master=native, bundle_master=bundle,
                publish_allowed=False, reasons=reasons)


def run(name):
    require(re.fullmatch(r"[A-Za-z0-9_-]+",name), "expected a catalog run name")
    folder = AUDIT/name
    require(folder.resolve() == folder and folder.is_dir(), "invalid run directory")
    return folder


def main():
    from trial import environment
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", required=True)
    folder = run(parser.parse_args().run)
    out = AUDIT/"main-fix"
    require(out.resolve() == out, "invalid scratch directory")
    out.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out, prefix="read-") as tmp:
        env = environment(Path(tmp))
        discover = subprocess.run(["pwsh","-NoProfile","-File",str(ROOT/"blenderctl.ps1"),
                                   "--jobs-dir",str(Path(tmp)/"jobs"),"discover","--product","asset-library"],
                                  cwd=ROOT, env=env, capture_output=True, check=True, timeout=60)
        blender = json.loads(discover.stdout)["data"]["selected_blender"]["file"]
        result = subprocess.run([blender,"--background","--factory-startup","--disable-autoexec",
                                 "--offline-mode","--threads","2","--python-exit-code","9",
                                 "--python",str(Path(__file__).resolve()),"--",folder.name],
                                cwd=tmp, env=env, capture_output=True, check=True, timeout=120)
        row, = [line for line in result.stdout.splitlines() if line.startswith(MARK.encode())]
        report = json.loads(row[len(MARK):])
        require(len(report["samples"]) == 6 and report["publish_allowed"] is False, "invalid report")
        print(json.dumps(report,indent=2))
        return 2


if __name__ == "__main__":
    if "bpy" in sys.modules and "--" in sys.argv:
        print(MARK+json.dumps(scan(run(sys.argv[sys.argv.index("--")+1]))),flush=True)
    else:
        sys.exit(main())
