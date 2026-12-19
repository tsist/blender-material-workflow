# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise a two-target Linux sequence on a disposable Blender project."""
import argparse
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from project_smoke import HERE, ROOT, digest


def run(out, a):
    source = out / "Sequence Source.blend"
    fixture = HERE / "project_fixture.py"
    subprocess.run([a.blender, "-b", "--factory-startup", "--offline-mode", "--disable-autoexec",
                    "--python-exit-code", "1", "--python", fixture, "--", "--sequence", source],
                   check=True, timeout=120, capture_output=True)
    jobs = out / "jobs"
    jobs.mkdir(mode=0o700)
    layers = json.loads((ROOT / "tools/surface_workflow/layers/minimal.json").read_bytes())
    o1 = dict(object="Review Sphere", slot=0, expected_material=None,
              edit=dict(op="compose", name="Blue Coat", layers=layers))
    o2 = deepcopy(o1)
    o2["object"], o2["edit"]["name"] = "Unrelated Cube", "Red Coat"
    o2["edit"]["layers"]["recipe"]["layers"][0]["inputs"][0]["source"]["value"] = [.6, .01, .01]
    origin = digest(source)
    cmd = [sys.executable, "-B", HERE/"project_cli.py", "--jobs", jobs, "--core", a.core,
           "--blender", a.blender]

    def call(action, *args, success=True):
        p = subprocess.run(cmd + [action, *args], capture_output=True, text=True, timeout=300)
        if (p.returncode == 0) != success or not p.stdout:
            raise RuntimeError(p.stdout + p.stderr)
        row = json.loads(p.stdout)
        return row["data" if success else "error"]

    def plan(target, file, key, label, **options):
        req = out / (label + ".json")
        request = dict(target, schema="surface.request.v2", branch="sequence", generation=0,
                       source=str(file), expected_sha256=key)
        req.write_text(json.dumps(request), encoding="utf-8")
        return call("plan", req, **options)

    plan(o1, source, origin, "initial1")
    plan(o2, source, origin, "initial2")
    wrong = deepcopy(o2)
    wrong["object"] = "Does Not Exist"
    denial = plan(wrong, source, origin, "invalid", success=False)
    assert isinstance(denial["message"], str) and not list(jobs.glob("**/candidate.blend")), denial
    p1 = plan(o1, source, origin, "first")
    r1 = call("run", "first", p1["plan"], p1["plan_sha256"])
    prior = r1["receipt"]
    p2 = plan(o2, prior["candidate"], prior["candidate_sha256"], "second")
    r2 = call("run", "second", p2["plan"], p2["plan_sha256"])
    assert r2["phase"] == "verified" and r2 == call("verify", "second")
    result = r2["receipt"]
    assert result["report"]["independent_reopen"] and result["report"]["protected_instances"] >= 1
    assert digest(Path(result["candidate"])) == result["candidate_sha256"]
    replay = call("run", "second", p2["plan"], p2["plan_sha256"])
    assert replay.pop("replay") and replay == r2
    assert digest(source) == origin
    assert digest(Path(prior["candidate"])) == prior["candidate_sha256"]
    assert not list(jobs.glob("surface/heads/branch-*.json"))
    # Directly inspect both assigned materials in a new Blender process, without opening it for writes.
    probe = """
import bpy
assert bpy.data.objects['Review Sphere'].material_slots[0].material.name == 'Blue Coat'
assert bpy.data.objects['Unrelated Cube'].material_slots[0].material.name == 'Red Coat'
assert bpy.data.objects['Protected Cube'].material_slots[0].material.name == 'Untouched Material'
"""
    subprocess.run([a.blender, "-b", "--factory-startup", "--offline-mode", "--disable-autoexec",
                    result["candidate"], "--python-exit-code", "1", "--python-expr", probe],
                   check=True, timeout=120, capture_output=True)
    print("PASS: 2 material assignments, 1 protected object, cold reopen, replay, missing target refused")
    print(result["candidate_sha256"])


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--core", type=Path, required=True)
    p.add_argument("--blender", type=Path, required=True)
    a=p.parse_args()
    with tempfile.TemporaryDirectory(prefix="surface sequence 测试-") as d:
        run(Path(d), a)


if __name__ == "__main__":
    main()
