# Surface 0.9.0 on Linux: actual capabilities, not command-count parity

Use `./blenderctl discover --product surface --actions`. Of 50 entries, nineteen are
host-supported: metadata (`surface.describe`), three new material/mask tools
(`author-new`, `maps-new`, `mask-new`), `periodic-bake-new`, `mesh-pair-bake-new`, `inspect-object`, `extract-slot-new`, `catalog-apply-new`, `portable-slot-check`, `assembly-export-new`, `assembly-receive-new`, the checked grip preparation/new/status/recover routes, `revision-maps-check`, `surface-batch.compose`, and
`surface-project.compose`. All 31 legacy `blenderctl surface <action>` commands
below still reject Linux before writing a job. Use an alternate command only
in its documented input, output, and review scope. **No alternate reproduces
the entire original Windows job contract.**

Of the 31 old actions, the categories below are **6 scoped substitutes and 25 partial alternatives; no legacy action lacks a documented scoped alternative, but the original Windows contracts are not Linux operations**. Discovery counts are not a compatibility percentage.

### Practical substitutes within one qualified Linux job

Original Windows action | Linux source command | What can actually be used
---|---|---
`plan` | `surface-project ... plan /absolute/request.json` or `plan-mask REQUEST REQUEST_SHA` | One eligible mesh in an existing packed metre-based project, explicit UV and empty target slot; native layers, or exactly one registered 8/16-bit grayscale coverage mask. Produces a hash-bound plan in a new private, host-owned 0700 ledger. Arbitrary image recipes, grip and retouch are not admitted.
`run` | `... run ID PLAN PLAN_SHA` | Reviewable candidate in a private working copy; original file unchanged. Replay is bound to the same input/plan. Not an asynchronous batch, not arbitrary edits.
`verify` | `... verify ID` | Opens the exact candidate in a new offline Blender process, checks assigned graph, source topology, protected objects, and packed maps. A wrong candidate is not signed into a branch.
`observe` | `... observe ID` | Three CPU target-only views and two Raw diagnostics: roughness plus actual layer weight, or explicitly base colour when there is no cover layer. This is not a GUI viewport, hardware GPU or whole-scene look check.
`accept` | `... accept ID RECEIPT_SHA REVIEW.json` | Only a matching observation and explicit accept decision advance the original Linux branch; stale/damaged inputs reject. A test-only accept demonstrates the protocol, not artistic approval.
`lookup` | `... lookup ID` | Reads existing private Linux state/receipt, without creating an unknown request. Cannot query historical Windows jobs.

### Useful portions, not interchangeable protocols

