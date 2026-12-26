"""Read-only UV picking and inspection of a verified plan in the active viewport."""
import bpy

from ..jobs import require
from ..tiling.author.contract import cell_at

_active = None


def _preview_textures(path):
    """Split the two panels of the approved selection without editing bpy.data."""
    import gpu
    import numpy as np
    with bpy.data.temp_data() as temp:
        image=temp.images.load(str(path))
        w,h=image.size
        # The local backend emits an RGB8 pair with a five-pixel gutter.
        require(5<w<=1541 and w%2 and 0<h<=640 and not image.is_float and
                len(image.pixels)==4*w*h,"高亮图格式有误，请重新检查")
        rgba=np.empty(4*w*h,dtype=np.float32)
        image.pixels.foreach_get(rgba)
    rgba=rgba.reshape(h,w,4)
    width=(w-5)//2
    textures={}
    for n,x in ((1,0),(3,width+5)):
        pixels=np.ascontiguousarray(rgba[:,x:x+width]).reshape(-1)
        data=gpu.types.Buffer("FLOAT",len(pixels),pixels)
        textures[n]=gpu.types.GPUTexture((width,h),format="RGBA8",data=data)
    return textures


def layout(area, region, resolution):
    """The sidebar and toolbar may overlap the viewport in Blender's default theme."""
    left, right = 0, region.width
    for sub in area.regions:
        if sub.type not in {"UI", "TOOLS"} or sub.width < 3:
            continue
        a, b = sub.x-region.x, sub.x-region.x+sub.width
        if a <= 1:
            left = max(left, b)
        elif b >= region.width-1:
            right = min(right, a)
    w, h = resolution
    scale = min((right-left-60)/w, (region.height-148)/h)
    require(scale>0 and right-left>=320, "请先扩大三维视图")
    width, height = int(w*scale), int(h*scale)
    return (left+right-width)//2, (region.height-height)//2, width, height


def hit(rect, repeats, x, y):
    x0, y0, w, h = rect
    if x0 <= x < x0+w and y0 <= y < y0+h:
        return (((x-x0+.5)*repeats/w)%1, ((y-y0+.5)*repeats/h)%1)
    return None


def _cells(spec, focus, repeats, rect):
    """Clipped copies of a seam-split cell and its siblings in display coordinates."""
    if not focus:
        return
    ox,oy,width,height=rect
    grid=spec["grid"]
    w,h=spec["recipe"]["resolution"]
    sx,sy=grid["shift_px"]
    nx,ny=grid["columns"],grid["rows"]
    for c in grid["cells"]:
        if c["mould"]!=focus["mould"]:
            continue
        u=(c["col"]/nx+sx/w)%1
        v=(1-(c["row"]+1)/ny-sy/h)%1
        for j in range(-1,repeats):
            for i in range(-1,repeats):
                a,b=max(0,u+i),max(0,v+j)
                x,y=min(repeats,u+i+1/nx),min(repeats,v+j+1/ny)
                if x-a>1e-8 and y-b>1e-8:
                    yield c["id"]==focus["id"], (ox+width*a/repeats,oy+height*b/repeats,
                                                   width*(x-a)/repeats,height*(y-b)/repeats)


def _draw():
    import blf
    import gpu
    from gpu_extras.batch import batch_for_shader
    from gpu_extras.presets import draw_texture_2d
    ctx=bpy.context
    p=_active
    if not p or ctx.area!=p["area"] or ctx.region!=p["region"]:
        return
    old_blend=gpu.state.blend_get()
    try:
        spec=p["spec"]
        rect=layout(ctx.area,ctx.region,spec["recipe"]["resolution"])
        x,y,w,h=rect
        n=p["repeats"]
        shader=gpu.shader.from_builtin("UNIFORM_COLOR")
        def fill(boxes,rgba):
            vertices=[]
            for ax,ay,bw,bh in boxes:
                vertices.extend(((ax,ay),(ax+bw,ay),(ax+bw,ay+bh),(ax,ay),(ax+bw,ay+bh),(ax,ay+bh)))
            if vertices:
                shader.bind()
                shader.uniform_float("color",rgba)
                batch_for_shader(shader,'TRIS',{"pos":vertices}).draw(shader)
        def label(x,y,message,color=(1.,1.,1.,1.)):
            blf.size(0,14)
            blf.color(0,*color)
            blf.position(0,x,y,0)
            blf.draw(0,message)
        gpu.state.blend_set("ALPHA")
        fill([(0,0,ctx.region.width,ctx.region.height)],(.012,.019,.028,.94))
        if p.get("scope"):
            draw_texture_2d(p["scope"][n],(x,y),w,h)
            title="改款范围   "+("1 × 1" if n==1 else "3 × 3")
            label(x,y+h+18,title+"     R 切换重复      左键或 Esc 返回")
            label(x,y-27,p["name"]+"   ·   橙色为选中分件的可见区域",(1.,.52,.18,1.))
            label(x,y-51,"缩略图用于定位，实际改动以各通道允许范围为准。")
            return
        img=gpu.texture.from_image(p["image"])
        for j in range(n):
            for i in range(n):
                draw_texture_2d(img,(x+i*w/n,y+j*h/n),w/n,h/n,True)
        orange=(1.,.42,.07,1.)
        cyan=(.08,.86,.96,.96)
        edges={True:[],False:[]}
        focus=p["focus"]
        for on,(a,b,c,d) in _cells(spec,focus,n,rect):
            t=2 if on else 1
            edges[on].extend(((a,b,c,t),(a,b+d-t,c,t),(a,b,t,d),(a+c-t,b,t,d)))
        fill(edges[False],cyan)
        fill(edges[True],orange)
        title="周期底色   "+("1 × 1" if n==1 else "3 × 3")
        label(x,y+h+18,title+"     左键选取      R 切换重复      Esc 退出")
        if focus:
            label(x,y-27,focus["id"]+"    橙框为当前砖，蓝框为同模其他砖",orange)
        else:
            label(x,y-27,"选中一处会改变所有重复周期，重叠处请按名称选择",cyan)
        if p["notice"]:
            label(x,y-51,p["notice"][:80],orange)
    except Exception as exc:
        p["error"]=str(exc)
    finally:
        gpu.state.blend_set(old_blend)


