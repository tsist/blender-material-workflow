"""Session-only part selection. A trusted external CLI writes new candidates only."""
import hashlib
import json
import math
import os
from pathlib import Path
import subprocess
import uuid

import bpy
from bpy.app.handlers import persistent

from ..jobs import digest, read, require, sha, write
from ..builtin_library import tile_picker
from . import controls
from .author.contract import MARK, SCHEMA, STAMP, cell_at, cell_rect, check_record, refs


# No executable, write destination or command line is taken from a material.
_backend = _workspace = _pending = None
_view = {}
_last = {}
_classes = []
_epoch = 0
_SKIP = {"SKIP_SAVE"}
_LABELS = {**controls.LABELS, "base_color":"底色", "normal":"法线", "height":"高度",
           "detail_normal":"细节法线", "displacement":"位移", "ao":"遮蔽"}


def _local(value, *, directory=False):
    p = Path(value)
    require(p.is_absolute() and len(p.drive) == 2 and ":" not in str(p)[2:]
            and ".." not in p.parts and p.resolve() == p
            and (p.is_dir() if directory else p.is_file()), "请选择现有本地绝对路径，不能经过链接")
    return p


def _trust(value):
    path = _local(value)
    require(path.name.lower() == "blenderctl.ps1", "仅可选择可信项目的 blenderctl.ps1")
    dispatcher = _local(path.parent/"tools/blenderctl/launcher.py")
    pwsh = _local(Path(os.environ["ProgramFiles"])/"PowerShell/7/pwsh.exe")
    return path, pwsh, sha(path), sha(dispatcher)


def _record(mat):
    require(mat and MARK in mat and not mat.library, "请选择本地创作工程的材质")
    text = mat[MARK]
    require(isinstance(text,bpy.types.Text) and not text.library and not text.use_module
            and not text.filepath, "需要内嵌的分件记录")
    record = check_record(json.loads(text.as_string()))
    require(mat[STAMP] == digest([record,mat[controls.META]]), "记录已变动，请使用匹配的版本")
    return record


def _material(context):
    obj = getattr(context,"active_object",None) or context.view_layer.objects.active
    return getattr(obj, "active_material", None)


def _binding(mat):
    return digest([_epoch, bpy.data.filepath, mat.session_uid, mat[STAMP]])


def _at_uv(mat, spec, uv):
    u, v = uv
    if "grid" in spec:
        # Grid coordinates need no texture reads, including the split 8K ceramic cell.
        return cell_at(spec,u,v)["id"]
    w,h = spec["recipe"]["resolution"]
    index = (math.floor((v % 1)*h) % h)*w + math.floor((u % 1)*w) % w
    keys = sorted({r["sha256"] for r in refs(spec)})
    hits = []
    require(w*h*len(spec["layers"]) <= 16*1024*1024, "多层大图请直接按名称选分件")
    for layer in spec["layers"]:
        i = keys.index(layer["mask"]["sha256"])
        image = mat[MARK]["input_%04d" % i]
        require(image and image.packed_file and not image.is_dirty and tuple(image.size)==(w,h),
                "分件遮罩丢失或有改动")
        pixels = image.pixels
        stride = len(pixels)//(w*h)
        require(stride in (1,3,4), "遮罩不可读")
        if pixels[index*stride] > .5:
            hits.append(layer["id"])
    require(hits,"此处没有可改分件")
    require(len(hits)==1,"此处有重叠，请按名称选择 " + "、".join(hits[:4]))
    return hits[0]


def _clear(self=None,context=None):
    _view.clear()


@persistent
def _loaded(*_):
    global _epoch
    tile_picker.close()
    _epoch += 1
    _clear()


class SURFACE_PG_author(bpy.types.PropertyGroup):
    binding: bpy.props.StringProperty(options=_SKIP)
    part: bpy.props.StringProperty(options=_SKIP, update=_clear)
    uv: bpy.props.FloatVectorProperty(name="UV", size=2, default=(.5,.5), min=-1024, max=1024,
                                    precision=6, options=_SKIP, update=_clear)
    gain: bpy.props.FloatVectorProperty(name="线性 RGB 倍率", size=3, min=0, max=4,
                                      default=(1,1,1), precision=5, options=_SKIP, update=_clear)
    enabled: bpy.props.BoolProperty(name="显示此层", options=_SKIP, update=_clear)


