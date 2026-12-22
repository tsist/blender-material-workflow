# SPDX-License-Identifier: GPL-3.0-or-later
"""Blender subprocess for the synthetic, offline catalog smoke. Never opens real assets."""
import bpy
from hashlib import sha256
import json
from pathlib import Path
import struct
import sys
import zlib

phase, root = sys.argv[sys.argv.index("--") + 1:]
root = Path(root)
pack = root / "内容包"
library = pack / "节点材质.blend"
out = root / "receiver.blend"
name = "Test copper"
texture = "Packed sample"
# Factory settings should not be reloaded here: we are testing the installed add-on.
assert "bl_ext.user_default.surface_workflow" in bpy.context.preferences.addons


def png():
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">2I5B", 1, 1, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(b"\0\x23\x45\x67")) + chunk(b"IEND", b""))


def check(mat):
    assert mat.name == name and mat.asset_data and mat.library is None
    tree = mat.node_tree
    shader = next(n for n in tree.nodes if n.type == "BSDF_PRINCIPLED")
    image = shader.inputs["Base Color"].links[0].from_node.image
    assert image.name == texture and bytes(image.packed_file.data) == png()
    assert tuple(image.size) == (1, 1) and image.library is None
    assert abs(shader.inputs["Roughness"].default_value - 0.37) < 1e-5


if phase == "create":
    pack.mkdir()
    src = root / "fixture.png"
    src.write_bytes(png())
    image = bpy.data.images.load(str(src)); image.name = texture
    image.pack()
    image.filepath = "//packed.png"
    mat = bpy.data.materials.new(name); mat.use_nodes = True
    shader = next(n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    shader.inputs["Roughness"].default_value = 0.37
    node = mat.node_tree.nodes.new("ShaderNodeTexImage"); node.image = image
    mat.node_tree.links.new(node.outputs["Color"], shader.inputs["Base Color"])
    mat.asset_mark()
    bpy.data.libraries.write(str(library), {mat})
    src.unlink()
    (pack / "preview.png").write_bytes(png())
    row = dict(preview="preview.png", id="fixture", name=name, category="test", version="1", file=library.name,
               material=name, sha256=sha256(library.read_bytes()).hexdigest())
    (pack / "index.json").write_text(json.dumps(dict(schema="surface.builtin.v1", items=[row])))
elif phase == "assign":
    state = bpy.context.window_manager.surface_builtin
    state.root = str(pack)
    assert bpy.ops.surface.catalog_refresh() == {"FINISHED"}
    assert state.asset == "fixture"
    from bl_ext.user_default.surface_workflow.builtin_library import ui
    assert "fixture" in ui._thumbs
    # Can refresh twice while a thumbnail is active, in background mode too.
    assert bpy.ops.surface.catalog_refresh() == {"FINISHED"} and "fixture" in ui._thumbs
    obj = bpy.context.active_object
    assert bpy.ops.surface.catalog_use(assign=True) == {"FINISHED"}
    first = obj.active_material
    check(first)
    assert bpy.ops.surface.catalog_use(assign=True) == {"FINISHED"} and obj.active_material == first
    assert bpy.ops.wm.save_as_mainfile(filepath=str(out)) == {"FINISHED"}
elif phase == "reopen":
    assert not pack.exists()
    assert bpy.data.filepath == str(out)
    check(bpy.context.active_object.active_material)
else:
    raise ValueError(phase)
