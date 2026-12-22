"""The extension owns the UI and loader. Local content survives extension upgrades."""
from contextlib import contextmanager
from pathlib import Path
import os
import sys
import re

from ..jobs import Failure, read, sha


SCHEMA = "surface.builtin.v1"
_TAG, _HASH = "surface_builtin_id", "surface_builtin_sha256"


def default_root():
    """Use the same explicit pack in the sidebar and isolated CLI receivers."""
    configured = os.environ.get("SURFACE_BUILTIN_LIBRARY")
    if configured:
        return Path(configured)
    try:
        import bpy
    except ImportError:
        if sys.platform == "linux":
            config = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
            if not config.is_absolute():
                config = Path.home() / ".config"
            data = config / "blender/5.3/datafiles"
        else:
            data = Path(os.environ["APPDATA"]) / "Blender Foundation/Blender/5.3/datafiles"
    else:
        data = Path(bpy.utils.user_resource("DATAFILES") or
                    Path(bpy.utils.resource_path("USER")) / "datafiles")
    return data / "surface_workflow/builtin_library"


def _check(ok, message):
    if not ok:
        raise ValueError(message)


def _root(root):
    base = Path(root) if root else default_root()
    local = (base.anchor == "/" if sys.platform == "linux" else
             re.fullmatch("[a-zA-Z]:", base.drive) and ":" not in str(base)[2:])
    _check(local and base.is_absolute() and ".." not in base.parts
           and base.resolve() == base, "内容包须使用本地绝对路径，不能经由目录链接")
    return base


def _path(base, name, suffixes):
    _check(isinstance(name, str) and name and "\\" not in name
           and not re.search(r'[<>:"|?*\x00-\x1f]', name)
           and all(s and s not in (".", "..") and not s.endswith((".", " "))
                   and not re.fullmatch(r"(?i)(con|aux|nul|prn|com\d|lpt\d)(\..*)?", s)
                   for s in name.split("/")), "非法的内容包相对路径")
    path = base / name
    _check(path.suffix.lower() in suffixes and path.resolve() == path and path.is_relative_to(base),
           "内容文件须直接位于包内，且格式正确")
    return path


def list_assets(root=None, category=None):
    """Read the index only. The selected file is pinned and verified at use time."""
    base = _root(root)
    try:
        index = _path(base, "index.json", {".json"})
        if sys.platform == "linux":
            from .linux_snapshot import catalog_index
            with catalog_index(index) as source:
                manifest = read(source)
        else:
            manifest = read(index)
    except (Failure, ValueError, OSError, RecursionError) as error:
        raise ValueError(f"无法读取内置库清单 {base / 'index.json'}：{error}") from error
    rows = manifest.get("items")
    _check(manifest.get("schema") == SCHEMA and isinstance(rows, list) and len(rows) <= 4096,
           "清单须为 surface.builtin.v1，items 最多 4096 项")
    seen = set()
    for row in rows:
        _check(isinstance(row, dict) and all(isinstance(row.get(key), str)
               and row[key].strip() and row[key].isprintable()
               for key in ("id", "name", "category", "version", "file", "material", "sha256")),
               "材质条目缺少必填项或含无效文本")
        key = row["id"].casefold()
        _check(re.fullmatch("[a-zA-Z0-9][a-zA-Z0-9_.-]{0,62}", row["id"]) and key not in seen,
               "材质 ID 无效或重复：" + row["id"])
        seen.add(key)
        _check(re.fullmatch("[0-9a-f]{64}", row["sha256"]), "缺少有效的 SHA-256")
        _check(isinstance(row.get("description", ""), str), "说明必须是文字")
        _path(base, row["file"], {".blend"})
        if "preview" in row:
            _path(base, row["preview"], {".png", ".jpg", ".jpeg"})
    return [row for row in rows if category is None or row["category"] == category]


@contextmanager
def _verified(path, expected):
    # The receiver must consume the exact bytes whose digest matched, not reopen
    # a mutable pathname after hashing. POSIX read permissions are not a write lock.
    if sys.platform == "linux":
        from .linux_snapshot import verified_blend
        with verified_blend(path, expected) as source:
            yield source
        return
    # Same Windows FILE_SHARE_READ pin as transfer.frozen.
    import _winapi
    try:
        handle = _winapi.CreateFile(str(path), _winapi.GENERIC_READ, 1, 0, _winapi.OPEN_EXISTING, 0, 0)
    except OSError as exc:
        raise ValueError(f"材质文件缺失或不可用：{path}") from exc
    try:
        _check(path.resolve() == path and sha(path) == expected, "材质文件已变化，请核对内容包")
        yield path
    finally:
        _winapi.CloseHandle(handle)


