# Surface Workflow 0.8.0 verification

## Scope

The development workstation used Windows x64, Blender 5.3.0 build 02f0899d78e3 and Rust MSVC. The 28 actions in the registry describe this Surface build. Per-action notes summarize local trials, whose private scenes and receipts are excluded from this repository. The public launcher and static review renderer have a separate test scope.

Four whole-object checks used two-slot meshes in Cycles and EEVEE. Authoring and clean reconstruction differed by at most one RGB8 level per channel within each engine for these four checks. The complete development set comprised 68 pairs and two native-only renders. Two additional 384-pixel EEVEE comparisons were returned for softer grains after hybrid reconstruction. Both 512 and 2048 maps showed the effect.

The synthetic tests check data integrity and repeatability. Real-time game performance, engine-specific compression, mip filtering, UDIM, transparent interchange and final art direction need separate evaluation. A verified receipt does not constitute art approval or permission to publish.

## Standalone checkout

- The Windows build produced four native executables from the locked Cargo manifests. Local test runs covered 55 Rust tests across eight manifests, 25 Python tests and 15 CLI tests. The CLI suite checks all 28 routes and argument handling. See [test commands](../CONTRIBUTING.md).
- A generated ten-image example ran through inspect, plan, run, cold verification and observation. A separate no-UV sample ran through procedural planning, creation, independent reopen and both review engines.
- A two-slot, 12,288-face sample used separate height and normal data. Export, a copied white mesh and map-only receive, cold reopen, paired capture and verification produced four pairs. All eight RGB frames matched the corresponding workstation renders pixel for pixel. Within each pair, native versus reconstructed peak RGB8 differences were 13 (Cycles) and 3 (EEVEE) in the full view, and 1 in both close-ups. This targeted height test is separate from the four whole-object reviews above.
- The static renderer is limited to the controlled inspection scene. General production scenes, animation and arbitrary modifiers are outside this profile. The CLI and render paths were tested on the specified Blender build. CI exercises the source and packages without launching Blender.

### Distribution

The build scripts under individual development modules and old trial runners describe workstation-specific tests. Use the root build script, launcher, [skill](../skills/README.md) and [fixture](../tools/surface_workflow/README.md#从头跑一次) for this checkout. The optional Blender ZIP contains the read-only audit command. The skill package includes its own installer. Project binaries and local service configuration are excluded.
