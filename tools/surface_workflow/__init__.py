"""Surface Workflow. Blender-only code is imported lazily."""
import json

_handles = []


def _audit(args):
    import bpy
    from .host import inspect_material
    if args:
        print("surface_audit takes no arguments")
        return 2
    reports = {m.name: inspect_material(m) for m in bpy.data.materials if "surface_edit" in m}
    from . import layers
    reports.update({m.name: layers.inspect_material(m) for m in bpy.data.materials if "surface_layers_edit" in m})
    from .host import _program
    reports.update({m.name: _program.inspect_material(m) for m in bpy.data.materials
                    if _program.EDIT in m or _program.HASH in m})
    print(json.dumps(reports, ensure_ascii=False, allow_nan=False))
    return 1 if any(row["issues"] for row in reports.values()) else 0


def register():
    import bpy
    if not _handles:
        _handles.append(bpy.utils.register_cli_command("surface_audit", _audit))


def unregister():
    import bpy
    while _handles:
        bpy.utils.unregister_cli_command(_handles.pop())
