# Surface on Linux: what the public commands actually do

From this source checkout on Linux x86_64, use `./blenderctl` (or `python3 -B tools/blenderctl/launcher.py`). Discovery lists both the original Windows actions and the local source commands. Check **host_supported** and **host_scope**, not the historical Windows test result. Discovery checks whether a file exists, not the actual Blender build. The fixed Blender workers check the real 5.3.0 build when they start.

```sh
./blenderctl discover --product surface --actions
./blenderctl surface describe
./blenderctl surface-local --help
BLENDER=/absolute/trusted/blender
LAYERS=/absolute/trusted/surface-layers
CORE=/absolute/trusted/surface-core
D="$(mktemp -d)"
S="$PWD/tools/surface_workflow/layers/sheen.json"
./blenderctl surface-local author-new --request "$S" --expected-sha256 "$(sha256sum "$S" | cut -d' ' -f1)" --layers "$LAYERS" --blender "$BLENDER" --output "$D/sheen.blend"
python3 -B skills/blender-material-authoring/scripts/tile_fields.py filament "$D/inputs" --width 512 --metres .24
R="$D/inputs/maps.json"
./blenderctl surface-local maps-new --request "$R" --expected-sha256 "$(sha256sum "$R" | cut -d' ' -f1)" --blender "$BLENDER" --output "$D/metal.blend"
```

- **New layered material**: `author-new` compiles a pinned `surface.layers` request using the trusted ELF and builds an editable layered sample on a new UV sphere. A second Blender reopens the candidate without its staging PNGs. It does not edit the mesh or material in an existing project.
- **New editable UV material from PNGs**: `maps-new` takes the `maps` mode of `surface.tile.v1` only. It uses the actual upstream shader builder and scalar finish controls. Source PNGs must have direct absolute paths and hashes. It checks bytes, PNG chunks/CRC and bounded scanline decode, dimensions and channel roles before Blender. Ordinary opaque, noninterlaced 8/16-bit PNGs with IDAT and standard sRGB/gAMA/cHRM/pHYs metadata are supported; no text, ICC or animated image chunks. At most 4096 pixels per axis, 20 Mi texels across inputs, 64 MiB per PNG and 160 MiB total. No unbounded studio, end projections, relief, micro layers or coordinate changes. This command uses only the maps/material parameters; it does not render preview/engine requests or bake geometry. After packing, all staged source PNGs are removed before a separate Blender process reopens the new file, checks the exact PNG bytes, sRGB vs Non-Color, active UV, OpenGL +Y node connection, independent AO if present, and edits/restores the actual gain pins.
- **New editable mask PNG**: `./blenderctl surface-local mask-new --core "$CORE" --request /absolute/paint.json --expected-sha256 DIGEST --output "$D/edited.png"`. Use the [documented stroke brush parameters](../tools/surface_workflow/strokes/README.md) in a `surface.strokes.v1` **paint** body with direct POSIX paths. Both the original 8/16-bit grayscale PNG and any protection PNG must be digest-pinned. Set `undo` to the stroke IDs to omit; to reverse an edit, replay against the *original* source into another new output. The native process computes twice and compares data and actual file hash. It cannot accept legacy job receipts, patch an existing image or write to a .blend.
- **New periodic projection:** [periodic-bake-new](LINUX-PERIODIC-GRID.md) projects a small pinned numeric height field onto a new UV quad (five Cycles channels plus measured pixel-centre geometric height), packs six maps, and checks them from another Blender. No user project is opened.
- [Curved mesh-pair projection](LINUX-MESH-PAIR.md) uses a supplied high mesh and the matching UV-bearing low, and returns packed geometric normal and AO.
- All five operations are explicit local source commands, not replacements for signed jobs, a sandbox around untrusted executable code, Windows transfer receipts or artistic sign-off. Provide only trusted native binaries. Inputs are held or copied using no-follow file descriptors, never arbitrary scripts. The destination is exclusively published after verification; an existing file is not replaced.

## Combined public routes on this source checkout

This candidate advertises 50 actions. Nineteen have Linux implementations: the metadata entry, sixteen local new-output or read-only operations, one existing-object Compose entry, and one multi-object Compose batch entry. The other 31 are original Windows-managed actions: none should be run as a Windows job on Linux. See the per-function comparison below for the limits of the supported alternatives.

The Linux native and tile workflows both check out the same candidate commit
and record its revision with their generated evidence. The native job builds
and installs the extension ZIP into a disposable profile, invokes its actual
catalog operators and reopens a material after the source catalog is removed.
It also tests a two-object sequence bound to its inputs, not a managed batch.
These are source-candidate qualification tests, not installation on an
artist's production setup, hardware GPU certification, or release/merge.

