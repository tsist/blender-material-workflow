# Linux: bring exported tile maps back as an editable material

Use a **complete** Surface tile package or the **full** texture export from the
Surface finish panel. This route reads the canonical PNGs and the material recipe;
it does not read the original scene or material library. It creates a new sample,
not an assignment to a production mesh.

From the 0.9 source checkout on Linux with the public `surface-local maps-new`
command installed:

```sh
D=$(mktemp -d)
MANIFEST=/absolute/path/to/complete/export/manifest.json
# Supply the SHA-256 from the export you intend to consume.
python3 -B skills/blender-material-authoring/scripts/tile_variant.py \
  "$MANIFEST" "$D/maps.json" --expected-sha256 "$MANIFEST_SHA256" --maps-only
# Paste the "sha256" returned by the converter into MAPS_SHA256.
./blenderctl surface-local maps-new --request "$D/maps.json" \
  --expected-sha256 "$MAPS_SHA256" --blender /absolute/path/to/trusted/blender \
  --output "$D/material-sample.blend"
```

Without `--maps-only`, the converter prepares a studio request for the original
tool. That request intentionally cannot be consumed by the local non-rendering
command. The new flag requests zero preview views, no studio, and no change in
map bytes or gains. A half-strength roughness exported from the panel already
has the adjusted pixels; the new material starts its gain at one. Normal stays
OpenGL +Y. Auxiliary AO remains a separately available non-color map.

A saved projection, custom tangent mapping or physical displacement cannot
silently become an ordinary UV material. Explicitly request `--profile uv` or
`--profile flat` only when the corresponding conversion is intended; incompatible
requests fail. This is not a claim to port the managed Windows bake, finish
proof, receipt or transfer system. It does not bake geometry or certify the
appearance of an artist's asset.
