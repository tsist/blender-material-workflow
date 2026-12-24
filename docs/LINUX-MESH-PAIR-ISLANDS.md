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

The low mesh is a connected manifold of smooth triangles/quads with positive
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

This first opt-in contract accepts 2–16 rectangular islands at 128/256/512
pixels and explicit 4–64 texel perimeter gutters; each pair of rectangles
must leave room for two gutters. It does not support concave free-form
islands, arbitrary unwrap, mirrored/tiled/stacked charts, UDIM, open seam
tips or actual multi-island 4K qualification. Do not infer those features
from the original single-island command or an independent 4K test.

Coverage is derived before baking from the UV topology and aligned rectangle
interiors. The actual native Cycles coverage pass must match this expected
domain exactly, with no missing active texels or hit in unoccupied space.
The host separately decodes the actual 16-bit coverage PNG and compares every
sample to the UV proof. Normal and AO are actual Cycles selected-to-active
passes at margin zero; no fake fill or padding is written and only
coverage.png identifies valid samples. Blank texels are raw bake values, not
missing hits. This is not an edge-dilation or mip-map filter safety guarantee;
if required for delivery, implement and validate a distinct gutter expansion
without modifying the actual coverage mask or claiming added geometry hits.

The new archive contains the low mesh with its original UV and packed actual
tangent-space OpenGL +Y normal and independent AO. The independent
reopen verifies the geometry, UV and seam signature and packed map hashes
with original OBJ and external PNG files absent. The uv-layout.json records
rectangles, exact expected count, reserved empty texels and true seam edges.
Reopening and geometric coverage prove a numerical contract, not an artistic
or renderer-specific acceptance of a production object.