def _validate(mat):
    _check(mat and mat.library is None and not mat.animation_data and mat.node_tree,
           "需要无外链、无动画的原生节点材质")
    pending, visited = [mat.node_tree], set()
    while pending:
        tree = pending.pop()
        if tree in visited:
            continue
        visited.add(tree)
        _check(not tree.library and not tree.animation_data, "节点树含外部依赖或动画")
        for node in tree.nodes:
            if node.type == "GROUP":
                _check(node.node_tree, "节点组缺失")
                pending.append(node.node_tree)
            if node.type in {"TEX_IMAGE", "TEX_ENVIRONMENT"}:
                image = node.image
                _check(image and not image.library and image.source == "FILE" and image.packed_file,
                       f"贴图未打包或缺失：{node.name}")
            _check(node.type not in {"SCRIPT", "UNDEFINED"}, "材质含脚本或未知节点")


def _append(row, path):
    import bpy
    groups = (bpy.data.materials, bpy.data.node_groups, bpy.data.images, bpy.data.libraries)
    original = {block for blocks in groups for block in blocks}
    try:
        with _verified(path, row["sha256"]) as source:
            with bpy.data.libraries.load(str(source), link=False) as (src, dst):
                _check(src.materials == [row["material"]] and not any(
                    getattr(src, key) for key in dir(src)
                    if not key.startswith("_") and key not in ("materials", "images", "node_groups")
                    and isinstance(getattr(src, key), list)),
                    "文件须仅含指定材质及其节点与贴图")
                dst.materials = [row["material"]]
            mat, = dst.materials
            _check(mat and mat not in original and mat.asset_data, "无法追加指定的材质资产")
            _validate(mat)
            mat[_TAG], mat[_HASH] = row["id"], row["sha256"]
            mat.use_fake_user = True
            return mat
    except Exception:
        # A failed append must not remove unrelated orphans from the user's scene.
        created = {block for blocks in groups for block in blocks} - original
        if created:
            bpy.data.batch_remove(ids=created)
        raise


def _slot(obj, slot):
    if obj is None:
        _check(slot is None, "只追加时不指定材质槽")
        return None
    import bpy
    _check(obj.type == "MESH" and obj.mode == "OBJECT" and obj.is_editable
           and obj.data.is_editable and obj.name in bpy.context.scene.objects
           and len(obj.users_scene) == 1, "请选择当前场景可独立编辑的网格并进入物体模式")
    index = obj.active_material_index if slot is None else slot
    _check(type(index) is int and 0 <= index < max(1, len(obj.material_slots)), "材质槽超出范围")
    if not obj.material_slots:
        _check(obj.data.users == 1, "空槽网格由多个物体共用，请先创建独立网格")
    return index


def use_asset(asset_id, *, root=None, obj=None, slot=None, reuse=True, expected_sha256=None):
    """Append a packed Material. Optionally assign to one object's active or numbered slot."""
    import bpy
    base = _root(root)
    row = next((item for item in list_assets(base) if item["id"] == asset_id), None)
    _check(row, "内置库没有该材质：" + str(asset_id))
    _check(expected_sha256 is None or expected_sha256 == row["sha256"], "清单版本已更新，请刷新")
    index = _slot(obj, slot)
    matches = [m for m in bpy.data.materials if not m.library and m.get(_TAG) == asset_id
               and m.get(_HASH) == row["sha256"]] if reuse else []
    _check(len(matches) <= 1, "工程中有多个同源版本，请取消复用以追加原版")
    path = _path(base, row["file"], {".blend"})
    try:
        if matches:
            mat = matches[0]
            _validate(mat)
        else:
            mat = _append(row, path)
        if obj is not None:
            if obj.material_slots:
                target = obj.material_slots[index]
                if obj.data.users > 1 and target.link == "DATA":
                    target.link = "OBJECT"
                target.material = mat
            else:
                obj.data.materials.append(mat)
        return mat
    except (OSError, RuntimeError, TypeError) as exc:
        raise ValueError(f"取用 {asset_id} 失败：{exc}") from exc
