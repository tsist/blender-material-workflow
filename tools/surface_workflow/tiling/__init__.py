"""Offline tile pipeline. Only hashes and a plain map contract cross into the receiver."""
from contextlib import ExitStack
from pathlib import Path
from shutil import copyfile
from tempfile import TemporaryDirectory
import uuid

from ..jobs import Runtime, digest, require, write
from .contract import validate, validate_maps


def execute(params, *, blender, jobs_dir, timeout, rebuild_check=False, strict_inputs=False):
    from ..transfer.frozen import Frozen
    if rebuild_check:
        require(params.get("preview", 512) != 0, "--rebuild-check requires preview 128..2048", "INVALID_REQUEST")
    if strict_inputs:
        require(params.get("mode") in ("material", "projection"),
                "--strict-inputs requires material or projection", "INVALID_REQUEST")
    result = _run(params, blender, jobs_dir, timeout, strict_inputs)
    if rebuild_check:
        with ExitStack() as stack:
            recipe = Frozen(stack).json(Path(result["rebuild_request"]), result["rebuild_sha256"])
            second = _run(recipe, blender, jobs_dir, timeout, False, result["cold"]["previews"])
        comparison = dict(job=second["job"], views=second["cold"]["pairs"], accepted=False)
        write(Path(result["job"])/"comparison.json", comparison)
        result["comparison"] = comparison
    return result


def _run(params, blender, jobs_dir, timeout, strict_inputs, compare=None):
    from ..transfer.frozen import Frozen, local, check_hash
    rt = Runtime(blender, jobs_dir, timeout)
    request = validate(params)
    root = rt.root / "tiles" / uuid.uuid4().hex
    require(root.resolve() == root, "indirect job directory")
    root.mkdir(parents=True)
    proof = root / "evidence"
    proof.mkdir()
    with ExitStack() as held:
        files = Frozen(held)
        mode = request["mode"]
        produced = None
        if mode == "verify":
            manifest = local(request["manifest"], ".json")
            stamp = check_hash(request["expected_sha256"])
            package = manifest.parent
        else:
            package = root / "package"
            package.mkdir()
            if mode == "maps":
                validate_maps(request["maps"], request["resolution"], files, request.get("micro"))
                source, expected = "", ""
            else:
                source = local(request["source"], ".blend")
                expected = files.pin(source, check_hash(request["expected_sha256"]))
            produced = rt.host("tile-produce", source, expected, request=request, package=str(package), strict_inputs=strict_inputs)
            manifest = package / "manifest.json"
            stamp = produced["manifest_sha256"]
        spec = files.json(manifest, stamp)
        require(spec.get("schema") == "surface.tile.package.v1" and spec.get("accepted") is False,
                "invalid tile manifest")
        # Rebuild input contains only canonical sibling filenames. No remote paths.
        recipe = spec["recipe"]
        require(isinstance(recipe, dict) and recipe.get("mode") == "maps", "invalid tile recipe")
        for key, item in recipe["maps"].items():
            require(item["path"] == key + ".png", "invalid tile filename")
            item["path"] = str(package / item["path"])
        recipe = validate(recipe)
        require("relief" not in recipe or "subdivision" not in request.get("studio",{}),
                "verify cannot override a relief subdivision level with studio.subdivision")
        require("split_sigma_px" not in recipe.get("relief", {}), "unresolved relief maps")
        validate_maps(recipe["maps"], recipe["resolution"], files, recipe.get("micro"))
        library = package / "material.blend"
        files.pin(library, check_hash(spec["material_sha256"]))
        # One fresh Blender, no enabled Surface extension, no author file forwarded.
        views = {k: request[k] for k in ("preview", "engines", "studio") if k in request}
        with TemporaryDirectory(dir=root) as isolated:
            standalone = Path(isolated) / "material.blend"
            copyfile(library, standalone)
            portable = dict(recipe, maps={k:dict(sha256=v["sha256"]) for k,v in recipe["maps"].items()})
            cold = rt.host("tile-reopen", standalone, spec["material_sha256"], recipe=portable,
                           evidence=str(proof), compare=compare, **views)
        rebuild = root / "rebuild.json"
        rebuild_key = write(rebuild, dict(recipe, **views))
        verify = root / "verify.json"
        verify_key = write(verify, dict(schema="surface.tile.v1", mode="verify",
            manifest=str(manifest), expected_sha256=stamp, **views))
        result = dict(phase="review_required", accepted=False, job=str(root),
                      manifest=str(manifest), manifest_sha256=stamp,
                      library=str(library), library_sha256=spec["material_sha256"],
                      rebuild_request=str(rebuild), rebuild_sha256=rebuild_key,
                      verify_request=str(verify), verify_sha256=verify_key,
                      source_request_sha256=digest(params), bake=produced and produced.get("bake"),
                      cold=cold, timings=rt.timings, split=produced and produced.get("split"))
        write(root / "receipt.json", result)
        return result