def _select(context, part):
    state = context.window_manager.surface_author
    state.binding = state.part = ""
    mat = _material(context)
    spec = _record(mat)["spec"]
    key = part or _at_uv(mat, spec, state.uv)
    selected = next((item for item in spec["layers"] if item["id"] == key), None)
    require(selected, "该位置没有已确认的可改区域")
    state.part = key
    state.binding = _binding(mat)
    if selected["kind"] == "tint":
        state.gain = selected["gain"]
    else:
        state.enabled = selected["enabled"]


class SURFACE_OT_author_select(bpy.types.Operator):
    bl_idname = "surface.author_select"
    bl_label = "选择分件"
    bl_description = "用分件名称或当前 UV 数值定位。U 向右，V 向上，超出单周期时循环取样"
    part: bpy.props.StringProperty(options=_SKIP)

    def execute(self,context):
        try:
            _select(context,self.part)
            return {"FINISHED"}
        except Exception as exc:
            self.report({"WARNING"},str(exc))
            return {"CANCELLED"}


class SURFACE_MT_author_parts(bpy.types.Menu):
    bl_label = "可改分件"

    def draw(self,context):
        for item in _record(_material(context))["spec"]["layers"]:
            title = item["label"] + "  ·  " + item["id"]
            self.layout.operator("surface.author_select",text=title).part = item["id"]


class SURFACE_OT_author_path(bpy.types.Operator):
    bl_idname = "surface.author_path"
    bl_label = "选择可信后台"
    bl_description = "仅选择你信任的本地项目脚本 blenderctl.ps1，检查与生成时会运行它"
    filepath: bpy.props.StringProperty(subtype="FILE_PATH",options=_SKIP)
    relative_path: bpy.props.BoolProperty(default=False,options={"HIDDEN","SKIP_SAVE"})
    filter_glob: bpy.props.StringProperty(default="*.ps1",options={"HIDDEN","SKIP_SAVE"})

    def invoke(self,context,event):
        context.window_manager.fileselect_add(self)
        return {"RUNNING_MODAL"}

    def execute(self,context):
        global _backend
        try:
            require(_pending is None,"请等当前任务结束")
            _backend = _trust(self.filepath)
            _clear()
            return {"FINISHED"}
        except Exception as exc:
            self.report({"WARNING"},str(exc))
            return {"CANCELLED"}


class SURFACE_OT_author_folder(bpy.types.Operator):
    bl_idname = "surface.author_folder"
    bl_label = "选择改款工作目录"
    bl_description = "每次检查都写入所选目录下的新子目录"
    directory: bpy.props.StringProperty(subtype="DIR_PATH",options=_SKIP)
    relative_path: bpy.props.BoolProperty(default=False,options={"HIDDEN","SKIP_SAVE"})

    def invoke(self,context,event):
        context.window_manager.fileselect_add(self)
        return {"RUNNING_MODAL"}

    def execute(self,context):
        global _workspace
        try:
            require(_pending is None,"请等当前任务结束")
            _workspace = _local(self.directory,directory=True)
            _clear()
            return {"FINISHED"}
        except Exception as exc:
            self.report({"WARNING"},str(exc))
            return {"CANCELLED"}


def _snapshot(context):
    mat = _material(context)
    state = context.window_manager.surface_author
    record = _record(mat)
    require(bpy.data.is_saved and not bpy.data.is_dirty, "请先另存创作副本，再检查范围")
    require(state.binding==_binding(mat) and state.part, "请重新选择分件")
    require(len(bpy.data.objects)==1 and not bpy.data.libraries and
            mat.users-int(mat.use_fake_user)==1 and not any(im.is_dirty for im in bpy.data.images
            if im.source=="FILE"), "请将已修改图像打包并保存到独立创作副本")
    source = _local(bpy.data.filepath)
    require(source.suffix.lower()==".blend", "需要已保存的创作工程")
    part = next(v for v in record["spec"]["layers"] if v["id"]==state.part)
    if part["kind"]=="tint":
        value = [round(float(x),6) for x in state.gain]
        edit = dict(id=state.part,gain=value)
        require(value!=[round(x,6) for x in part["gain"]],"请先调整所选分件的颜色")
    else:
        edit = dict(id=state.part,enabled=state.enabled)
        require(state.enabled!=part["enabled"],"请先切换所选分件的显示状态")
    _, gains = controls.state(mat)
    inherited = {k:v for k,v in gains.items() if v!=1}
    stat = source.stat()
    return dict(binding=state.binding,path=str(source),parent=digest(record),
                file=(stat.st_ino,stat.st_mtime_ns,stat.st_size),
                revision=record["revision"],edit=edit,inherit=inherited)


