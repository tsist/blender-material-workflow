"""Session-local content browser. Never write preferences or load files on panel draw."""
from contextlib import ExitStack
import sys

import bpy
import bpy.utils.previews

from . import _path, _root, list_assets, use_asset


_rows = []
_error = ""
_thumbs = None
_registered = []
# Preview decoding can outlive load(). Keep verified copies until Blender drops
# its preview handles. Bound both disk use and the number of private folders.
_preview_sources = ExitStack()
_PREVIEW_BUDGET = 64 << 20
_PREVIEW_COUNT = 128


def _refresh(state):
    global _error
    _rows.clear()
    _thumbs.clear()
    _preview_sources.close()
    available = _PREVIEW_BUDGET
    _error = ""
    try:
        base = _root(state.root)
        _rows.extend(list_assets(base))
        for item in _rows:
            if item.get("preview"):
                path = _path(base, item["preview"], {".png", ".jpg", ".jpeg"})
                if sys.platform == "linux":
                    if available <= 0 or len(_thumbs) >= _PREVIEW_COUNT:
                        continue
                    from .linux_snapshot import thumbnail
                    try:
                        with ExitStack() as provisional:
                            source = provisional.enter_context(thumbnail(path, available))
                            _thumbs.load(item["id"], str(source), "IMAGE")
                            available -= source.stat().st_size
                            _preview_sources.enter_context(provisional.pop_all())
                    except (RuntimeError, OSError, ValueError):
                        pass  # Optional; only the verified private copy reaches the decoder.
                elif path.is_file() and path.stat().st_size <= 8 << 20:
                    try:
                        _thumbs.load(item["id"], str(path), "IMAGE")
                    except (RuntimeError, OSError):
                        pass  # A missing optional thumbnail never blocks a packed material.
    except (OSError, ValueError) as exc:
        _error = str(exc)
        _rows.clear()
    _select(state)


def _visible(state):
    return [row for row in _rows if not state.category or state.category == row["category"]]


def _select(state):
    if not _visible(state):
        state.category = ""
    rows = _visible(state)
    if not any(row["id"] == state.asset for row in rows):
        state.asset = rows[0]["id"] if rows else ""


def _current(state):
    return next((row for row in _visible(state) if row["id"] == state.asset), None)


def _icon(row):
    preview = _thumbs.get(row["id"])
    return preview.icon_id if preview else 0


class SURFACE_PG_catalog(bpy.types.PropertyGroup):
    root: bpy.props.StringProperty(name="本地内容包", subtype="DIR_PATH", options={"SKIP_SAVE"},
        description="选择含 index.json 的可信本地目录。留空使用默认位置",
        update=lambda self, context: _refresh(self))
    category: bpy.props.StringProperty(options={"SKIP_SAVE"})
    asset: bpy.props.StringProperty(options={"SKIP_SAVE"})
    reuse: bpy.props.BoolProperty(name="复用工程内同版材质", default=True, options={"SKIP_SAVE"},
        description="保留当前材质的手动调整。取消勾选可独立追加出厂版本，不替换同名数据块")


class SURFACE_OT_catalog_refresh(bpy.types.Operator):
    bl_idname = "surface.catalog_refresh"
    bl_label = "刷新内置材质库"

    def execute(self, context):
        _refresh(context.window_manager.surface_builtin)
        if _error:
            self.report({"WARNING"}, _error)
        return {"FINISHED"}


class SURFACE_OT_catalog_select(bpy.types.Operator):
    bl_idname = "surface.catalog_select"
    bl_label = "选择分类或材质"
    bl_options = {"INTERNAL"}
    category: bpy.props.StringProperty()
    asset: bpy.props.StringProperty()

    def execute(self, context):
        state = context.window_manager.surface_builtin
        state.category, state.asset = self.category, self.asset
        _select(state)
        return {"FINISHED"}


class SURFACE_MT_categories(bpy.types.Menu):
    bl_label = "材质分类"

    def draw(self, context):
        for label in ["", *dict.fromkeys(item["category"] for item in _rows)]:
            op = self.layout.operator("surface.catalog_select", text=label or "全部分类")
            op.category, op.asset = label, ""


class SURFACE_MT_materials(bpy.types.Menu):
    bl_label = "内置材质"

    def draw(self, context):
        state = context.window_manager.surface_builtin
        for item in _visible(state):
            op = self.layout.operator("surface.catalog_select", icon_value=_icon(item),
                                      text=f"{item['name']}  ·  {item['version']}")
            op.category, op.asset = state.category, item["id"]


