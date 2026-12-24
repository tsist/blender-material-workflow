# SPDX-License-Identifier: GPL-3.0-or-later
"""Blender-side fixture, state observer and independent receiver. No operator stand-ins."""
import hashlib
import json
import os
from pathlib import Path
import sys
import time
import traceback

import bpy
from bl_ext.user_default.surface_workflow.tiling import controls

phase, folder = sys.argv[sys.argv.index("--") + 1:]
root = Path(folder)
pack = root / "catalog"
assert bpy.app.version == (5, 3, 0) and bpy.app.build_hash == b"02f0899d78e3"
N = 128
MATERIAL = "ZincFinish"
DUMMY = "BrickSample"


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_json(path, data):
    staged = path.with_suffix(".new")
    staged.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    staged.replace(path)


def fixture():
    # Only source-fixture construction uses the authoring builder. The actual UI
    # and the independent receiver import exclusively from the installed extension.
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
    from surface_workflow.tiling.worker import _build
    import numpy as np
    from bl_ext.user_default.surface_workflow.tiling.cycles_png import write_png
    pack.mkdir()
    maps = root / "original-maps"
    maps.mkdir()
    recipe = dict(name=MATERIAL, size_m=[.16, .16], params={}, resolution=N, maps={})
    for k, rgb in dict(base_color=(.21,.32,.42), metallic=(.2,)*3,
                       roughness=(.6,)*3, normal=(.5,.5,1.)).items():
        a = np.ones((N, N, 4), np.float32)
        a[:,:,:3] = rgb
        if k == "roughness":
            a[::2,:,:3] = .36
        path = maps / (k+".png")
        write_png(path, k, a)
        recipe["maps"][k] = dict(path=path.name, sha256=sha(path))
    items = []
    for index, (name, cat, rgb) in enumerate(((DUMMY,"Brick",(0.,1.,1.)), (MATERIAL,"Zinc",(1.,0.,1.)))):
        if index:
            mat = _build(recipe, maps)
            controls.equip(mat, recipe, {"roughness":"Roughness", "metallic":"Metallic"})
        else:
            mat = bpy.data.materials.new(name)
            mat.use_nodes = True
            mat.asset_mark()
        lib = pack / (name+".blend")
        bpy.data.libraries.write(str(lib), {mat}, fake_user=True, path_remap="NONE")
        a = np.ones((64,64,4),np.float32)
        a[:,:,:3] = rgb
        a[16:48,16:48,:3] = .05
        thumb = pack / (name+".png")
        write_png(thumb, "base_color", a)
        items.append(dict(id=name, material=name, name=name, category=cat, version="1",
                          file=lib.name, sha256=sha(lib), preview=thumb.name))
    write_json(pack / "index.json", dict(schema="surface.builtin.v1", items=items))
    write_json(root / "original.json", {k:v["sha256"] for k,v in recipe["maps"].items()})