def _jobs(root):
    # The per-click request folder must never reset the shared branch heads.
    folder=_local(root.parent,directory=True)/"Surface-author-jobs"
    folder.mkdir(exist_ok=True)
    return _local(folder,directory=True)


def _artifact(jobs, kind, value, suffix):
    path = _local(value)
    base = jobs/"surface"/"authors"/kind
    require(path.is_relative_to(base) and path.suffix.lower()==suffix and path.stat().st_nlink==1,
            "结果超出本次工作目录或类型不符")
    return path


def _command(backend,root,request,pin):
    script,pwsh,_,_ = backend
    require(_trust(script)==backend,"后台脚本已变化，请重新选择")
    return [str(pwsh),"-NoProfile","-NonInteractive","-File",str(script),
            "--compact","--timeout","1800","--jobs-dir",str(root),"surface",
            "tile-author","--request",str(request),"--expected-sha256",pin]


def _fingerprint(path):
    # Keep the viewport responsive even with a packed 8K file.
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda:stream.read(8<<20),b""):
            h.update(block)
            yield .01
    return h.hexdigest()


def _remember(data,author,manifest):
    _last.clear()
    _last.update(project=data["project"],workspace=_workspace,revision=data["revision"],
                 last_author=author,last_manifest=manifest)


def _recover(binding,project):
    """Only consult the committed head, never guess by directory modification time."""
    require((_workspace/"Surface-author-jobs").is_dir(),"请选择原来生成候选时使用的工作目录")
    jobs=_local(_workspace/"Surface-author-jobs",directory=True)
    base=jobs/"surface"/"authors"
    latest=base/"heads"/(digest([project,"main"])+".json")
    require(latest.is_file(),"此目录没有该创作工程的新版本")
    path=_artifact(jobs,"heads",latest,".json")
    head=read(path)
    key=head["candidate"]
    require(isinstance(key,str) and len(key)==32 and all(c in "0123456789abcdef" for c in key),
            "版本位置无效")
    dest=base/"candidates"/key
    receipt=dest/"receipt.json"
    if not receipt.exists() and head.get("receipt_sha256"):
        receipt=dest/".author-pending.json"
    meta=read(_artifact(jobs,"candidates",receipt,".json"),head.get("receipt_sha256"))
    author=_artifact(jobs,"candidates",dest/"author.blend",".blend")
    manifest=_artifact(jobs,"candidates",dest/"textures"/"manifest.json",".json")
    stamp=yield from _fingerprint(author)
    require(meta["project"]==project and meta["branch"]=="main" and
            all(meta[k]==head[k] for k in ("record_sha256","author_sha256","revision")) and
            meta["author_sha256"]==stamp and sha(manifest)==meta["manifest_sha256"] and read(path)==head,
            "最新版本或清单已变动")
    require(_binding(_material(bpy.context))==binding,"已切换创作工程")
    _remember(meta,author,manifest)
    _view.update(message="已核对同目录最新候选",author=author,manifest=manifest)


