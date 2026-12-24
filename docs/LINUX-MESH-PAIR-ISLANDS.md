# Explicit non-overlapping rectangular UV atlas for local geometric pair baking

This is an opt-in extension of the Linux data-only mesh-pair baker. It never
opens a user .blend, external script, arbitrary material or Windows managed
job. The old surface.mesh-pair.v1 contract retains its existing full single
disk and resolution checks; it does not accept split UVs.

Use the same discovered public CLI with **surface.mesh-pair.rect-islands.v1**
and add the explicit uv_padding_px field:

```json
{
  "schema": "surface.mesh-pair.rect-islands.v1",
  "low": {"path": "/absolute/local/low.obj", "sha256": "EXPECTED_LOW_SHA"},
  "high": {"path": "/absolute/local/high.obj", "sha256": "EXPECTED_HIGH_SHA"},
  "resolution": 512,
  "samples": 64,
  "cage_m": 0.014,
  "ray_distance_m": 0.035,
  "shading": "smooth",
  "uv_padding_px": 16
}
```

```sh
./blenderctl surface-local mesh-pair-bake-new --help
./blenderctl surface-local mesh-pair-bake-new --request /absolute/request.json \
  --expected-sha256 "$REQUEST_SHA" --blender /absolute/trusted/blender \
  --output /absolute/private/new-atlas.zip
```

The low mesh must have connected manifold geometric vertex fans and consist of smooth triangles/quads with positive
OBJ indices; it may reuse one geometric vertex at distinct UV corners only
through explicitly cut, fully split seam edges. Each island must be an
oriented topological disk with manifold vertex fans, simple convex rectangle
boundary, valid triangles across either quad diagonal, and no shared UV
vertices with other islands. Every boundary side must be covered once.
Positive triangle area and one-to-one rectangle boundary give a non-overlap
proof; all rectangles must be disjoint, axis aligned and aligned to whole
texel edges for the requested resolution. The supplied atlas is preserved,
not regenerated. The receiver retains the source geometry, exact corner UV
values, and marked actual seam edges.

This first opt-in contract accepts 2–16 rectangular islands at 128/256/512/4096
pixels and explicit 4–64 texel perimeter gutters; each pair of rectangles
must leave room for two gutters. It does not support concave free-form
islands, arbitrary unwrap, mirrored/tiled/stacked charts, UDIM, open seam
tips. The 4096 mode requires the same host/cgroup 5 GiB available memory and 5 GiB working storage at every worker stage as the single-island 4K route. The 4096 multi-island capability must pass its separate representative real bake; do not infer it from a 512 atlas or an independent single-island 4K test.

The UV topology proves a distinct pixel-centre domain. Even with zero margin,
Blender may conservatively rasterize boundary edges. To measure this, bake the
same low mesh alone with its unchanged UV, white EMIT, zero margin. Preserve
native-footprint.png and the separate actual high projection native-coverage.png
unaltered (16-bit). The native footprint must cover every geometric centre,
and extras may lie only one pixel adjacent to the proven real rectangle edge.
A successful native high projection must cover that calibrated footprint
exactly, including every valid centre. Record real fringe counts, direction
and coordinate bounds per island; reject any raw hit outside the footprint,
a missing centre or a footprint/high disparity. The derived coverage.png
certifies only actual high hits intersected with the independent centre domain.
It is not the unmodified native map, and no missing coverage is invented.
The host independently redecodes all three actual PNGs by scanline and
checks their relationship. Normal and AO are actual Cycles selected-to-active
passes at zero margin with their raw pixels unchanged; certified coverage.png
identifies valid samples, not the native conservative fringe or unassigned
texels. Blank texels are raw bake values, not missing hits. This is not an edge-dilation or mip-map filter safety guarantee;
if required for delivery, implement and validate a distinct gutter expansion
without modifying the actual coverage mask or claiming added geometry hits.

The archive records all three separately named coverage maps and the measured native fringe.
The new archive contains the low mesh with its original UV and packed actual
tangent-space OpenGL +Y normal and independent AO. The independent
reopen verifies the geometry, UV and seam signature and packed map hashes
with original OBJ and external PNG files absent. The uv-layout.json records
rectangles, exact expected count, reserved empty texels and true seam edges.
Reopening and geometric coverage prove a numerical contract, not an artistic
or renderer-specific acceptance of a production object.

The Blender 5.3 source [rasterizes triangle edges conservatively before filling the triangle](https://github.com/blender/blender/blob/v5.3.0/source/blender/render/intern/bake.cc#L755-L809), separately from requested bake margin. This explains why a zero-margin request is not proof of exact centre coverage. The independent native low-only footprint and original high projection are retained and compared for this reason.


The representative 4096 atlas test uses the same source geometry and UV
rectangles as the validated 512 fixture. Their texel rectangles are
[256,256,1792,3840] and [2304,256,3840,3840], with a 64-texel explicit
gutter requirement. All 11,010,048 centre-domain pixels must be actual high
hits; 5,767,168 texels are unassigned. The two native coverage maps and
certified mask are verified streaming by scanline, and the receiver and
normal/AO are independently checked. Use a previously measured 512 flat
atlas as the negative texture reference; only one heavy 4096 relief sample
is required for this bounded qualification.

At 512 the [pinned official build](https://github.com/tsist/blender-material-workflow/actions/runs/51490526744) reported identical native high and independent low coverage (173,314 samples). Independent UV triangle rasterization identified 172,032 true centre hits, 90,112 unused. Each island contributed exactly 448 left, 192 bottom, and one corner outside-centre native samples: no missing or unexplained coordinates. The normal angular 95th percentile was 1.0081 degrees, and the paired seam residual 0.18785 degrees. The translated and partially trimmed high mesh were both rejected without publishing. This is zero margin, not an engine mipmap guarantee.
