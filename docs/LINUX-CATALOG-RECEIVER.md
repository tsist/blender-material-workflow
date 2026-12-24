# Retrieve a trusted Surface finish from a local content pack

This optional source tool adds a new UV sphere with a material selected by ID
from an **installed, trusted** Surface content pack. It calls the same public
library assignment function used by the Blender sidebar. No project file,
arbitrary script or output slot may be supplied. An ordinary material with
no Surface finish controls is not eligible for this command; the Blender
sidebar remains available for other supported catalog materials.

```sh
D=$(mktemp -d)
python3 -B scripts/linux_native/receive_catalog_material.py \
  --index /trusted/pack/index.json --expected-index "$KNOWN_INDEX_SHA256" \
  --asset my-material-id --expected-asset "$KNOWN_MATERIAL_SHA256" \
  --blender /trusted/executable/blender --output "$D/sample.blend"
```

Outputs may only be **new files** in a caller-owned private directory.
Source limits: a 2 MiB index and one 64 MiB material-only library. Pins
identify bytes; they are not signatures or an assurance that an untrusted
native Blender file is safe. Other entries are not loaded. This tool is
not a sandbox for downloaded or untrusted content.

The fresh receiver is saved on an explicitly named active UV. The staged
source and index are removed before a second Blender process opens the
result. Only after the local material, original packed PNG bytes and
adjustable/restorable Surface controls pass does the tool publish the new
sample. Existing files, signed jobs and the official Windows-managed
`surface tile-retrieve` protocol are unchanged. The command is not an
asset release, render or catalog update.