def _task(kind,snapshot,root,backend,approved):
    source = Path(snapshot["path"])
    stamp = yield from _fingerprint(source)
    require(_snapshot(bpy.context)==snapshot,"创作副本或选项已变，请重新检查")
    if kind=="build":
        require(approved["source"]==stamp,"源文件已变化，请重新检查")
        require(sha(approved["plan"]["path"])==approved["plan"]["sha256"]
                and sha(approved["preview"])==approved["preview_sha"],"计划或高亮图已变化")
        body = dict(schema=SCHEMA,op="build",plan=approved["plan"])
    else:
        body = dict(schema=SCHEMA,op="plan",source=dict(path=str(source),sha256=stamp),
                    revision=snapshot["revision"],edit=snapshot["edit"],inherit=snapshot["inherit"])
    request = root/(kind+".json")
    pin = write(request,body)
    if kind=="export":
        _view.update(message="已写出检查请求，尚未执行",request=request)
        return
    jobs = _jobs(root)
    args = _command(backend,jobs,request,pin)
    env = {k:v for k,v in os.environ.items() if not k.startswith(("BLENDER_","BLENDERCTL_","PYTHON"))}
    env.update(TMP=str(root),TEMP=str(root),PYTHONDONTWRITEBYTECODE="1",PYTHONIOENCODING="utf-8")
    reply = root/(kind+"-result.json")
    with reply.open("xb") as out, (root/(kind+"-errors.txt")).open("xb") as err:
        proc = subprocess.Popen(args,cwd=backend[0].parent,env=env,stdin=subprocess.DEVNULL,
                                stdout=out,stderr=err,shell=False,creationflags=subprocess.CREATE_NO_WINDOW)
    _view["message"] = "正在检查范围…" if kind=="plan" else "正在创建独立候选…"
    while proc.poll() is None:
        yield .4
    require(_snapshot(bpy.context)==snapshot,"界面已切换，结果留在工作目录，请重新检查")
    require(reply.stat().st_size,"本地后台没有返回结果，请查看工作目录")
    result = read(reply)
    require(proc.returncode==0 and result.get("ok") is True,
            (result.get("error") or {}).get("message","后台不可用，可单独导出检查请求"))
    data=result["data"]
    if kind=="plan":
        plan=_artifact(jobs,"plans",data["plan"],".json")
        preview=_artifact(jobs,"plans",data["preview"],".png")
        frozen=read(plan,data["plan_sha256"])
        require(plan.parent==preview.parent and frozen["parent"]==snapshot["parent"]
                and frozen["schema"]=="surface.tile.author.plan.v1" and frozen["branch"]=="main"
                and all(frozen[k]==body[k] for k in ("source","revision","edit","inherit"))
                and sorted(frozen["allowed"])==data["channels"]
                and frozen["selection_sha256"]==sha(preview),"计划内容或高亮图已变，请重新检查")
        _view.update(message="请核对橙色选区和联动通道",preview=preview,
                     preview_sha=frozen["selection_sha256"],source=stamp,channels=data["channels"],
                     plan=dict(path=str(plan),sha256=data["plan_sha256"]))
    else:
        require(data["plan_sha256"]==approved["plan"]["sha256"] and
                data["revision"]==snapshot["revision"]+1,"结果与当前计划不匹配")
        author=_artifact(jobs,"candidates",data["author"],".blend")
        manifest=_artifact(jobs,"candidates",data["manifest"],".json")
        actual=yield from _fingerprint(author)
        require(_snapshot(bpy.context)==snapshot and data["project"]==_record(_material(bpy.context))["project"]
                and actual==data["author_sha256"] and manifest.parent.parent==author.parent
                and sha(manifest)==data["manifest_sha256"],"候选或清单与当前改款不符，请重新核对")
        _remember(data,author,manifest)
        _view.update(message="已生成候选，原工程保持不变",author=author,manifest=manifest)


def _tick():
    global _pending
    try:
        return next(_pending)
    except StopIteration:
        pass
    except Exception as exc:
        _view.pop("plan",None)
        message=str(exc)
        if "stale author revision" in message:
            message="此版本已有更新，请从最新创作候选继续修改"
        elif "completely hidden" in message:
            message="这个分件已被上层完全遮住，请先检查上层"
        _view.update(message=message,error=True)
    _pending = None
    for window in bpy.context.window_manager.windows:
        for area in window.screen.areas:
            if area.type=="VIEW_3D":
                area.tag_redraw()
    return None


