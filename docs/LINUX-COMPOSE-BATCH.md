# Pausing and resuming local Linux multi-object coating

This is a separate candidate-only route, not the Windows batch transaction. Use only trusted existing Blender projects. It plans all targets against the same immutable original before writing any candidate. It binds the source and request, native binary, Blender executable, implementation and private batch directory. It never adopts old job folders, advances a production branch, or overwrites the source.

Create one owner-only **empty** directory per batch. Prepare one digest-pinned JSON object containing schema **surface.compose-batch.v1**, source **{path,sha256}**, and an ordered **targets** array of 2–8 distinct mesh objects. Each target has exactly **object**, **slot** (0), **expected_material** (null), and **edit**. The edit must be a normal native v2 **compose** edit with a unique name and a supported analytic layers recipe; no externally supplied PNG, cover/grip map, other source project, shared target, existing occupied slot, revision or branch selection. Source and request stay outside the private job directory. The existing single-object rules remain in force. The tested sample uses two objects, not eight production assets.

Use the same trusted executable paths each time:

~~~bash
./blenderctl surface-batch --jobs "$JOBS" --core "$CORE" --blender "$BLENDER" plan "$REQUEST" "$REQUEST_SHA"
./blenderctl surface-batch --jobs "$JOBS" --core "$CORE" --blender "$BLENDER" advance "$STATE_SHA" --max-steps 1
./blenderctl surface-batch --jobs "$JOBS" --core "$CORE" --blender "$BLENDER" status
./blenderctl surface-batch --jobs "$JOBS" --core "$CORE" --blender "$BLENDER" resume "$LATEST_STATE_SHA" --max-steps 8
~~~

The first verified step may be reviewed independently, but it is not the batch delivery. A second step must consume the earlier actual candidate and matching plan/receipt. A controlled stop may also be made *before* starting a native step using **prepare-next STATE_SHA**; this records its precise native plan and stable ID. If that native step finished but the caller stopped before recording the result, resume verifies the already written candidate: it cannot count another file or start another ID in its place. If the underlying native write itself died unverified, this limited route preserves it and will not improvise a recovery. External changes to the original, native job status, prepared plans, authorized implementation or candidate block further use.

After every step is independently verified, two new Blender processes inspect **each target** on the single final candidate. The assigned native instance, named material, actual nodes and geometry record must match. The JSON then reports **phase=verified** and one **final.candidate** with its path and digest. This is not artistic approval or publication: **accepted** remains false. Unrelated jobs, external textures, arbitrary existing layer revisions, cross-file or cross-machine recovery, linked projects and interrupted Windows-managed writes remain out of scope. Keep the batch directory, original file and executable installation together for later status and verification. Artifact copies intended for review do not replace the protected original or qualify as a resumable ledger.

