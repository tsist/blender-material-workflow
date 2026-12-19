# SPDX-License-Identifier: GPL-3.0-or-later
"""Build the Surface native binaries with their checked-in Cargo lockfiles."""
import argparse
import os
from pathlib import Path
import platform
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
CRATES = ("native", "layers/native", "exchange", "portable", "rebind/native", "lineage/native", "grip/native", "catalog/native")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--target-dir", type=Path, required=True, help="Dedicated Cargo build directory")
    p.add_argument("--test", action="store_true")
    p.add_argument("--offline", action="store_true")
    args = p.parse_args()
    if sys.platform != "linux" or platform.machine() != "x86_64":
        p.error("Expected Linux x86_64")
    if os.environ.get("CARGO_BUILD_TARGET"):
        p.error("Use a native Linux toolchain; unset CARGO_BUILD_TARGET")
    for crate in CRATES:
        manifest = ROOT / "tools" / "surface_workflow" / crate / "Cargo.toml"
        flags = ["--release", "--frozen" if args.offline else "--locked",
                 "--manifest-path", str(manifest), "--target-dir", str(args.target_dir.resolve())]
        subprocess.run(["cargo", "build", *flags], check=True)
        if args.test:
            subprocess.run(["cargo", "test", *flags], check=True)
    print("Native release directory:", args.target_dir.resolve() / "release")


if __name__ == "__main__":
    main()