def _begin(context,kind):
    global _pending
    require(_pending is None,"请等当前任务结束")
    require(_workspace,"请选择工作目录")
    if kind=="recover":
        mat=_material(context)
        record=_record(mat)
        binding=_binding(mat)
        _view.clear()
        _view.update(message="正在核对最新版本…",snapshot={"binding":binding})
        _pending=_recover(binding,record["project"])
        if not bpy.app.background:
            bpy.app.timers.register(_tick,first_interval=.01,persistent=True)
        return
    require(_backend or kind=="export","请选择可信后台，或单独导出请求")
    snap = _snapshot(context)
    approved = _view.copy()
    if kind=="build":
        require(approved.get("plan") and approved["snapshot"]==snap,"计划已失效，请重新检查")
        root=_local(approved["root"],directory=True)
        require(root.parent==_workspace,"工作目录已变化")
    else:
        root = _local(_workspace,directory=True)/("Surface-"+uuid.uuid4().hex)
        root.mkdir()
    _view.clear()
    _view.update(message="正在核对源文件…",snapshot=snap,root=root)
    _pending = _task(kind,snap,root,_backend,approved)
    if not bpy.app.background:
        bpy.app.timers.register(_tick,first_interval=.01,persistent=True)


class SURFACE_OT_author_run(bpy.types.Operator):
    bl_idname = "surface.author_run"
    bl_label = "分件改款"
    bl_description = "仅使用已保存的创作副本，保留当前窗口，输出到新目录"
    action: bpy.props.EnumProperty(items=[("plan","检查范围",""),("build","生成候选",""),
                                         ("export","只导出请求",""),("recover","找回同目录最新版本","")],options=_SKIP)

    def execute(self,context):
        try:
            _begin(context,self.action)
            return {"FINISHED"}
        except Exception as exc:
            self.report({"WARNING"},str(exc))
            return {"CANCELLED"}


class SURFACE_OT_author_copy(bpy.types.Operator):
    bl_idname="surface.author_copy"
    bl_label="复制路径"
    key: bpy.props.StringProperty(options=_SKIP)
    def execute(self,context):
        data=_view
        if self.key in {"last_author","last_manifest"}:
            if (_last.get("workspace")!=_workspace or
                    _last.get("project")!=_record(_material(context))["project"]):
                return {"CANCELLED"}
            data=_last
        elif self.key not in {"root","author","manifest","request","preview"}:
            return {"CANCELLED"}
        if self.key not in data:
            return {"CANCELLED"}
        context.window_manager.clipboard=str(data[self.key])
        self.report({"INFO"},"已复制路径")
        return {"FINISHED"}


