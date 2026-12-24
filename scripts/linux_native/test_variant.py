# SPDX-License-Identifier: GPL-3.0-or-later
"""Public script tests. Only a synthetic map set is made; there is no .blend or simulated job receipt."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "skills/blender-material-authoring/scripts"


def key(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


@unittest.skipUnless(sys.platform == "linux", "Linux-only input path")
class VariantTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory(prefix="surface 纹理 ")
        cls.addClassCleanup(cls.temp.cleanup)
        cls.root = Path(cls.temp.name)
        cls.pack = cls.root / "fixture"
        subprocess.run([sys.executable, "-B", str(SCRIPTS / "tile_fields.py"), "filament",
                        str(cls.pack), "--metres", ".24", "--width", "512", "--seed", "42"],
                       cwd=ROOT, check=True, capture_output=True, timeout=60)
        cls.recipe = json.loads((cls.pack / "maps.json").read_bytes())
        for name, row in cls.recipe["maps"].items():
            row["path"] = name + ".png"

    def setUp(self):
        self.work = tempfile.TemporaryDirectory(dir=self.root)
        self.addCleanup(self.work.cleanup)
        self.out = Path(self.work.name) / "variant.json"
        self.manifest = self.pack / "test-panel.json"

    def write_fixture(self, recipe=None):
        self.manifest.write_text(json.dumps(dict(schema="surface.finish.maps.v1", normal="+Y",
             gains={}, changed=[], recipe=recipe or self.recipe)))
        return key(self.manifest)

    def run_variant(self, digest, *args, manifest=None, dest=None, ok=True):
        result = subprocess.run([sys.executable, "-B", str(SCRIPTS / "tile_variant.py"),
             str(manifest or self.manifest), str(dest or self.out), "--expected-sha256", digest, *args],
             capture_output=True, text=True, cwd=ROOT, timeout=30)
        self.assertEqual(result.returncode == 0, ok, result.stdout + result.stderr)
        return result

    def test_real_maps_three_profiles(self):
        k = self.write_fixture()
        for profile in ("flat","uv","saved"):
            out = self.out.with_name(profile+".json")
            receipt = json.loads(self.run_variant(k,"--profile",profile,"--name","测试油饰",dest=out).stdout)
            self.assertEqual(receipt["sha256"], key(out))
            request = json.loads(out.read_bytes())
            self.assertEqual(request["name"], "测试油饰")
            self.assertEqual(request["resolution"], [512,256])
            self.assertEqual(len(request["maps"]), 7)
            for channel, row in request["maps"].items():
                self.assertEqual(Path(row["path"]).name,channel+".png")
                self.assertEqual(row["sha256"],key(Path(row["path"])))

    def test_no_studio_maps_only_interchange(self):
        k = self.write_fixture()
        self.run_variant(k, "--maps-only", "--profile", "uv")
        req = json.loads(self.out.read_bytes())
        self.assertNotIn("studio", req)
        self.assertEqual(req["preview"], 0)
        self.assertEqual(req["engines"], ["CYCLES"])
        self.assertEqual({k:r["sha256"] for k,r in req["maps"].items()},
                         {k:r["sha256"] for k,r in self.recipe["maps"].items()})

    def test_maps_only_refuses_requested_proof_or_implicit_coordinate_conversion(self):
        for options in (("--proof",), ("--samples","24"), ("--preview","0"), ("--rig","neutral")):
            self.run_variant(self.write_fixture(), "--maps-only", "--profile", "uv", *options, ok=False)
            self.assertFalse(self.out.exists())
        recipe = dict(self.recipe, mapping=dict(scale=[1.5, 1.0], offset=[0.,0.]))
        self.run_variant(self.write_fixture(recipe), "--maps-only", ok=False)
        self.assertFalse(self.out.exists())

    def test_conflicts_and_bad_map(self):
        k = self.write_fixture()
        self.run_variant("0"*64,ok=False)
        self.assertFalse(self.out.exists())
        self.out.write_text("protected")
        self.run_variant(k,ok=False)
        self.assertEqual(self.out.read_text(),"protected")
        self.out.unlink()
        recipe = json.loads(json.dumps(self.recipe))
        recipe["maps"]["normal"]["sha256"]="0"*64
        self.run_variant(self.write_fixture(recipe),ok=False)
        self.assertFalse(self.out.exists())

    def test_bake_refuses_unported_job_before_start(self):
        jobs = self.out.parent / "jobs"
        result = subprocess.run([sys.executable,"-B",str(ROOT / "tools/blenderctl/launcher.py"),
            "--jobs-dir",str(jobs),"surface","tile-bake","--request",str(self.manifest),
            "--expected-sha256","0"*64],cwd=ROOT, capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 10, result.stdout + result.stderr)
        response = json.loads(result.stdout)
        self.assertEqual(response["error"]["code"],"UNSUPPORTED")
        self.assertIsNone(response["job_id"])
        self.assertFalse(jobs.exists())

    def test_indirect_paths(self):
        k = self.write_fixture()
        indirect = self.out.parent / "linked-dir"
        indirect.symlink_to(self.pack, target_is_directory=True)
        self.run_variant(k,manifest=indirect / self.manifest.name,ok=False)
        self.assertFalse(self.out.exists())
        link = self.out.parent / "linked-output"
        link.symlink_to(self.out.parent,target_is_directory=True)
        self.run_variant(k,dest=link / "new.json",ok=False)
        self.assertFalse((self.out.parent / "new.json").exists())


if __name__ == "__main__":
    unittest.main()