class SURFACE_OT_catalog_use(bpy.types.Operator):
    bl_idname = "surface.catalog_use"
    bl_label = "取用内置材质"
    bl_description = "只追加到工程，或赋给选中的活动网格当前材质槽。不会保存或修改原库"
    bl_options = {"UNDO"}
    assign: bpy.props.BoolProperty(default=False)

    def execute(self, context):
        state = context.window_manager.surface_builtin
        row = _current(state)
        obj = context.active_object if self.assign else None
        if not row:
            self.report({"WARNING"}, "请刷新内容包并选择材质")
            return {"CANCELLED"}
        if self.assign and (not obj or not obj.select_get()):
            self.report({"WARNING"}, "请选择活动网格，也可先只追加材质")
            return {"CANCELLED"}
        try:
            mat = use_asset(row["id"], root=state.root, obj=obj, reuse=state.reuse,
                            expected_sha256=row["sha256"])
        except (ValueError, OSError) as exc:
            self.report({"WARNING"}, str(exc))
            return {"CANCELLED"}
        self.report({"INFO"}, f"{obj.name if obj else '当前工程'}  ·  {mat.name}")
        return {"FINISHED"}


class SURFACE_PT_builtin(bpy.types.Panel):
    bl_idname = "SURFACE_PT_builtin"
    bl_label = "内置材质库"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "Surface"

    def draw(self, context):
        from ..tiling.controls import draw_controls
        layout = self.layout
        state = context.window_manager.surface_builtin
        top = layout.row(align=True)
        top.prop(state, "root", text="", placeholder="默认内容包")
        top.operator("surface.catalog_refresh", text="", icon="FILE_REFRESH")
        if _error:
            layout.label(text="内容包不可用，选择目录后刷新", icon="ERROR")
            layout.label(text=_error)
        elif not _rows:
            layout.operator("surface.catalog_refresh", text="读取本地内容包", icon="FILE_FOLDER")
        else:
            layout.menu("SURFACE_MT_categories", text=state.category or "全部分类", icon="FILTER")
            row = _current(state)
            if row:
                layout.menu("SURFACE_MT_materials", text=row["name"], icon="MATERIAL")
                box = layout.box()
                icon = _icon(row)
                if icon:
                    line = box.row()
                    line.alignment = "CENTER"
                    line.template_icon(icon_value=icon, scale=6)
                box.label(text=f"{row['id']}  ·  {row['category']}  ·  {row['version']}")
                for line in row.get("description", "").splitlines():
                    box.label(text=line)
                layout.prop(state, "reuse")
                group = layout.row(align=True)
                group.operator("surface.catalog_use", text="只追加", icon="APPEND_BLEND").assign = False
                assign = group.row(align=True)
                target = context.active_object
                assign.enabled = bool(target and target.select_get() and target.type == "MESH"
                                      and target.mode == "OBJECT")
                assign.operator("surface.catalog_use", text="应用到活动槽", icon="CHECKMARK").assign = True
                if not assign.enabled:
                    layout.label(text="应用时请在物体模式选中网格", icon="INFO")
                elif target.active_material:
                    layout.label(text=f"将替换 {target.name} 的 {target.active_material.name}", icon="INFO")
            else:
                layout.operator("surface.catalog_refresh", text="读取材质", icon="FILE_REFRESH")
        active = getattr(context.active_object, "active_material", None)
        if active:
            draw_controls(layout, active)


_CLASSES = (SURFACE_PG_catalog, SURFACE_OT_catalog_refresh, SURFACE_OT_catalog_select,
            SURFACE_MT_categories, SURFACE_MT_materials, SURFACE_OT_catalog_use, SURFACE_PT_builtin)


def register():
    global _thumbs
    try:
        _thumbs = bpy.utils.previews.new()
        for cls in _CLASSES:
            bpy.utils.register_class(cls)
            _registered.append(cls)
        bpy.types.WindowManager.surface_builtin = bpy.props.PointerProperty(type=SURFACE_PG_catalog)
        if getattr(bpy.context, "window_manager", None):
            _refresh(bpy.context.window_manager.surface_builtin)
    except Exception:
        unregister()
        raise


def unregister():
    global _thumbs
    if hasattr(bpy.types.WindowManager, "surface_builtin"):
        del bpy.types.WindowManager.surface_builtin
    while _registered:
        bpy.utils.unregister_class(_registered.pop())
    if _thumbs is not None:
        bpy.utils.previews.remove(_thumbs)
        _thumbs = None
    _preview_sources.close()
    _rows.clear()
