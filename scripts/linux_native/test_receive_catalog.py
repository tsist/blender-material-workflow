# SPDX-License-Identifier: GPL-3.0-or-later
"""No Blender launch here. Positive graphics verification uses --index with a real editable pack."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

HERE=Path(__file__).resolve().parent


@unittest.skipUnless(sys.platform=="linux","Linux-only adapter")
class TestReceive(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.d=Path(self.tmp.name); self.index=self.d/"index.json"
        m=self.d/"sample.blend"; m.write_bytes(b"not a native file; never passed to Blender")
        self.key=hashlib.sha256(m.read_bytes()).hexdigest()
        self.row=dict(id="tile",name="Tile",material="Tile",file="sample.blend",
                      sha256=self.key,category="demo",version="1")
    def run_case(self,rows,index_key=None,asset_key=None,asset="tile"):
        self.index.write_text(json.dumps(dict(schema="surface.builtin.v1",items=rows)))
        args=[sys.executable,"-B",str(HERE/"receive_catalog_material.py"),
              "--index",str(self.index),"--expected-index",index_key or hashlib.sha256(self.index.read_bytes()).hexdigest(),
              "--asset",asset,"--expected-asset",asset_key or self.key,
              "--blender","/bin/false","--output",str(self.d/"new.blend")]
        return subprocess.run(args,capture_output=True,text=True,timeout=10)
    def test_only_selected_pinned_bytes_are_snapshotted(self):
        from receive_catalog_material import stage
        second=dict(self.row,id="other",file="unused.blend",sha256="0"*64)
        self.index.write_text(json.dumps(dict(schema="surface.builtin.v1",items=[self.row,second])))
        k=hashlib.sha256(self.index.read_bytes()).hexdigest()
        dest=self.d/"snap"; dest.mkdir()
        row=stage(self.index,k,"tile",self.key,dest)
        self.assertEqual(row,self.row)
        self.assertEqual((dest/"sample.blend").read_bytes(),(self.d/"sample.blend").read_bytes())
        self.assertEqual(sorted(p.name for p in dest.iterdir()),["index.json","sample.blend"])
        self.assertFalse((dest/"unused.blend").exists())

    def test_does_not_invoke_binary_or_publish_with_bad_pins(self):
        for args in (dict(index_key="0"*64),dict(asset_key="0"*64),dict(asset="absent")):
            s=self.run_case([self.row],**args)
            self.assertNotEqual(s.returncode,0); self.assertNotIn("Command failed",s.stderr)
            self.assertFalse((self.d/"new.blend").exists())
    def test_reject_ambiguous_material_file_or_existing_output(self):
        s=self.run_case([self.row,dict(self.row,id="other")])
        self.assertIn("unique",s.stderr); self.assertFalse((self.d/"new.blend").exists())
        (self.d/"new.blend").write_bytes(b"keep")
        s=self.run_case([self.row]); self.assertIn("already exists",s.stderr)
        self.assertEqual((self.d/"new.blend").read_bytes(),b"keep")


if __name__=="__main__": unittest.main()
