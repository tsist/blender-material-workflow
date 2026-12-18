"""Isolated static Surface inspection subset of the blenderctl renderer.

The inspection worker owns the process, opens the hashed derivative and selects
the measured light rig. Other render jobs cannot use this adapter.
"""
from pathlib import Path
import re
import time

import bpy
import scenes
from render_contract import normalize_run
from surface_workflow.jobs import require, sha, write


def _paths(params, job):
    require(set(params) == {"file", "expected_sha256", "manifest"}, "Unexpected render arguments")
    folder = Path.cwd()
    source = folder.parent / "prepare" / "review.blend"
    require(folder.name == "render" and source.is_file() and source.resolve() == source
            and source.stat().st_nlink == 1 and str(source) == params["file"] == bpy.data.filepath
            and sha(source) == params["expected_sha256"], "Inspection input changed or misdirected")
    require(job.is_absolute() and job.parent == folder and job.is_dir() and job.resolve() == job
            and re.fullmatch(r"0[0-2][0-9]|03[01]", job.name) and not any(job.iterdir()),
            "Expected a new, empty, numbered inspection output directory")


def _static(scene, layer):
    require(len(bpy.data.scenes) == len(scene.view_layers) == 1 and not bpy.data.libraries
            and not scene.background_set and not layer.material_override and not layer.aovs
            and not layer.lightgroups and not scene.rigidbody_world and "pnw_fracture_state_v1" not in scene
            and scene.unit_settings.scale_length == 1 and not scene.render.use_simplify
            and (not scene.sequence_editor or not scene.sequence_editor.strips),
            "Expected one local metre scene without simulations, strips or custom passes")
    require(not bpy.data.volumes and not bpy.data.movieclips and not bpy.data.cache_files
            and all(font.packed_file or font.filepath in {"", "<builtin>"} for font in bpy.data.fonts)
            and all(im.type in {"RENDER_RESULT", "COMPOSITING"} or im.source == "GENERATED"
                    or (im.source == "FILE" and im.packed_file) for im in bpy.data.images),
            "External or time-dependent resources are unsupported")
    owners = set(bpy.data.user_map())
    for owner in owners:
        tree = getattr(owner, "node_tree", None)
        require(not getattr(owner, "animation_data", None) and not getattr(tree, "animation_data", None)
                and not owner.override_library, "Animated or overridden ID: " + owner.name)
        if isinstance(owner, bpy.types.NodeTree):
            tree = owner
        if tree:
            require(all(n.bl_idname not in {"ShaderNodeScript", "GeometryNodeBake", "GeometryNodeSimulationInput",
                                          "GeometryNodeSimulationOutput", "CompositorNodeOutputFile"}
                        and not (n.bl_idname == "ShaderNodeTexIES" and n.mode == "EXTERNAL") for n in tree.nodes),
                    "External, simulation or scripted node: " + tree.name)
    require(any(o.type == "MESH" for o in scene.objects), "No subject mesh")
    for obj in bpy.data.objects:
        require(obj.type in {"MESH", "EMPTY", "LIGHT", "CAMERA"} and not obj.constraints
                and obj.instance_type == "NONE" and not obj.particle_systems and not obj.rigid_body
                and not obj.rigid_body_constraint, "Unsupported object: " + obj.name)
        require(all(m.type in {"SUBSURF", "BEVEL", "WEIGHTED_NORMAL", "TRIANGULATE"}
                    and m.show_viewport == m.show_render
                    and (m.type != "SUBSURF" or m.levels == m.render_levels) for m in obj.modifiers),
                "Dynamic or unsupported modifier: " + obj.name)
        if obj.type == "MESH":
            require(not obj.data.shape_keys and obj.visible_get(view_layer=layer) and obj.visible_camera
                    and not obj.hide_render and not obj.is_holdout and not obj.holdout_get(view_layer=layer)
                    and not obj.indirect_only_get(view_layer=layer), "Unsupported mesh visibility or shape keys")


def preflight(params, job, spec, stack):
    require(bpy.app.background and not bpy.app.online_access and bpy.app.version == (5, 3, 0)
            and bpy.app.build_hash == b"02f0899d78e3" and tuple(bpy.data.version[:2]) == (5, 3)
            and not bpy.context.preferences.filepaths.use_scripts_auto_execute, "Wrong host or unsafe execution mode")
    _paths(params, job)
    require(normalize_run(params["manifest"]) == spec, "Manifest mismatch")
    scene = scenes.find(bpy.data.scenes, spec["scene"])
    layer = scenes.find(scene.view_layers, spec["view_layer"])
    camera = scenes.find(layer.objects, spec["camera"])
    require(scene == bpy.context.scene and layer == bpy.context.view_layer and camera == scene.camera
            and camera.type == "CAMERA" and camera.data.type == "ORTHO"
            and camera.data.sensor_fit == "HORIZONTAL" and not camera.data.shift_x and not camera.data.shift_y
            and scene.frame_current == spec["frames"][0] and not scene.frame_subframe
            and not any(m.camera for m in scene.timeline_markers), "Wrong inspection camera, layer or frame")
    _static(scene, layer)
    return {}


