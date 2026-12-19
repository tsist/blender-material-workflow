# Surface on Linux x86_64: build and author

Use a Linux x86_64 checkout, Python 3, a native Rust 2024-edition toolchain plus a C linker, and Blender 5.3.0. Tested with Rust/Cargo 1.100.1 and Blender build `02f0899d78e3`. Run the commands below from the repository root. The first Cargo build fetches the locked dependencies; add `--offline` to reuse a populated Cargo cache without fetching.

```sh
python3 -B scripts/linux_native/build.py --target-dir "$PWD/build/linux" --test
LAYERS="$PWD/build/linux/release/surface-layers"
BLENDER="/absolute/path/to/blender"
python3 -B scripts/linux_native/author.py --blender "$BLENDER" --layers "$LAYERS" \
    tools/surface_workflow/layers/sheen.json "$PWD/new-sheen.blend"
python3 -B scripts/linux_native/smoke.py --blender "$BLENDER" --layers "$LAYERS"
```

The build compiles the core, layers, exchange, portable, rebind, lineage, grip and catalog crates as native ELF binaries. The author command receives a `surface.layers` request and creates a new UV sphere carrying editable Blender material nodes. The recipe supplies the target, UV, layers, channels and image registrations; see [examples](../../tools/surface_workflow/layers/). For a registered texture use a direct absolute local PNG path in `paths`. Each input is copied into a private staging area and its digest must match the declared value.

The command stages the project with factory settings and packed images, removes staged image inputs, then checks the reopened file in a second Blender process. It publishes a new file only after the assigned material, compiled contract, consumers and active node graph pass the repository inspector. The JSON receipt identifies the channels, layers, registered map count and recipe digest. An existing destination is never replaced.

The smoke test covers the two-layer sheen recipe, a registered PNG packed into a new material, a changed source image, and refusal to overwrite a previous output. All test data is temporary. These commands qualify this source authoring path, not the Windows production job runner, rendering, exchange delivery, Linux GPU support or the appearance of a production asset.
