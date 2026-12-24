# Linux: apply an editable layered coating to an existing mesh

This is the **0.9 source port** of the single-project Linux Compose workflow in
[#7](https://github.com/tsist/blender-material-workflow/pull/7), not a replacement
for Windows batch, transfer, or arbitrary project editing. Check out this same
source for every call. Source images must be generated/internal or ordinary FILE images with a single nonempty packed file; image sequences, movies and UDIMs are not supported, even when packed. Use trusted Blender 5.3.0 (build 02f0899d78e3), its
matching native Linux surface-core, a trusted self-contained metre-scale project,
an eligible mesh and an explicitly named UV, and a plain v2 Compose request.
A complete disposable example is in [project_smoke.py](../scripts/linux_native/project_smoke.py).

Start with a **new empty mode-0700 directory**, not an existing project or an old
ledger. No other software should write there. Linux local storage must support
advisory locks and exclusive hard-link publication. The directory is bound to
its own identity: copying an old state tree is not a migration or recovery.
The source, including other objects, is preserved. Only the candidate gets a
new material. This route does not open a display, publish to an asset library,
or authorize decision-making on another person's behalf.

```sh
JOBS="$(mktemp -d)"
project() { ./blenderctl surface-project --jobs "$JOBS" --blender "$BLENDER" --core "$CORE" "$@"; }
project plan /absolute/request.json
project run glaze /absolute/returned/plan.json PLAN_SHA256
project verify glaze
project observe glaze
# Inspect all five PNGs, then use the observation-bound review and a real decision.
project accept glaze RECEIPT_SHA256 /absolute/review.json
# Or cancel a verified, unaccepted candidate; the original/evidence stay intact.
# project cancel glaze RECEIPT_SHA256
```

Use `lookup` for the existing state and `verify` for an additional independent
Blender process. The ordinary plan accepts analytic layers only. For one restricted PNG mask, use the explicit method below. Other external image inputs,
grip masks, saved unrelated directories, running-job cancellation, transfers,
batch, arbitrary project baking, GPU and interactive GUI are not qualified.
The other Windows-managed public actions remain unsupported on this host.
`project_smoke.py` uses a labeled test-only decision to check receipt binding.
It is not a production visual approval.

With a base layer only, the fifth diagnostic is **base_color.png**, not coverage.
With a cover layer, **weight.png** shows a real graph weight (the first named `W:` output, or grip when present) under Raw. It is distinct from the PBR roughness image. The CI repeats the complete workflow on a known two-color coating with two roughness values and compares the two weight levels against roughness at the **same interior pixels**; the graph check traces the actual weight to both mixers.

## One explicitly pinned grayscale coating mask

`surface-project ... plan REQUEST.json` continues to reject external maps. For a
registered two-layer existing-object coating only, use
`surface-project ... plan-mask /absolute/request.json SHA256_OF_REQUEST`.
Declare one grayscale 8- or 16-bit PNG in `edit.layers.recipe.images`, with its
own SHA-256, the same UV and registration, a single Non-Color R binding to
`<overlay>.coverage`, and its direct absolute filename in `edit.layers.paths`.
The source must be an ordinary static non-interlaced grayscale PNG (1–4096 px
per axis, at most 40 MiB; IHDR/IDAT/IEND only). Use no empty or unresolved maps.

Only this explicit command reads and snapshots the mask. The packed source
project stays untouched. The private job directory binds read-only copies of
the request and PNG to this particular registration; run/observe/review use the
snapshots even if the artist's original is unavailable. A changed or foreign
snapshot is not a replacement. Other galleries, packed colour maps, arbitrary
shaders, retouch or original protected Windows jobs are not enabled.