## Managed Windows actions on Linux

Only `surface describe` returns local interface metadata. The other 31 original actions (`inspect, plan, run, verify, observe, accept, lookup, recover, export, rebuild, transfer, transfer-status, transfer-recover, portable, portable-check, batch-plan, batch, batch-status, batch-recover, reuse, assembly-export, assembly-receive, inspection, recipe, procedural, strokes, revision-check, tile-finish, tile-direction, tile-retrieve, tile-bake`) return structured **UNSUPPORTED** before loading Windows modules, dereferencing a project or creating job state. This is **not** a successful run of those operations. The Windows ledger, locks, acceptance and protected transfer code are unchanged. The Linux add-on's built-in-library assignment and editable finish export are separate from a managed `tile-retrieve`/`tile-finish` job. The [CPU projection test](../scripts/linux_native/periodic-projection.md) proves actual selected-to-active Cycles normal and AO on a fixed synthetic high mesh, not arbitrary existing-project bake support.

## Regression

```sh
SURFACE_TEST_CORE="$CORE" python3 -B scripts/linux_native/test_public_linux.py -v
python3 -B -m unittest discover -v -s tools/blenderctl/tests
```

The first test invokes actual checkout entry points from outside the repository. The Windows routing tests mock the Windows domain adapter; neither is a Windows integration or GUI test.

For one eligible existing mesh, use the separate [reviewed single-project Compose workflow](LINUX-PROJECT.md). It does not enable the Windows-managed dispatcher.

See [the full per-function comparison, including the 31 original actions](LINUX-FUNCTION-COVERAGE.md).

Use [read-only existing-object inspection](LINUX-OBJECT-INSPECTION.md) to diagnose a named artist mesh without creating or modifying a model.


## New bounded static assembly (Linux, independent portable result)

`surface-local assembly-export-new` accepts the original standard assembly export request fields (`file`, `expected_sha256`, `white`, `white_sha256`, `targets`, `resolution`). The bounded Linux route accepts 1–4 used slots, no partial coverage, modifier-free local static mesh/empty assemblies, square 64/128/256/512 maps, and only material graphs supported **both** by the original standard exporter and by `extract-slot-new`. No separate-height mode is included. Source and white must be distinct pinned, directly owned local files; all geometry, named UV, face-slot, object transforms and hierarchy must match. The output is a previously absent ZIP under a trusted private directory. Supply the trusted Blender executable and the Linux `surface-exchange` ELF (`--exchange-core`).

The original Blender-side assembly export workers and Rust map codec produce the standard `surface.assembly.v1` manifest and actual standard map PNGs. The ZIP additionally contains its exact white file, hierarchy witness and one existing `extract-slot-new` verified source archive per slot (preserved unmodified input PNG and native material graph, plus the source slot's separate receiver). The extra source archives are provenance attachments, not required during standard-map rebuild.

`surface-local assembly-receive-new` accepts `{"schema":"surface.local-assembly.v1","package":{"path":"<absolute zip>","sha256":"<trusted digest>"}}` and outputs a previously absent .blend. It validates bounded archive entries and digests without arbitrary extraction and uses the existing standard receiver to build and cold-reopen a self-contained copy of the included white. It preserves verified geometry, hierarchy and assigned slots; standard maps are flattened and are not the author's original layered shader history. The receiving side is not an author-attestation service. Inputs are copied before Blender runs, and the publisher never overwrites a destination. Source bytes are checked again at publication; this Linux copy route does not substitute for the original Windows write-denying transaction or managed job authorization. No production publish, partial exchange, arbitrary animation/modifier stack, UV repair, 4K assembly, or unrestricted artist-file support is implied.

For native layers on multiple meshes consult [checked Compose batches](LINUX-COMPOSE-BATCH.md). To check two versions of received maps and an untouched area see [measured revision comparison](LINUX-MAP-REVISIONS.md). Neither route changes an old managed job.

For trust-bounded cross-mesh native grip materials: [four real preparation, creation, status and recovery routes](../skills/blender-material-authoring/references/linux-grip-rebind.md). Use the Linux job only; it does not import or resume Windows transactions.

The matching [portable package workflow](../.github/workflows/linux-portable-runtime.yml) builds a new x86_64 package including the eight native ELF tools, CPython 3.12 vendor modules, extension, skill and manifest. A separate worker without source checkout relocates the package, makes its tree read-only and tests it on new data. CPython 3.12, compatible system libraries and the fixed official Blender 5.3 remain host prerequisites; existing in-flight jobs cannot be relocated.
