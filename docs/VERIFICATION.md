# Surface Workflow 0.10.0 verification

## Authoring and distribution

Windows x64, Blender 5.3.0 build `02f0899d78e3`, PowerShell 7 and Rust MSVC. A clean local checkout using the locked dependencies passed 61 Rust tests and 120 Python tests (15 CLI, 25 existing Surface and 80 tile tests). Discovery lists 33 actions. The native core advertises `tile_author = 1`. See [test commands](../CONTRIBUTING.md).

- The [generated example](../scripts/example_author.py) changed 2,644 pixels in each of base color and roughness when hiding the disk. Both seam samples passed, no protected pixels changed, and restoring it reproduced the original four-map manifest.
- The validated 24-file extension ZIP was unpacked and loaded in a separate Blender window. Simulated Blender events selected the disk from both edges and in the 3 × 3 view. Cancelling, enlarging the selection, building a candidate, rejecting a stale edit and recovering the latest path all worked. The new manifest matched the CLI result. A second layered sample also matched its four reference images and connection guide. The source files remained unchanged. File paths were passed directly to Blender operators, so these checks exclude the OS file chooser.
- The standalone skill installer copied 34 skill files and rejected a repeat installation without changing the destination.
- The synthetic filament example produced 30 native versus reconstructed pairs across Cycles and EEVEE and reopened the material with packed images. Independent candidate retrieval restored the controls, while pointing it at the configured default pack was rejected.

The screenshots and examples use generated inputs. The tests do not establish recovery of unknown layers from flattened images, unique edits to one occurrence on a repeating mesh, or matching appearance in external renderers. GitHub CI checks source and packaging separately from the local Blender trials.

## Historical verification for Surface Workflow 0.9.0

### Distribution checks

Windows x64, Blender 5.3.0 build `02f0899d78e3`, PowerShell 7, Python 3.13 and Rust MSVC. Discovery lists 32 synchronous actions. The separate native core retains its own version. [Test commands](../CONTRIBUTING.md) cover 55 Rust tests across eight manifests, 25 existing Python tests, 53 tile tests and 15 launcher tests.

- The standalone checkout exercised `tile-bake`, `tile-finish`, `tile-retrieve` and `tile-direction` on a synthetic 128 × 64 input. Independent material append and map-only rebuilding produced 15 pairs per renderer. Maximum channel difference was one RGB8 level in this trial.
- The isolated Blender extension loaded from the 19-file release archive, assigned and reused the sample, exported current values, restored controls, rejected unsupported graph edits and unregistered. Separate scalar edits at 1.5 and 0.5 were checked to within half a 16-bit step. The full edited PNG set was also independently received through the maps workflow.
- A two-light experiment compared changes in UV, mapping and anisotropy. Switching anisotropy off changed Cycles highlights. This EEVEE configuration showed no meaningful directional response. Direction tests check setup and output, not the material's identity.
- The example script provides a different synthetic sample. Set `SURFACE_BUILTIN_LIBRARY` for a custom CLI pack. Test production materials under their own intended lighting and physical dimensions.

### Production observations

The local authoring process compared six standalone materials in 204 matched view pairs across Cycles and EEVEE. Independent Maya 2027.3 / Arnold 7.5.2 tests used individually specified native commands and the map instructions. The main renders consumed 48 of the 73 supplied channels. Remaining maps were auxiliary or alternate inputs. These observations inform the [case studies](../skills/blender-material-authoring/references/material-evidence.md). Production textures, source scenes and audit receipts are private. The standalone distribution was tested with synthetic fixtures. No claim is made for runtime game performance, manual GUI drag-and-drop, exact cross-renderer pixels or animation.

## Historical verification for Surface Workflow 0.8.0

### Previous scope

The development workstation used Windows x64, Blender 5.3.0 build 02f0899d78e3 and Rust MSVC. The 28 actions in the registry describe this Surface build. Per-action notes summarize local trials, whose private scenes and receipts are excluded from this repository. The public launcher and static review renderer have a separate test scope.

Four whole-object checks used two-slot meshes in Cycles and EEVEE. Authoring and clean reconstruction differed by at most one RGB8 level per channel within each engine for these four checks. The complete development set comprised 68 pairs and two native-only renders. Two additional 384-pixel EEVEE comparisons were returned for softer grains after hybrid reconstruction. Both 512 and 2048 maps showed the effect.

The synthetic tests check data integrity and repeatability. Real-time game performance, engine-specific compression, mip filtering, UDIM, transparent interchange and final art direction need separate evaluation. A verified receipt does not constitute art approval or permission to publish.

### Previous standalone checkout

- The Windows build produced four native executables from the locked Cargo manifests. Local test runs covered 55 Rust tests across eight manifests, 25 Python tests and 15 CLI tests. The CLI suite checks all 28 routes and argument handling. See [test commands](../CONTRIBUTING.md).
- A generated ten-image example ran through inspect, plan, run, cold verification and observation. A separate no-UV sample ran through procedural planning, creation, independent reopen and both review engines.
- A two-slot, 12,288-face sample used separate height and normal data. Export, a copied white mesh and map-only receive, cold reopen, paired capture and verification produced four pairs. All eight RGB frames matched the corresponding workstation renders pixel for pixel. Within each pair, native versus reconstructed peak RGB8 differences were 13 (Cycles) and 3 (EEVEE) in the full view, and 1 in both close-ups. This targeted height test is separate from the four whole-object reviews above.
- The static renderer is limited to the controlled inspection scene. General production scenes, animation and arbitrary modifiers are outside this profile. The CLI and render paths were tested on the specified Blender build. CI exercises the source and packages without launching Blender.

### Distribution

The build scripts under individual development modules and old trial runners describe workstation-specific tests. Use the root build script, launcher, [skill](../skills/README.md) and [fixture](../tools/surface_workflow/README.md#从头跑一次) for this checkout. The optional Blender ZIP contains the read-only audit command. The skill package includes its own installer. Project binaries and local service configuration are excluded.
