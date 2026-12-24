# Linux: apply a trusted installed material to a new static project copy

`surface-local catalog-apply-new` is a new local-only operation, separate from
the managed Windows tile-retrieve and project transactions. It uses the actual
built-in library loader; it does not create a sample sphere or reconstruct
the artwork. The existing project and material library must be explicitly
trusted native Blender contents. Digest pinning is identity, not a sandbox
for untrusted `.blend` files.

Use a new existing private output directory, an exact trusted Blender
5.3.0 build, the fixed source and library digests, and an explicit used
mesh material slot. Example request:

```json
{
  "schema": "surface.catalog-apply.v1",
  "source": "/private/work/facade.blend",
  "expected_source": "<actual SHA256>",
  "object": "Timber specimen",
  "slot": 1,
  "expected_material": "Original finish",
  "index": "/private/library/index.json",
  "expected_index": "<actual SHA256>",
  "asset": "wood",
  "expected_asset": "<actual SHA256>"
}
```

Use JSON null for an existing but empty used slot. Never guess the slot index.
Run:

```text
./blenderctl surface-local catalog-apply-new --request /private/request.json --expected-sha256 <request SHA256> --blender /absolute/trusted/blender --output /private/new/facade-coated.blend
```

The operation snapshots the exact source and selected catalog bytes without
following path links, works with the native asset loader in one offline
Blender process (only the newly introduced temporary append Library provenance may remain
in memory before native save, after verifying there are no actual linked
IDs or referencing users). Blender 5.3 assigns that new Library a virtual runtime
user; the normal save omits unused unpacked libraries. No ID is removed or
user count changed. The independent reopen must actually contain zero
libraries or the candidate is rejected. The process compares original state
and source geometry before and after the one assignment. The staged project and library are removed before
another fresh Blender process reopens the packed candidate. The existing
objects, geometry, face material indices, UV values and seam flags, supported
mesh attributes, original materials and packed images, collection membership
and original static scene placement are compared, together with the listed
render/image and color settings, lens/DOF, and light state. This does not
claim validation of arbitrary renderer-specific or unsupported scene settings. The new library material's packed
channels and editable controls are checked independently. No original files
are changed, existing output names never overwritten, and a failed worker
publishes no candidate.

This bounded initial scope supports one static local scene, one view layer,
at most 256 static mesh/empty/camera/light objects, 128 existing materials,
64 original packed FILE images, and no more than four million aggregate
source vertices plus loop corners; source file <=128 MiB. Shared target
geometry, unused or invalid slots, instancers, modifiers, external data,
script texts, animation, actual VSE strips (empty default editor settings are retained), original node groups, complex original light-node trees (ordinary emission/output is preserved) or unsupported node or attribute
types are rejected, rather than silently normalized. The previous material
must remain retained via an existing other user or fake-user flag (or the
target slot may already be empty). The command never mutates old data to
force retention. The first release does not support larger multi-scene or
existing arbitrary node-group projects; use a separately supported workflow.
It only applies a trusted installed Surface editable finish with native
controls (plain tile-only material assets without that control record are
rejected by this bounded operation). The test uses real Cycles maps and the
actual official native finish builder to create the qualified
material using the object's existing active-render UV. It does not unwrap,
certify visual quality, perform formal asset publication or replace protected
managed material workflows.

The independent public integration test creates a real multi-object
static scene with an existing embedded texture and two slots, generates a
real periodic material library with Cycles, applies the latter to the
specified slot (including an OBJECT link retaining original DATA backing and
an existing empty used slot), and checks the candidates from an empty directory after moving
the disposable original fixture out of its location. Negative cases include
bad pins, nonexistent and unused slots, stale expected material,
shared geometry, unpacked original image, and overwrite.

The exact Blender 5.3 source [creates a virtual user for a Library](https://github.com/blender/blender/blob/v5.3.0/source/blender/blenloader/intern/readfile.cc#L2435-L2450);
[id_us_ensure_real](https://github.com/blender/blender/blob/v5.3.0/source/blender/blenkernel/intern/lib_id.cc#L355-L369)
establishes that runtime count, and [ordinary save excludes unused unpacked libraries](https://github.com/blender/blender/blob/v5.3.0/source/blender/blenloader/intern/writefile.cc#L1285-L1342).
Every candidate is still checked in a separate process after saving.

The [dedicated Blender 5.3 qualification](https://github.com/tsist/blender-material-workflow/actions/runs/51495443585) tested replacement of a DATA slot, replacement of an OBJECT slot (its original mesh DATA material remains), and assignment to an already existing empty DATA slot. All three targeted three actual faces, retained the original five objects, two meshes, two materials and packed source image, and reopened with the six actual library PNGs and adjustable controls after moving away the source and catalog. Twelve invalid requests were refused separately. This does not cover arbitrary dynamic, linked or animated scenes.

The [sequential two-object check](https://github.com/tsist/blender-material-workflow/actions/runs/51495935256) uses the first verified candidate as the exact source of the second assignment, then reopens both materials without the original library. Changing the second roughness does not change the first. These are two distinct assignments; use the separate analytic Compose batch for transactional multi-object work.