def ui():
    import gpu
    assert not bpy.app.background
    wm = bpy.context.window_manager
    main = wm.windows[0]
    area = next(a for a in main.screen.areas if a.type == "VIEW_3D")
    area.spaces.active.show_region_ui = True
    view = bpy.context.preferences.view
    # No physical desktop/window manager is assumed. Blender exposes SCREEN as
    # a normal file-browser preference for a single-window workstation.
    view.filebrowser_display_type = "SCREEN"
    view.show_splash = False
    view.show_tooltips = False
    state = wm.surface_builtin
    state.root = str(pack)
    # Only initial UI setup: the category change and all catalog actions under test
    # are performed by the driver, using X11 mouse/keyboard on the original panel.
    state.category = "Brick"
    assert state.asset == DUMMY
    renderer = gpu.platform.renderer_get()
    start = time.monotonic()
    def tick():
        try:
            if time.monotonic()-start > 155:
                raise RuntimeError("Timed out in real Blender GUI")
            # Maximized file browsing temporarily replaces the screen/region.
            browsers = [(w,a) for w in wm.windows for a in w.screen.areas if a.type=="FILE_BROWSER"]
            reg = next((r for r in area.regions if r.type == "UI"),None)
            if not browsers and reg and reg.active_panel_category != "Surface":
                try:
                    reg.active_panel_category = "Surface"
                except (TypeError, RuntimeError):
                    return .3
                area.tag_redraw()
            ob = bpy.data.objects["Cube"]
            mat = ob.active_material
            mine = [m.name for m in bpy.data.materials if m.get("surface_builtin_id") == MATERIAL]
            file_ready = False
            if browsers:
                _, a = browsers[0]
                sp = a.spaces.active
                params = sp.params
                if params is not None:
                    if Path(os.fsdecode(params.directory or b".")) != root/"exports":
                        params.directory = os.fsencode(root/"exports")
                    file_ready = True
            gain = (mat.node_tree.nodes[controls.CONTROL+"roughness"].inputs[1].default_value
                    if mat and controls.META in mat else None)
            data = dict(category=state.category, asset=state.asset, materials=mine, active=mat.name if mat else "",
                        gain=gain, renderer=renderer, window=[main.width,main.height],
                        region=[reg.x,reg.y,reg.width,reg.height] if reg else [], category_tab=reg.active_panel_category if reg else "",
                        editor_types=[a.type for w in wm.windows for a in w.screen.areas],
                        chooser=file_ready, pid=os.getpid())
            write_json(root/"ui.json", data)
            if (root/"save-request").exists():
                assert gain is not None and abs(gain-.5)<1e-5 and len(mine)==1
                assert len(list((root/"exports").glob("Surface-*/manifest.json")))==1
                assert bpy.ops.wm.save_as_mainfile(filepath=str(root/"display-result.blend"))=={"FINISHED"}
                bpy.ops.wm.quit_blender()
                return None
            return .20
        except Exception:
            traceback.print_exc()
            write_json(root/"ui-error.json",{"error":traceback.format_exc()})
            bpy.ops.wm.quit_blender()
    bpy.app.timers.register(tick, first_interval=1.0)


def reopen():
    import numpy as np
    assert bpy.app.background and not pack.exists() and not (root/"original-maps").exists()
    assert bpy.data.filepath == str(root/"display-result.blend")
    obj = bpy.data.objects["Cube"]
    mat = obj.active_material
    assert mat.name == MATERIAL and mat.asset_data and mat.library is None
    assert not bpy.data.libraries and mat.get("surface_builtin_id")==MATERIAL
    recipe, gains = controls.state(mat)
    assert abs(gains["roughness"]-.5)<1e-5 and abs(gains["metallic"]-1)<1e-5
    original = json.loads((root/"original.json").read_text())
    out, = (root/"exports").glob("Surface-*/manifest.json")
    rec = json.loads(out.read_text())
    assert rec["changed"] == ["roughness"] and rec["normal"]=="+Y"
    for k, digest in original.items():
        im=mat.node_tree.nodes[k].image
        assert im.packed_file and hashlib.sha256(im.packed_file.data).hexdigest()==digest
        assert im.colorspace_settings.name == ("sRGB" if k=="base_color" else "Non-Color")
        assert (sha(out.parent/(k+".png"))==digest) == (k!="roughness")
    def pixels(image):
        a=np.empty(len(image.pixels),np.float32); image.pixels.foreach_get(a)
        return a.reshape(-1,4)[:,0]
    result=bpy.data.images.load(str(out.parent/"roughness.png"), check_existing=False)
    result.colorspace_settings.name="Non-Color"
    before=pixels(mat.node_tree.nodes["roughness"].image)
    after=pixels(result)
    err = float(np.max(np.abs(after - .5*before)))
    assert after.size==N*N and err<2/65535
    write_json(root/"reopen.json",dict(pixels=after.size,max_roughness_error=err,packed_channels=len(original),
               sha256=sha(Path(bpy.data.filepath)),reader_pid=os.getpid(),source_removed=True))


{"fixture":fixture,"ui":ui,"reopen":reopen}[phase]()
