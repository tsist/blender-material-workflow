"""Repeatable offline placement test. All generated artifacts stay under the audit root."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import time
import uuid


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
AUDIT = ROOT / "runtime/audit/material-b-placement-20261217"
BLENDER = ROOT / "runtime/blender/releases/5.3.0/blender-5.3.0-windows-x64/blender.exe"


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=ROOT / "runtime/audit/material-b-host-20261217/host02/source.blend")
    parser.add_argument("--material", default="A6")
    parser.add_argument("--expected-sha256", help="optional candidate SHA-256 from the producer's receipt")
    args = parser.parse_args()
    src = args.source.resolve(strict=True)
    if not src.is_relative_to(ROOT / "runtime/audit") or src.suffix.lower() != ".blend":
        parser.error("use a test candidate inside runtime/audit")
    frozen_input = digest(src)
    if args.expected_sha256 is not None and frozen_input != args.expected_sha256:
        parser.error("candidate differs from the requested SHA-256")
    folder = AUDIT / uuid.uuid4().hex[:12]
    if folder.resolve() != folder:
        parser.error("unexpected audit redirect")
    folder.mkdir(parents=True)
    print(folder, flush=True)
    config = dict(source=str(src), sha256=frozen_input, material=args.material, expected_sha256=args.expected_sha256)
    (folder / "input.json").write_text(json.dumps(config), encoding="utf-8")
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith(("BLENDER_", "PYTHON"))}
    for k in ("TEMP", "TMP", "BLENDER_USER_CONFIG", "BLENDER_USER_SCRIPTS", "BLENDER_USER_DATAFILES"):
        local = folder / k
        local.mkdir()
        env[k] = str(local)
    records = []

    def step(phase):
        started = time.perf_counter()
        cmd = [str(BLENDER), "-b", "--factory-startup", "--offline-mode", "--disable-autoexec",
               "--python-exit-code", "23", "--python", str(HERE/"worker.py"), "--", phase]
        with (folder / (phase + ".log")).open("xb") as log:
            result = subprocess.run(cmd, cwd=folder, env=env, stdout=log, stderr=subprocess.STDOUT, timeout=150)
        if result.returncode:
            raise RuntimeError((folder / (phase + ".log")).read_text(encoding="utf-8", errors="replace")[-1800:])
        row = json.loads((folder / (phase + ".json")).read_bytes())
        assert row["phase"] == phase and row["build"] == "02f0899d78e3"
        records.append(dict(phase=phase, pid=row["pid"], seconds=round(time.perf_counter()-started, 3),
                            anchor_count=row.get("anchor_count"), reuse=row.get("reuse")))

    step("setup")
    library = folder / "library" / "MAT_Test_v001.blend"
    frozen = digest(library)
    for route in ("anchor", "transfer"):
        for key in "ABC":
            step(f"{route}-{key}-place")
            step(f"{route}-{key}-clone")
            step(f"{route}-{key}-cold")
            assert digest(library) == frozen
        if route == "anchor":
            step("anchor-C-negative")
    # Disconnect only our disposable test library. No writes to the input or an installed library.
    offline = folder / "offline"
    library.parent.rename(offline)
    for key in "ABC":
        portable = folder / f"private-{key}.blend"
        portable.rename(offline / portable.name)
    for route in ("anchor", "transfer"):
        step(f"{route}-C-offline")
    assert digest(src) == config["sha256"] and digest(offline / library.name) == frozen
    summary = dict(input=config, frozen_library_sha256=frozen, steps=records, disconnected=True,
                   registration=False, methods=["native_find.worker_scan", "native_find.native_rows",
                   "cli.native_asset", "individual.material_change", "individual.placement_data", "host.clone_independent"])
    (folder / "passed.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(f"PASS: {len(records)} isolated Blender processes", flush=True)


if __name__ == "__main__":
    main()
