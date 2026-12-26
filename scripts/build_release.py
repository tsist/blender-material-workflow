# SPDX-License-Identifier: GPL-3.0-or-later
"""Reproducible Blender material extension and portable authoring skill archives."""
import argparse
import hashlib
import io
import json
from pathlib import Path
import re
import tomllib
import zipfile
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "tools/surface_workflow"
SKILLS = ROOT / "skills"
SKILL = SKILLS / "blender-material-authoring"
EXT = (
    "blender_manifest.toml",
    "builtin_library/tile_picker.py",
    "builtin_library/ui.py",
    "builtin_library/__init__.py",
    "host/isolation.py",
    "host/_graph.py",
    "host/_inspect.py",
    "host/_program.py",
    "host/__init__.py",
    "jobs.py",
    "layers/_audit.py",
    "layers/_graph.py",
    "layers/__init__.py",
    "observation.py",
    "tiling/author/contract.py",
    "tiling/author/__init__.py",
    "tiling/author_ui.py",
    "tiling/contract.py",
    "tiling/controls.py",
    "tiling/cycles_png.py",
    "tiling/cycles_signals.py",
    "tiling/usage.py",
    "tiling/__init__.py",
    "__init__.py",
)


def archive(entries):
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w") as z:
        for name, path in sorted(entries.items()):
            if path.is_symlink() or not path.is_file() or not path.resolve().is_relative_to(ROOT):
                raise ValueError(f"Invalid archive input {path}")
            info = zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            z.writestr(info, path.read_bytes(), compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)
    return stream.getvalue()


def build():
    ext = tomllib.loads((SOURCE / EXT[0]).read_text("utf-8"))
    version = ext["version"]
    bundle = json.loads((SKILLS / "manifest.json").read_bytes())
    if (ext["id"] != "surface_workflow" or not re.fullmatch(r"\d+\.\d+\.\d+", version)
            or version != bundle["extension_version"] or version != bundle["bundle_version"]
            or bundle["skills"] != [dict(name=SKILL.name, version=version)]):
        raise ValueError("Extension and skill manifest mismatch")
    paths = [SKILLS / p for p in ("LICENSE", "README.md", "requirements-images.txt", "manifest.json")]
    paths += [p for p in SKILL.rglob("*") if p.is_file() and "__pycache__" not in p.parts]
    if SKILL / "SKILL.md" not in paths:
        raise ValueError("Missing authoring skill")
    for p in paths:
        if p.suffix == ".json":
            json.loads(p.read_bytes())
        elif p.suffix == ".md":
            for href in re.findall(r"\]\(([^()]+)\)", p.read_text("utf-8")):
                if not href.startswith(("#", "http:", "https:")):
                    dest = (p.parent / unquote(href.split("#")[0])).resolve()
                    if dest not in paths:
                        raise ValueError(f"Missing skill link {p.name} -> {href}")
        elif p.name != "LICENSE" and p.suffix not in (".py", ".txt", ".yaml"):
            raise ValueError(f"Unexpected skill input {p}")
    files = {p.relative_to(ROOT).as_posix(): p for p in paths}
    files["install_skills.py"] = ROOT / "scripts/install_skills.py"
    assets = {
        f"surface_workflow-{version}.zip": archive({k: SOURCE / k for k in EXT}),
        f"blender-material-authoring-{version}.zip": archive(files),
    }
    assets["SHA256SUMS.txt"] = "".join(
        f"{hashlib.sha256(blob).hexdigest()}  {name}\n"
        for name, blob in sorted(assets.items())).encode("ascii")
    return assets


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "dist")
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    assets = build()
    if not args.verify:
        args.output.mkdir(parents=True, exist_ok=True)
        if any((args.output / name).exists() for name in assets):
            parser.error("Output exists. Choose a new folder or use --verify.")
    for name, blob in assets.items():
        path = args.output / name
        if not args.verify:
            with path.open("xb") as f:
                f.write(blob)
        if path.read_bytes() != blob:
            raise ValueError(f"Mismatch in {name}")
        print(name, len(blob))


if __name__ == "__main__":
    main()