def _draw(layout,mat):
    record=_record(mat)
    spec=record["spec"]
    wm=bpy.context.window_manager.surface_author
    selected = next((v for v in spec["layers"] if wm.binding==_binding(mat) and v["id"]==wm.part),None)
    layout.label(text="分件改款  ·  所有重复周期同步变化",icon="INFO")
    form=layout.column()
    form.enabled=(_pending is None)
    form.operator("surface.author_pick",icon="EYEDROPPER").inspect_scope=False
    form.menu("SURFACE_MT_author_parts",text=selected["label"] if selected else "按名称选择分件")
    line=form.row(align=True)
    line.prop(wm,"uv",index=0,text="U")
    line.prop(wm,"uv",index=1,text="V")
    line.operator("surface.author_select",text="定位").part=""
    if (_last.get("project")==record["project"] and _last.get("workspace")==_workspace
            and "author" not in _view):
        form.label(text=f"上次核对的候选  ·  第 {_last['revision']} 版")
        line=form.row(align=True)
        line.operator("surface.author_copy",text="复制创作路径").key="last_author"
        line.operator("surface.author_copy",text="复制贴图清单路径").key="last_manifest"
    if not selected:
        return
    form.label(text=selected["id"])
    if "grid" in spec:
        cells=spec["grid"]["cells"]
        cell=next(c for c in cells if c["id"]==wm.part)
        peers=sum(c["mould"]==cell["mould"] for c in cells)-1
        form.label(text=f"第 {cell['row']+1} 行 第 {cell['col']+1} 列  ·  同模另有 {peers} 块")
        x,y,w,h=cell_rect(spec,wm.part)
        width,height=spec["recipe"]["resolution"]
        if x+w>width or y+h>height:
            form.label(text="周期两边对应同一分件",icon="INFO")
    if selected["kind"]=="tint":
        form.label(text="线性底色倍率")
        line=form.row(align=True)
        for i,name in enumerate("RGB"):
            line.prop(wm,"gain",index=i,text=name)
    else:
        form.prop(wm,"enabled")
    folders=form.row(align=True)
    folders.operator("surface.author_folder",text="工作目录  ·  "+(_workspace.name if _workspace else "选择"),
                     icon="FILE_FOLDER")
    if _workspace:
        folders.operator("surface.author_run",text="找回最新",icon="RECOVER_LAST").action="recover"
    form.operator("surface.author_path",text="可信后台  ·  "+(_backend[0].parent.name if _backend else "选择"),
                  icon="FILE_SCRIPT")
    if bpy.data.is_dirty or not bpy.data.is_saved:
        form.label(text="请先另存创作副本",icon="INFO")
    buttons=form.row(align=True)
    buttons.enabled=bool(_workspace and bpy.data.is_saved and not bpy.data.is_dirty)
    if _backend:
        buttons.operator("surface.author_run",text="高亮并检查范围").action="plan"
    buttons.operator("surface.author_run",text="只导出请求").action="export"
    if _view.get("snapshot",{}).get("binding")!=wm.binding:
        return
    layout.label(text=_view["message"][:110],icon="ERROR" if _view.get("error") else "INFO")
    if "plan" in _view:
        large=layout.row()
        large.scale_y=1.35
        large.operator("surface.author_pick",text="放大检查选区",icon="ZOOM_IN").inspect_scope=True
        channels=_view["channels"]
        for i in range(0,len(channels),3):
            layout.label(text="联动  ·  "+"、".join(_LABELS.get(k,k) for k in channels[i:i+3]))
        for key,value in _view["snapshot"]["inherit"].items():
            layout.label(text=f"保留  ·  {_LABELS.get(key,key)} × {value:g}")
        run=layout.row()
        run.enabled=not bpy.data.is_dirty and _pending is None
        run.operator("surface.author_run",text="按此范围生成独立候选",icon="DUPLICATE").action="build"
    for key,title in (("preview","高亮图"),("request","请求"),("author","创作候选"),
                      ("manifest","贴图清单"),("root","工作目录")):
        if key in _view:
            layout.operator("surface.author_copy",text="复制"+title+"路径").key=key


def draw(layout,material):
    if not material or controls.META not in material:
        return
    if MARK not in material:
        layout.label(text="成品材质  ·  分件改款请用创作工程",icon="INFO")
        return
    box=layout.box()
    try:
        _draw(box,material)
    except Exception:
        box.label(text="作者记录不可用，请核对工程与版本",icon="ERROR")


def register():
    if _classes:
        return
    try:
        for cls in (SURFACE_PG_author,SURFACE_OT_author_select,SURFACE_MT_author_parts,
                    tile_picker.SURFACE_OT_author_pick,
                    SURFACE_OT_author_path,SURFACE_OT_author_folder,SURFACE_OT_author_run,SURFACE_OT_author_copy):
            bpy.utils.register_class(cls)
            _classes.append(cls)
        bpy.types.WindowManager.surface_author=bpy.props.PointerProperty(type=SURFACE_PG_author,
                                                                         options=_SKIP)
        bpy.app.handlers.load_pre.append(_loaded)
    except Exception:
        unregister()
        raise


def unregister():
    global _pending,_workspace,_backend
    tile_picker.close()
    if bpy.app.timers.is_registered(_tick):
        bpy.app.timers.unregister(_tick)
    if _pending is not None:
        _pending.close()
        _pending=None
    if _loaded in bpy.app.handlers.load_pre:
        bpy.app.handlers.load_pre.remove(_loaded)
    if hasattr(bpy.types.WindowManager,"surface_author"):
        del bpy.types.WindowManager.surface_author
    while _classes:
        bpy.utils.unregister_class(_classes.pop())
    _backend=_workspace=None
    _last.clear()
    _loaded()
