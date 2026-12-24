# Real periodic relief projection from bounded numeric data on Linux

This source command is an offline, data-only path to create a **new** portable
Surface texture package. It does not read arbitrary .blend files or execute
user-authored node graphs. It is distinct from, and cannot replace the
protected managed Windows surface tile-bake or a production-project job.

Supply a JSON request, a trusted expected digest, an explicit trusted Blender
5.3.0 executable and a previously absent output ZIP in a private local
directory. The host needs at least 2 GiB available RAM and 3 GiB free working
storage. On a shared production host also use its existing Blender worker lock.

Example data (integer micrometres, row zero at V=0; linear RGB rather than sRGB):

```json
{
  "schema": "surface.periodic-grid.v1",
  "name": "Small metal relief",
  "size_mm": [125, 125],
  "heights_um": [[0, 800, 0, -800], [800, 1400, 800, 0],
                 [0, 800, 0, -800], [-800, 0, -800, -1400]],
  "resolution": 128,
  "samples": 64,
  "base_color_linear": [0.25, 0.32, 0.38],
  "roughness": 0.45,
  "metallic": 0
}
```

```sh
D=$(mktemp -d)
./blenderctl surface-local periodic-bake-new \
  --request /absolute/trusted/grid.json --expected-sha256 "$GRID_SHA256" \
  --blender /absolute/trusted/blender --output "$D/tile.zip"
mkdir "$D/tile"
unzip "$D/tile.zip" -d "$D/tile"
```

Inputs are 4..64 unique samples per axis (no duplicated end row/column), a
rectangular tile of 20..1000 whole mm per axis, 64/128/256/512 output pixels,
8..64 samples, one bounded height at every XY, adjacent slopes including the
wrap edge no steeper than 1.5, and scalar / RGB constants in [0,1]. Additional
paths, arbitrary shader instructions, existing-file edits, extra data fields,
GPU and preview requests are not part of this contract.

A fresh Blender generates a high mesh containing 3×3 repeated periods. The
middle period is projected onto one active-UV quad through Surface's actual
Cycles selected-to-active implementation; the other periods provide boundary
geometry for AO. Base colour, roughness and metallic are true EMIT passes,
the normal is a true tangent-space NORMAL pass, AO is a true geometric AO pass,
and height is a 16-bit **actual evaluated-geometry centre-ray** measurement.
The Cycles height EMIT pass is also baked and compared numerically; it is not
the final height because stochastic sub-pixel sampling can make identical
periodic geometry disagree by tens of micrometres. Each exported height texel
has its own ray intersection with the padded high mesh, using consistent
evaluated triangulation; no image, formula or half-period copy is used to
replace a ray. Heights in the packed map are
metres above the receiver at Z=0; the reported translation and scale preserve
their physical differences. The generated high uses smooth vertex normals.
A checked coverage pass must hit every texel. Projection coverage and seam
diagnostics do **not** establish universal artistic or production acceptance.

The ZIP has the ordinary canonical sibling map layout and a material-only
material.blend with all six maps packed. It also includes exact original
grid data, geometry proof, bake evidence, the actual separate Cycles-height
reference PNG, and seam and standalone-read diagnostics. The reference PNG
is for measured comparison only and is not part of the material recipe.
Before publishing, the producer's temporary high mesh and loose
PNG files are removed; a second Blender opens only a copy of the packed
library in isolation and checks all map bytes, node links and channel roles.
The legacy job database and catalog are untouched. This route makes no
claim about existing project projection, layered arbitrary shaders,
large 4K maps, non-heightfield models, EEVEE or visual finish proof.

To prepare editable UV controls from the package:
```sh
python3 -B skills/blender-material-authoring/scripts/tile_variant.py \
    "$D/tile/manifest.json" "$D/request.json" \
    --expected-sha256 "$MANIFEST_SHA256" --maps-only
./blenderctl surface-local maps-new --request "$D/request.json" \
    --expected-sha256 "$CONVERTER_SHA256" --blender /absolute/trusted/blender \
    --output "$D/receiver.blend"
```
The independently rebuilt sample starts at the original scalar values. Height
and AO remain separately available auxiliary data, not automatically applied
as displacement or mixed into base colour.

## Reproduce the checks on an isolated Linux runner

```sh
python3 -B scripts/linux_native/test_periodic_bake_new.py
python3 -B scripts/linux_native/test_periodic_bake_new.py \
    --blender /absolute/trusted/blender --evidence "$D/grid-tests"
```

The second run creates a flat negative control and a periodic relief. Its
independent PNG decoder checks all map hashes, 16-bit precision, actual colour
and scalar levels, normal direction, changed Green-channel error, AO contrast
and geometric height against the source. The tests use generated numeric
fixtures only, never artist-supplied files.


The [Linux integration run](https://github.com/tsist/blender-material-workflow/actions/runs/51485341159)
tested the public 128² flat and asymmetric relief controls and 512²
160×96 mm non-square 64×64-grid fixture through the actual CLI and editable
maps receiver. The 512² case had full coverage of 262,144 centre rays, maximum
encoded height error of 0.1605 micrometres against an independent fixed-triangle
calculation, and a maximum measured half-period height difference of 0.315
micrometres in either axis. Measured AO edge and translated-corner results
are fixture-specific statistical checks, not a guarantee of exact stochastic
pixel equality or artistic acceptance on every input.
