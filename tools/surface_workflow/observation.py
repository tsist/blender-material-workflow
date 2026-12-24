"""Disposable, target-only look checks for the background verification worker."""
import math
from pathlib import Path

import bpy
from mathutils import Vector


def render(obj, index: int, directory: Path) -> dict:
    """Make review images without switching the working scene or saving a project."""
    if (not bpy.app.background or bpy.app.online_access or
            bpy.context.preferences.filepaths.use_scripts_auto_execute):
        raise ValueError("Observation requires the isolated offline worker")
    directory = Path(directory)
    if not directory.is_absolute() or directory.is_symlink():
        raise ValueError("Expected an absolute local observation directory")
    directory.mkdir(exist_ok=True)
    if any(directory.iterdir()):
        raise ValueError("Observation directory occupied")
    if obj.type != "MESH" or not 0 <= index < len(obj.material_slots):
        raise ValueError("Missing observation target")
    material = obj.material_slots[index].material
    if not material or not material.node_tree:
        raise ValueError("Missing material graph")

    # Own only the IDs created below. The original mesh, bindings, lights and
    # camera are never modified. A copied material owns the diagnostic wiring.
    temporary = []

    def own(block):
        temporary.append(block)
        return block

    try:
        deps = bpy.context.evaluated_depsgraph_get()
        evaluated = obj.evaluated_get(deps)
        mesh = own(bpy.data.meshes.new_from_object(
            evaluated, preserve_all_data_layers=True, depsgraph=deps))
        if (index >= len(evaluated.material_slots) or
                not evaluated.material_slots[index].material or
                evaluated.material_slots[index].material.original != material or
                index >= len(mesh.materials) or
                not any(face.material_index == index for face in mesh.polygons)):
            raise ValueError("Target material assignment lost in evaluation")
        scene = own(bpy.data.scenes.new("Surface observation"))

        def place(name, data):
            ob = own(bpy.data.objects.new(name, data))
            scene.collection.objects.link(ob)
            return ob

        model = place("Subject", mesh)
        model.matrix_world = evaluated.matrix_world.copy()
        center = sum((Vector(v) for v in evaluated.bound_box), Vector()) / 8
        transform = evaluated.matrix_world.to_3x3()
        corners = [transform @ (Vector(v)-center) for v in evaluated.bound_box]
        span = 2 * max(p.length for p in corners)
        if not math.isfinite(span) or span <= 1e-6:
            raise ValueError("Invalid subject bounds")
        model.location = -(transform @ center)
        neutral = own(bpy.data.materials.new("Other slots"))
        neutral.diffuse_color = (0.16, 0.16, 0.16, 1)
        for i in range(len(mesh.materials)):
            mesh.materials[i] = material if i == index else neutral
        camera = place("Observer", own(bpy.data.cameras.new("Observer")))
        camera.data.type = "ORTHO"
        camera.data.clip_start, camera.data.clip_end = span/1000, span*10
        scene.camera = camera
        scene.world = own(bpy.data.worlds.new("Neutral backdrop"))
        background = next(n for n in scene.world.node_tree.nodes if n.type == "BACKGROUND")
        background.inputs["Color"].default_value = (0.05, 0.05, 0.05, 1)
        scene.render.engine = "CYCLES"
        scene.cycles.device = "CPU"
        scene.cycles.max_bounces = 3
        scene.cycles.samples = 12
        scene.cycles.use_denoising = True
        scene.cycles.denoiser = "OPENIMAGEDENOISE"
        scene.render.resolution_x = scene.render.resolution_y = 512
        scene.render.resolution_percentage = 100
        scene.render.image_settings.file_format = "PNG"
        scene.render.image_settings.color_depth = "8"
        scene.render.image_settings.color_mode = "RGB"
        scene.render.use_compositing = scene.render.use_sequencer = False
        scene.render.use_overwrite = False
        scene.view_settings.view_transform = "AgX"
        for name, loc, width, height, watts in (
                ("Softbox", (-0.67, -1.05, 0.62), 1.13, 0.84, 41),
                ("Vertical", (0.62, -0.90, 0.06), 0.21, 1.00, 14),
                ("Shoulder", (0.50, 0.22, 0.86), 0.80, 0.26, 43)):
            lamp = place(name, own(bpy.data.lights.new(name, "AREA")))
            lamp.location = Vector(loc)*span
            lamp.rotation_euler = (-lamp.location).to_track_quat("-Z", "Y").to_euler()
            lamp.data.shape = "RECTANGLE"
            lamp.data.size, lamp.data.size_y = width*span, height*span
            lamp.data.energy = watts*span**2

        images = []

        def capture(name, view, direction):
            eye = Vector(direction).normalized()
            camera.location = eye*span*2
            rotation = (-eye).to_track_quat("-Z", "Y")
            camera.rotation_euler = rotation.to_euler()
            screen = rotation.inverted()
            camera.data.ortho_scale = 2.24*max(
                abs((screen @ point)[axis]) for point in corners for axis in (0, 1))
            path = directory/(name+".png")
            if path.exists():
                raise FileExistsError(path)
            scene.render.filepath = str(path)
            result = bpy.ops.render.render(scene=scene.name, write_still=True)
            if "FINISHED" not in result or not path.is_file() or path.stat().st_size < 100:
                raise RuntimeError("Observation render failed: "+name)
            images.append({"file":path.name, "view":view})

        front = (0, -1, 0)
        capture("front", "正面", front)
        capture("left", "左前上方", (-0.70, -1, 0.33))
        capture("right", "右前斜视", (1.14, -1, 0.13))

        diagnostic = own(material.copy())
        mesh.materials[index] = diagnostic
        tree = diagnostic.node_tree
        stack, = [n for n in tree.nodes if n.get("surface_key") == "stack" or n.get("sl_key") == "stack"]
        emission = tree.nodes.new("ShaderNodeEmission")
        tree.links.new(emission.outputs[0], tree.get_output_node("CYCLES").inputs["Surface"])
        scene.view_settings.view_transform = "Raw"
        scene.render.dither_intensity = 0
        background.inputs["Color"].default_value = (0.22, 0.22, 0.22, 1)
        scene.cycles.use_denoising = False
        scene.cycles.samples = 4
        scene.cycles.max_bounces = 0
        if stack.outputs.get("Grip Weight") or stack.outputs.get("W:grip"):
            signal = ("Grip Weight" if stack.outputs.get("Grip Weight") else "W:grip", "抛光权重")
        else:
            signal = next(((s.name, s.name) for s in stack.outputs if s.name.startswith("W:")),
                          ("Base Color", "基础色"))
        from .jobs import compose_scope
        diagnostic_name = "base_color" if compose_scope() and signal[0] == "Base Color" else "weight"
        for socket, name, label in (("Roughness", "roughness", "粗糙度"),
                                    (signal[0], diagnostic_name, signal[1])):
            tree.links.new(stack.outputs[socket], emission.inputs["Color"])
            capture(name, label, front)
        return {"images":images,
                "scope":"仅目标物体，其他槽置灰。Cycles CPU 512² 三视角中性光，"
                        f"正面粗糙度和{signal[1]}为 Raw 8 位自发光观察图。"
                        "未核背面、遮挡区、原场景布光或交换效果。"}
    finally:
        bpy.data.batch_remove(ids=temporary)
