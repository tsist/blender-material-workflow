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

## Work on an existing local .blend and keep review-gated commits

Use a private mode-0700 directory on a local Linux filesystem which supports flock and hard links. The existing project must be a direct absolute path. Start from [plain v2 Compose](project_smoke.py): choose a single eligible mesh target with a named UV, an empty slot, native layer inputs and a source digest. The full worker checks identity, cold reopens the candidate, and preserves unrelated assets. The source stays unchanged.

```sh
JOBS="$PWD/surface-private-jobs"
mkdir -m 700 "$JOBS"
CLI="scripts/linux_native/project_cli.py"
CORE="$PWD/build/linux/release/surface-core"
# Keep these first four arguments for each action.
python3 -B "$CLI" --jobs "$JOBS" --core "$CORE" --blender "$BLENDER" plan /absolute/request.json
python3 -B "$CLI" --jobs "$JOBS" --core "$CORE" --blender "$BLENDER" run glaze /absolute/returned/plan.json PLAN_SHA256
python3 -B "$CLI" --jobs "$JOBS" --core "$CORE" --blender "$BLENDER" lookup glaze
python3 -B "$CLI" --jobs "$JOBS" --core "$CORE" --blender "$BLENDER" observe glaze
# Review the 5 observation images. Save the returned review record with decision=accept and your notes.
python3 -B "$CLI" --jobs "$JOBS" --core "$CORE" --blender "$BLENDER" accept glaze RECEIPT_SHA256 /absolute/review.json
# Alternatively, close a verified but uncommitted candidate. It and its evidence remain locally.
python3 -B "$CLI" --jobs "$JOBS" --core "$CORE" --blender "$BLENDER" cancel glaze RECEIPT_SHA256
```

`run` is synchronous. `lookup` reads stable state; `verify` repeats the independent reopen. `cancel` closes a verified, unaccepted candidate, not a running Blender process. Current scope: one v2 Compose candidate using native layers and no external maps or grip, Cycles CPU review and guarded branch commit. No batch, transfer/snapshot APIs, EEVEE, production recovery or Windows Job Object behavior is claimed here.

Integration tests:

```sh
python3 -B scripts/linux_native/ledger_smoke.py
python3 -B scripts/linux_native/project_smoke.py --blender "$BLENDER" --core "$CORE"
```

### Two targets in the same scene, without the Windows batch runner

Use the same project CLI to chain two independent mesh targets. Before writing, plan each target against the starting file to catch missing objects, busy slots or bad recipes. Then run the first request and take `data.receipt.candidate` and `data.receipt.candidate_sha256` from its response. In the second request set `source` and `expected_sha256` to that candidate and its digest, keeping the second object's name, slot, unused material name and named UV in that request. Replan so the second plan binds the actual candidate rather than the starting file.

```sh
# Previews first; neither writes a candidate. Use the flags from the preceding section.
project() { python3 -B "$CLI" --jobs "$JOBS" --core "$CORE" --blender "$BLENDER" "$@"; }
project plan /absolute/first.json
project plan /absolute/second.json
project run first /absolute/first/plan.json FIRST_PLAN_SHA256
# Save updated source + expected_sha256 in second-on-candidate.json, then plan it.
project plan /absolute/second-on-candidate.json
project run second /absolute/second/plan.json SECOND_PLAN_SHA256
project verify second
```

Keep the original and both stage receipts. Review or deliver the second candidate only after both assigned materials and untouched objects are verified. If the second edit fails, the first candidate remains a checkpoint; this is a sequence, not an all-or-nothing multi-slot batch. Neither run advances a branch head without the separate review and accept actions.

```sh
python3 -B scripts/linux_native/sequence_smoke.py --blender "$BLENDER" --core "$CORE"
```

The smoke test uses the actual project CLI twice, reopens the final project and checks two different assigned materials plus a third protected object. It also checks replay, rejection of an unknown target, and unchanged hashes for the source and intermediate candidate.
