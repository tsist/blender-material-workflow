# Surface on Linux x86_64: build and author

Use a Linux x86_64 checkout, Python 3, a native Rust 2024-edition toolchain plus a C linker, and Blender 5.3.0. Tested with Rust/Cargo 1.100.1 and Blender build `02f0899d78e3`. Run the commands below from the repository root. The first Cargo build fetches the locked dependencies; add `--offline` to reuse a populated Cargo cache without fetching.

```sh
python3 -B scripts/linux_native/build.py --target-dir "$PWD/build/linux" --test
LAYERS="$PWD/build/linux/release/surface-layers"
BLENDER="/absolute/path/to/blender"
python3 -B scripts/linux_native/author.py --blender "$BLENDER" --layers "$LAYERS" \
    "$PWD/tools/surface_workflow/layers/sheen.json" "$PWD/new-sheen.blend"
python3 -B scripts/linux_native/smoke.py --blender "$BLENDER" --layers "$LAYERS"
```

The build compiles the core, layers, exchange, portable, rebind, lineage, grip and catalog crates as native ELF binaries. The author command receives a `surface.layers` request and creates a new UV sphere carrying editable Blender material nodes. The target is always a new UV sphere: this command cannot read or assign materials to existing projects. The trusted local recipe supplies UV, layers, channels and image registrations; see [examples](../../tools/surface_workflow/layers/). For a registered texture use a direct absolute local PNG path in `paths`. Each input is copied into a private staging area and its digest must match the declared value.

The command stages the project with factory settings and packed images, removes staged image inputs, then checks the reopened file in a second Blender process. It publishes a new file only after the assigned material, compiled contract, consumers and active node graph pass the repository inspector. The JSON receipt identifies the channels, layers, registered map count and recipe digest. An existing destination is never replaced. Supply absolute paths to a trusted Blender binary, this build’s layer compiler, the recipe and a new output in a private directory. The recorded request digest identifies bytes consumed; it is not a user-provided expected-digest pin. Direct Rust tools accept trusted local input and scheduler-owned private staging, not adversarial shared directories. On Linux, coverage PNGs are opened relative to held, directly traversed directory descriptors using procfs; no fallback disables those checks.

The smoke test covers the two-layer sheen recipe, a registered PNG packed into a new material, a changed source image, and refusal to overwrite a previous output. All test data is temporary. These commands qualify this source authoring path, not the Windows production job runner, rendering, exchange delivery, Linux GPU support or the appearance of a production asset.

### 0.9 tile images on Linux

The standalone skill can prepare local PNG recipe variants, without invoking the
Windows job runner or opening a project. From this checkout (Python and NumPy):

    python3 -B skills/blender-material-authoring/scripts/tile_fields.py filament /absolute/new/maps --width 512 --metres 0.24
    python3 -B skills/blender-material-authoring/scripts/tile_variant.py /absolute/export/manifest.json /absolute/new-request.json --expected-sha256 YOUR_TRUSTED_DIGEST --profile uv
    python3 -B scripts/linux_native/test_variant.py -v

The first command produces procedural PNG inputs and a maps request, **not** an
export/finish manifest, a high-to-low normal bake, or AO. For the second,
provide an actual exported tile/panel manifest and its canonical sibling PNGs.
The variant checks each map's exact digest and header from the same
descriptor, and atomically creates a new JSON file; it neither locks the
original files for other jobs nor authorizes their later use. The consuming
job must check the digests again. The full Studio tile-bake, finish, retrieve,
and projection job routes are **not** ported by this change. Native Linux
tools in CI are unsigned build artifacts from a specific run, not a Blender
extension, production release, or an approval to modify existing scenes.

The native adapter and build paths are based on the repository's
[earlier Linux port](https://github.com/tsist/blender-material-workflow/pull/6);
this revision exercises them against the 0.9 source tree.
