# Fixed periodic projection qualification on Linux

From a trusted source checkout, point the test at Blender 5.3.0 Linux
(build `02f0899d78e3`):

```sh
python3 -B scripts/linux_native/test_periodic_projection.py --blender /absolute/path/to/blender --size 128
```

Use 128 or 256. Each invocation creates and prints a **new private temporary
directory**. It accepts no asset, external scene, textures, custom request,
existing destination, or user-selected Blender worker. The executable and
checkout must already be trusted. The script is for engineering qualification
only, not a production equivalent of the Windows job runner. The two-thread request
and 300-second timeout are not operating-system memory or process isolation.
If either stage fails, its temporary files are retained for diagnosis; those
partial outputs are not qualified deliverables.

1. A mathematical heightfield defines a 125 mm periodic tile. The high mesh
   spans three periods in each direction so the central receiver sees nearby
   repetitions at its borders. An independently flat surface is the negative
   control. No texture, normal or AO field is derived in advance.
2. The existing Surface `tiling.cycles` baker actually calls Blender Cycles
   selected-to-active passes, including full UV coverage, tangent +Y NORMAL
   and geometry AO. A single planar UV quad is the receiver. The existing
   producer builds a separate packed editable material library from the result.
3. A new offline, factory-startup Blender process gets the isolated library
   alone. The existing receiver checks packed bytes, color spaces, repeat
   settings, relative paths, normal convention and actual shader links. AO is
   retained as its own auxiliary map; it is not multiplied into albedo. No
   scene renders or previews are requested. A numerical check independently
   compares the decoded normal against analytic slopes and checks the dry
   geometry occlusion against the flat control and between peaks and troughs.
4. `bake.json`, `verification/metrics.json`, `verification/verified.json`, the project created solely
   for the fixture and `package/` (images, manifest and isolated material)
   remain in the printed directory. `make.log` and `verify.log` are separate.

This test does not prove arbitrary Blender scenes are safe to load, arbitrary
low meshes or UDIMs work, a production 4K map is acceptable, tile finish or
retrieve jobs work, or the Windows job transaction facilities are available on
Linux. The public Linux transaction entry's unsupported result is unchanged.
