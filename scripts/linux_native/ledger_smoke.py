# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify Linux job locks across real processes and exclusive state publication."""
from pathlib import Path
import os
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
ENV = repr(str(ROOT / "tools"))
sys.dont_write_bytecode = True
sys.path.insert(0, str(ROOT / "tools"))
from surface_workflow.jobs import lock, read, write

PROBE = f"""import sys
sys.path.insert(0, {ENV})
from pathlib import Path
from surface_workflow.jobs import Failure, lock
try:
    with lock(Path(sys.argv[1])):
        print("acquired")
except Failure as exc:
    print(exc.code)
"""


def main():
    with tempfile.TemporaryDirectory(prefix="surface ledger 测试-") as d:
        from project_cli import register_root
        register_root(Path(d),"plan")
        os.environ["SURFACE_PRIVATE_COMPOSE_JOBS"]=d
        root = Path(d)/"surface"
        root.mkdir(mode=0o700)
        owner = root / "owner.lock"
        with lock(owner):
            probe = subprocess.check_output([sys.executable, "-B", "-c", PROBE, owner], text=True)
            assert probe.strip() == "CONFLICT", probe
        probe = subprocess.check_output([sys.executable, "-B", "-c", PROBE, owner], text=True)
        assert probe.strip() == "acquired", probe

        state = root / "state.json"
        write(state, {"phase":"registered"})
        try:
            write(state, {"phase":"unexpected"})
        except FileExistsError:
            pass
        else:
            raise RuntimeError("Overwrote current state")
        assert read(state) == {"phase":"registered"}
        assert not list(root.glob("*.tmp"))
        write(state, {"phase":"verified"}, replace=True)
        assert read(state) == {"phase":"verified"}

        indirect = root / "redirect.lock"
        indirect.symlink_to(owner)
        try:
            with lock(indirect):
                raise RuntimeError("Followed a symlink lock")
        except OSError:
            pass
        print("PASS: cross-process exclusive lock, release, atomic no-replace/replace, symlink rejection")


if __name__ == "__main__":
    main()