def _settings(scene, layer, spec):
    r = scene.render
    r.use_render_cache = r.use_texture_cache = r.use_auto_generate_texture_cache = False
    r.use_stamp = r.use_compositing = r.use_sequencer = False
    r.engine = spec["engine"]
    layer.use = True
    r.resolution_x, r.resolution_y, r.resolution_percentage = spec["width"], spec["height"], 100
    r.pixel_aspect_x = r.pixel_aspect_y = 1
    r.use_border = r.use_multiview = r.film_transparent = r.use_motion_blur = r.use_persistent_data = False
    r.motion_blur_shutter, r.motion_blur_position = 0, "CENTER"
    r.compositor_device, r.compositor_precision = "CPU", "FULL"
    if spec["engine"] == "CYCLES":
        c = scene.cycles
        c.device, c.samples, c.use_adaptive_sampling = "CPU", spec["samples"], False
        c.use_denoising, c.denoiser, c.denoising_use_gpu = True, "OPENIMAGEDENOISE", False
        c.seed, c.use_animated_seed = 0, False
    else:
        scene.eevee.taa_render_samples = spec["samples"]
    scene.display_settings.display_device = "sRGB"
    view = scene.view_settings
    view.view_transform, view.look = spec["color"]["view"], spec["color"]["look"]
    view.exposure, view.gamma = spec["color"]["exposure"], 1
    view.use_curve_mapping, r.dither_intensity = False, 0
    for prop in layer.bl_rna.properties:
        if prop.identifier.startswith("use_pass_") and prop.type == "BOOLEAN" and not prop.is_readonly:
            setattr(layer, prop.identifier, prop.identifier == "use_pass_combined")
    fmt = r.image_settings
    fmt.media_type, fmt.file_format, fmt.color_mode, fmt.color_depth = "IMAGE", "PNG", "RGBA", "8"
    fmt.color_management, fmt.exr_codec, fmt.quality = "FOLLOW_SCENE", "ZIP", 95


def image_report(path):
    import OpenImageIO as oiio
    import numpy as np
    reader = oiio.ImageInput.open(str(path))
    require(reader is not None, "Cannot decode inspection PNG")
    try:
        spec = reader.spec()
        samples = reader.read_image(format=oiio.FLOAT)
        require(samples is not None and np.isfinite(samples).all() and str(spec.format) == "uint8"
                and spec.nchannels == 4 and not reader.seek_subimage(1, 0), "Invalid inspection image")
        image = dict(width=spec.width, height=spec.height, channels=list(spec.channelnames), format=str(spec.format),
                     min=float(samples.min()), max=float(samples.max()), mean=samples.mean((0, 1), dtype=np.float64).tolist())
    finally:
        reader.close()
    return dict(file=str(path), sha256=sha(path), bytes=path.stat().st_size, images=[image])


def run(params, job, *, prepared_hashes):
    start = time.monotonic()
    spec = normalize_run(params["manifest"])
    require(prepared_hashes == preflight(params, job, spec, None), "External resources are unsupported")
    scene, layer = bpy.context.scene, bpy.context.view_layer
    camera, frame = scene.camera, spec["frames"][0]
    _settings(scene, layer, spec)
    scene.frame_set(frame)
    layer.update()
    require(scene.camera == camera, "Camera changed at frame evaluation")
    path = job / f"render-{frame:06d}.png"
    _paths(params, job)
    scene.render.filepath = str(path)
    require("FINISHED" in bpy.ops.render.render(write_still=True, scene=scene.name, layer=layer.name),
            "Inspection render cancelled")
    require(scene.camera == camera and scene.render.engine == spec["engine"] and scene.frame_current == frame
            and path.is_file() and path.resolve() == path and path.stat().st_nlink == 1
            and sha(params["file"]) == params["expected_sha256"], "Camera, engine, image or source drift")
    out = image_report(path)
    out["frame"] = frame
    image = out["images"][0]
    require((image["width"], image["height"]) == (spec["width"], spec["height"]), "Rendered dimensions differ")
    view = scene.view_settings
    display = dict(view=view.view_transform, look=view.look, exposure=view.exposure, gamma=view.gamma,
                   use_curve_mapping=view.use_curve_mapping, display_device=scene.display_settings.display_device)
    require(display["display_device"] == "sRGB" and not display["use_curve_mapping"]
            and all(display[k] == spec["color"][k] for k in ("view", "look", "gamma"))
            and abs(display["exposure"] - spec["color"]["exposure"]) < 1e-6, "Display transform drift")
    report = dict(render_report_version="1.0", settings=spec, outputs=[out], resource_hashes={},
                  seconds=time.monotonic()-start, source_saved=False, actual_display_settings=display,
                  source_sha256=params["expected_sha256"], device=dict(spec["device"]))
    if spec["engine"] == "CYCLES":
        c = scene.cycles
        require(c.device == "CPU" and c.samples == spec["samples"] and c.use_denoising
                and not c.denoising_use_gpu and c.denoiser == "OPENIMAGEDENOISE", "Cycles settings drift")
        report["actual_denoising_settings"] = dict(enabled=c.use_denoising, denoiser=c.denoiser,
                                                   use_gpu=c.denoising_use_gpu)
    else:
        require(scene.eevee.taa_render_samples == spec["samples"], "EEVEE settings drift")
    write(job / "render-report.json", report)
    return report