def close():
    global _active
    p,_active=_active,None
    if not p:
        return
    bpy.types.SpaceView3D.draw_handler_remove(p["handle"],"WINDOW")
    try:
        p["area"].tag_redraw()
    except ReferenceError:
        pass


class SURFACE_OT_author_pick(bpy.types.Operator):
    bl_idname="surface.author_pick"
    bl_label="在图上点选"
    bl_description="在底色图选择分件或放大检查计划。按 R 查看跨边重复效果，Esc 返回"
    inspect_scope: bpy.props.BoolProperty(default=False,options={"HIDDEN","SKIP_SAVE"})

    @classmethod
    def poll(cls,context):
        return not bpy.app.background and context.area and context.area.type=="VIEW_3D" and not _active

    def invoke(self,context,event):
        global _active
        from ..tiling import author_ui as ui
        try:
            require(ui._pending is None,"请等当前任务结束")
            material=ui._material(context)
            spec=ui._record(material)["spec"]
            region=next(r for r in context.area.regions if r.type=="WINDOW")
            image=material.node_tree.nodes["base_color"].image
            require(image and image.packed_file and not image.is_dirty and
                    tuple(image.size)==tuple(spec["recipe"]["resolution"]),"请先核对底色输入")
            layout(context.area,region,spec["recipe"]["resolution"])
            state=context.window_manager.surface_author
            binding=ui._binding(material)
            focus=next((v for v in spec.get("grid",{}).get("cells",[])
                        if state.binding==binding and v["id"]==state.part),None)
            scope=None
            label=""
            if self.inspect_scope:
                view=ui._view
                require(view.get("plan") and view["snapshot"]==ui._snapshot(context)
                        and ui.sha(view["preview"])==view["preview_sha"],
                        "计划或高亮图已变化，请重新检查")
                scope=_preview_textures(view["preview"])
                require(ui.sha(view["preview"])==view["preview_sha"],"高亮图已变化，请重新检查")
                label=next(v["label"] for v in spec["layers"] if v["id"]==state.part)
            self._session=object()
            _active=dict(area=context.area,region=region,image=image,spec=spec,repeats=1,
                         scope=scope,name=label,
                         focus=focus,notice="",binding=binding,session=self._session,
                         handle=bpy.types.SpaceView3D.draw_handler_add(_draw,(),"WINDOW","POST_PIXEL"))
            context.window_manager.modal_handler_add(self)
            context.area.tag_redraw()
            return {"RUNNING_MODAL"}
        except Exception as exc:
            close()
            self.report({"WARNING"},str(exc))
            return {"CANCELLED"}

    def modal(self,context,event):
        from ..tiling import author_ui as ui
        p=_active
        if not p or p["session"]!=self._session:
            return {"CANCELLED"}
        try:
            if event.type in {"ESC","RIGHTMOUSE","WINDOW_DEACTIVATE"}:
                close()
                return {"CANCELLED"}
            require(not p.get("error"),p.get("error",""))
            require(context.area==p["area"] and context.area.type=="VIEW_3D" and
                    ui._binding(ui._material(context))==p["binding"],"窗口或材质已变，请重新选取")
            if event.type=="R" and event.value=="PRESS":
                p["repeats"]=4-p["repeats"]
                p["notice"]=""
                p["area"].tag_redraw()
            if p.get("scope"):
                if event.type=="LEFTMOUSE" and event.value=="PRESS":
                    close()
                    return {"FINISHED"}
                return {"RUNNING_MODAL"}
            if event.type in {"MOUSEMOVE","LEFTMOUSE","R"}:
                r=p["region"]
                rect=layout(p["area"],r,p["spec"]["recipe"]["resolution"])
                uv=hit(rect,p["repeats"],event.mouse_x-r.x,event.mouse_y-r.y)
                if uv and "grid" in p["spec"]:
                    p["focus"]=cell_at(p["spec"],*uv)
                if uv and event.type=="LEFTMOUSE" and event.value=="PRESS":
                    try:
                        key=ui._at_uv(ui._material(context),p["spec"],uv)
                        require(any(item["id"]==key for item in p["spec"]["layers"]),
                                "这块砖还没有确认过的可改区域")
                    except Exception as exc:
                        p["notice"]=str(exc)
                    else:
                        context.window_manager.surface_author.uv=uv
                        ui._select(context,key)
                        close()
                        return {"FINISHED"}
                p["area"].tag_redraw()
            return {"RUNNING_MODAL"}
        except Exception as exc:
            close()
            self.report({"WARNING"},str(exc))
            return {"CANCELLED"}

    def cancel(self,context):
        if _active and _active["session"]==self._session:
            close()