Original action | Linux route and limit
---|---
`inspect` | The [Linux read-only inspector](LINUX-OBJECT-INSPECTION.md) reports all slots and actual shader graphs of one pinned, explicitly named local mesh; it does not enumerate the scene, certify external paths, or mean every Windows inspection result is reproduced.
`recover` | Same-request replay and recovery of the interrupted accept/head transition are tested. No general recovery/import of old ledgers or Windows work in flight.
`rebuild` | `surface-local maps-new` reconstructs an independent, packed material on a new UV sphere; not the original exchanged scene, object hierarchy or receipt.
`export` | [extract-slot-new](LINUX-SLOT-EXCHANGE.md) extracts actual packed PNGs and one supported native Principled material from one named artist slot into an exact library and independently reopened receiver. Not the Windows signed arbitrary scene, mesh and map exchange.
`portable`, `portable-check` | The new material exchange includes packed bytes and matching socket/UV proof after library and loose PNG removal; `portable-slot-check` separately rebuilds and compares another receiver from an independently hash-pinned material library/manifest, after loose images have been removed. No portable job identity, licence/distribution check or interchange handoff.
`reuse` | Installed extension catalog assignment/reuse and trusted catalogue receiver can recover a known editable tile material. Not arbitrary authored layer stacks onto another existing mesh.
`inspection` | Single-target five-view Compose evidence and review only, not manifest-driven whole-asset inspection.
`recipe`, `procedural` | `author-new` creates an editable layer graph on a new sphere; `surface-project` can apply UV analytic/registered coverage to one target. No production bulk compiling/saving stations or arbitrary UV-free mixed shaders.
`strokes` | `mask-new`: digest-pinned original/protection PNG, add/subtract stroke list, replay/undo and exact 8/16-bit PNG output. Does not overwrite the original, author Windows receipts or paint back into the artist's existing material.
`tile-finish` | Editable scalar controls plus tested real export of half roughness, conversion of original/changed map packages, and separate reopen. Not the complete managed finish/submit/accept job or arbitrary finishes.
`tile-retrieve` | Use the installed extension with a known library, a digest-pinned catalogue receiver on a fresh UV sphere, or [catalog-apply-new](LINUX-CATALOG-PROJECT-APPLY.md) for a precisely named slot of a supported self-contained static project; retain packed maps after source removal. Not arbitrary catalogues or a managed handoff.
`tile-bake` | `surface-local periodic-bake-new`: bounded numeric height grid to one quad and six packed maps, with +Y tangent normal, geometric AO and physically measured centre-ray height. Raw Cycles height is kept for comparison. A separate [geometric pair action](LINUX-MESH-PAIR.md) accepts one trusted, smooth high/low OBJ pair and publishes a packed low receiver plus true tangent normal and AO. Full single-island UV square and opt-in separated rectangular UV atlases are separate contracts; neither accepts arbitrary artist UV unwraps. Neither route replaces an arbitrary high/low artist .blend, managed Windows job, residual normal/displacement split or production bake authority. The separate paired-render test compares a real native vs reconstructed periodic material in actual Cycles CPU and EEVEE software OpenGL, not all materials, physical GPUs or other engines.
`tile-direction` | The Linux directional renderer compares 0/90/180 degree physical UV with a mapping-only counterexample. Cycles elongated reflections respond; EEVEE software OpenGL does **not** reproduce this anisotropic response. A fixed real 22-degree standing-seam sample also identifies correctly downhill, cross-slope and uphill streaks in the actual roughness signal. These are exactly scoped optical/material direction tests, not the original general Windows audit command.

`batch-plan`, `batch`, `batch-status`, `batch-recover` | [Linux Compose batch](LINUX-COMPOSE-BATCH.md) checks a single source, preflights the registered targets, produces one verified final candidate, and can resume an already verified native step without duplicating it. Only unique mesh objects with empty slot 0 and analytic ordinary layers; two targets tested, up to eight allowed; no recovery of an incomplete Blender write or Windows receipt.
`assembly-export`, `assembly-receive` | [Static exchange](LINUX-CLI.md) exports the shared white file, declared standard maps and per-slot original libraries, and independently reconstructs the scene on another Blender process. Limited to supported static local geometry, used unit-compatible slots and bounded square maps through 512; not arbitrary geometry, high resolutions or shader stacks.
`revision-check` | [Local revision comparison](LINUX-MAP-REVISIONS.md) verifies named slot geometry across the same white and two pinned artist projects, existing published map pixels, and an optional nonzero 8/16-bit protection mask. Not a recook of the author's graph, a look comparison, or legacy-job acceptance.
`transfer` | [Grip preparation/new](../skills/blender-material-authoring/references/linux-grip-rebind.md) reads actual native registered donor and recipient identities, validates an explicitly supplied face-corner chart and creates a candidate on a separate existing recipient. Limited to the specified constant-base native grip, bounded local meshes and complete 1:1 or centroid splits; not arbitrary material transfer or an old Windows receipt.
`transfer-status` | Reports only committed stages and checked file identities of this specific new Linux job. A live query cannot expose an unfinished candidate and cannot inspect another host's job.
`transfer-recover` | After a real interruption, requires the latest registered state digest, retains previous files and isolates partial outputs before running the missing suffix; verifies the final candidate in a separate process. No Windows-job recovery or loss of the original job directory is supported.


### How to verify this candidate

The Linux native and tile workflow check the exact same commit before running.
Use their separate fresh outputs for the extension ZIP install and real catalog
operators, two-object material assignment, 8/16-bit external coverage,
three-view evidence and roughness/weight, actual periodic six-map bake, edited
roughness export, independent map receivers and the 512-square rectangular
tile tests. Verify both workflow results and artifact revisions before marking
the combination usable. A separate actual Linux software-OpenGL/X11 window test
uses the original panel, category, thumbnails, assign/append, roughness control and
file picker, then reopens the editable result without the source. Windows live UI,
physical GPU and external engines remain separate qualifications. None of these tests
uses or modifies a production scene.
