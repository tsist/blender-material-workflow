# Nonperiodic, single high-to-low geometry projection

This is a separate, source-checkout Linux action on trusted geometric files. It
uses the actual supplied UV-bearing low mesh as the target, not a plane made
by substituting the filename. Source OBJ files and their permissions do not
change. Neither a Windows protected job, an arbitrary .blend, any shader code
nor a production scene is opened. Use this exact checkout and pinned Blender
5.3.0. No hardware GPU or display is required; the tests use Cycles CPU.

```sh
./blenderctl surface-local mesh-pair-bake-new \
  --request /absolute/private/pair.json --expected-sha256 REQUEST_SHA256 \
  --blender /absolute/trusted/blender --output /absolute/private/new-pair.zip
```

Request: `{"schema":"surface.mesh-pair.v1","low":{"path":"/abs/low.obj","sha256":"..."},"high":{"path":"/abs/high.obj","sha256":"..."},"resolution":256,"samples":48,"cage_m":0.014,"ray_distance_m":0.035,"shading":"smooth"}`.
Specify real distances for the particular pair; the example distances belong
only to the included test panel. Inputs must use metres, common world
coordinates and one connected smooth triangle/quad mesh per file. Low OBJ
uses direct positive `v/vt` indices on **one continuous full unit-square UV
disk** with consistent positive orientation (no overlap, mirrored faces, UV
islands, holes in the UV chart, or tiled images). High OBJ has positions and
faces only; material references, custom normals, texture libraries and
scripts are not read. This narrow first route does **not** qualify general
production assemblies. 128, 256, 512, 1024, 2048 and 4096 are accepted full-chart sizes. For 4096 the host must
provide at least 5 GiB available RAM (respecting any cgroup limit) and 5 GiB
free storage for the private new output. At 2048 the corresponding floors are 3 GiB of memory and 4 GiB of disk; smaller sizes use 2 GiB and 3 GiB. A separate 25-minute worker limit
applies to the 4K bake. All sizes use real geometry and the same coverage
barrier. A permitted size is not a passing result: review the exact commit
workflow and its full-resolution outputs.

A real selected-to-active white coverage pass must hit every texel before
normal and AO can be delivered. The transparent, open/absent silhouette is
never home-filled. Blender's +X/+Y/+Z tangent normal and geometric AO are
written as linear PNG16. The Blender receiver uses an OpenGL normal map on
its original low UV, and retains AO independently, not multiplied into
base colour. All loose OBJs and PNGs are removed from the worker's staging
before a second offline Blender opens the packed low .blend. Only then is
the new ZIP exclusively published with source digests, coverage, bake data,
reopen proof and actual receiver. No original file is replaced.

The public qualification uses an open cylindrical curved panel with a deep,
directional groove and a localized bump; the separate constant-radius
reference and a displaced/high-mesh miss are controls. See the actual
workflow outputs for the separate 256 flat/groove controls and 512/4096
real groove bakes at 48 samples. The latter retains the same +Y, AO and full
coverage requirements; its flat comparison is the 256 reference, not a second
4K bake. See time, memory and free storage in the runner results, as well as
pixel angular error, true +Y vs reversed-G comparison,
AO in the valley and shoulders, and checks of both original OBJ inputs.

For 2–16 positive, separated, pixel-aligned rectangular charts, see the separately opted-in [UV atlas request](LINUX-MESH-PAIR-ISLANDS.md). Its supported sizes are independent of the 4K full-disk test.


Measured on the pinned public 5.3.0 Linux CPU build (2 threads, 48 samples):
the single-chart groove projected all 262,144 texels at 512 and all
16,777,216 texels at 4096. The 4K bake took 393.292 s in this runner; peak
child RSS was 4,226,568 KiB (not a speed promise). Reopening compared both
packed 4K images with the original linear 16-bit samples, all pixels, with
less than 0.002 sample-code difference. Analytic tangent-normal error at
4K was median 0.0703°, 95th percentile 1.0057°; negating green increased
the groove median to 39.94°. Median groove-floor AO was 0.958, shoulders
and the flat comparison 1.0. [Exact run and downloadable original sample](https://github.com/tsist/blender-material-workflow/actions/runs/51487954105).
This does not qualify irregular/UDIM atlases, hard normals, arbitrary artist
projects, AO compositing into base colour, or any production MU scene.
