"""Editable UV tile finishes. All shading lives in native nodes, including the controls."""
import hashlib
import json
import math
from pathlib import Path
import uuid

import bpy
from ..jobs import require, sha, write, digest
from .contract import BASIC, EXTRA, NORMALS, SPLIT

META = "surface_finish_v1"
CONTROL = "Finish | "
LABELS = dict(roughness="底材粗糙度", metallic="金属度", coat_weight="涂层覆盖",
              coat_roughness="涂层粗糙度", anisotropy="各向异性", transmission="透射",
              subsurface="次表面", anisotropic_rotation="切向转角")
KEYS = BASIC | EXTRA | NORMALS | SPLIT | {"microheight"}
HUES = ((.19,.30,.38),(.24,.36,.30),(.38,.25,.14))
_classes = []


def _fixed(mat):
    """Reject unsupported edits instead of exporting an out-of-date copy."""
    tree = mat.node_tree
    require(not mat.animation_data and not tree.animation_data, "请先移除动画或驱动")
    rows = []
    for n in tree.nodes:
        pins = []
        for i,s in enumerate(n.inputs):
            if s.is_linked or not hasattr(s,"default_value") or (n.name.startswith(CONTROL) and i==1):
                continue
            v = s.default_value
            pins.append([i, list(v) if hasattr(v,"__len__") and not isinstance(v,str) else v])
        attrs = {a:getattr(n,a) for a in ("operation","use_clamp","uv_map","space","convention",
            "projection","extension","interpolation","clamp","data_type","interpolation_type",
            "vector_type","direction_type","invert","subsurface_method","distribution","target",
            "is_active_output","axis") if hasattr(n,a)}
        if n.type=="TEX_IMAGE":
            require(n.image and n.image.packed_file and not n.image.is_dirty and n.image.source=="FILE",
                    "请先将图像更新打包 "+n.name)
            attrs.update(color=n.image.colorspace_settings.name,half=n.image.use_half_precision)
        rows.append((n.name,n.bl_idname,n.mute,pins,attrs))
    links=sorted((l.from_node.name,l.from_socket.identifier,l.to_node.name,l.to_socket.identifier,l.is_muted)
                 for l in tree.links)
    return digest([sorted(rows),links,mat.displacement_method,getattr(mat,"use_raytrace_refraction",False)])


def equip(mat,recipe,labels=None):
    from .cycles_signals import PORTS
    require(not mat.library and mat.users-int(mat.use_fake_user)==0 and not mat.get(META),
            "仅可在新的私有材质上添加控制")
    require(not set(recipe)&{"mapping","tangent","end_projection"}, "仅支持活动 UV 单周期")
    t=mat.node_tree
    labels=labels or {}
    frames=[]
    for i,name in enumerate(("01  基底与光泽  /  1 原值 · 0 关闭","02  涂层与透光  /  × 倍率 · 上限 1",
                             "03  独立数据与完整法线  /  不与置换叠加")):
        frame=t.nodes.new("NodeFrame")
        frame.label=name
        frame.use_custom_color=True
        frame.color=HUES[i]
        frame.label_size=22
        frames.append(frame)
    shader=next(n for n in t.nodes if n.type=='BSDF_PRINCIPLED')
    uv=next(n for n in t.nodes if n.type=='MAPPING')
    uv.label="周期  %.2f × %.2f mm  |  活动 UV" % tuple(v*1000 for v in recipe['size_m'])
    uv.width=265
    uv.location=(-1710,300)
    next(n for n in t.nodes if n.type=='TEX_COORD').location=(-1970,300)
    shader.location=(210,540)
    next(n for n in t.nodes if n.type=='OUTPUT_MATERIAL').location=(600,540)
    active={}
    groups=[[],[],[]]
    for k in recipe['maps']:
        im=t.nodes[k]
        if k in PORTS:
            groups[int(k.startswith("coat") or k in ("subsurface","transmission"))].append(k)
        elif not im.outputs[0].is_linked:
            groups[2].append(k)
    for g,keys in enumerate(groups):
        for j,k in enumerate(sorted(keys)):
            tex=t.nodes[k]
            tex.parent=frames[g]
            tex.location=((-1210 if g!=2 else -2300), (650,-760,-300)[g]-240*j)
            tex.hide=True
            tex.width=240
            if k not in LABELS or k=='anisotropic_rotation':
                continue
            outs=[link.to_socket for link in tex.outputs[0].links]
            require(outs,"unwired map "+k)
            n=t.nodes.new("ShaderNodeMath")
            n.operation="MULTIPLY"
            n.use_clamp=True
            n.name=CONTROL+k
            n.label=labels.get(k,LABELS[k])+"  × 倍率"
            n.width=240
            n.parent=frames[g]
            n.location=tex.location.x+340,tex.location.y+60
            n.inputs[1].default_value=1
            t.links.new(tex.outputs[0],n.inputs[0])
            for target in outs:
                t.links.new(n.outputs[0],target)
            active[k]=n.label
    for i,n in enumerate(sorted((n for n in t.nodes if n.type=='TEX_IMAGE' and not n.parent),key=lambda n:n.name)):
        n.hide=True
        n.location=(-1200,1900+160*i)
        n.width=260
    for n in t.nodes:
        if n.type=='VECT_MATH': n.location=(-1590,2650)
        if n.type=='DISPLACEMENT': n.location=(150,-1080)
        if n.type=='NORMAL_MAP': n.location=(-740,n.location.y+1010)
        if n.type=='MAP_RANGE': n.location=(-735,2490)
        if n.type=='BUMP': n.location=(-290,n.location.y+630)
        n.select=False
    t.nodes.active=shader
    info=dict(recipe=recipe,controls=active,graph=_fixed(mat))
    mat[META]=json.dumps(info,ensure_ascii=False,sort_keys=True)
    return info


def check_calibration(mat, recipe):
    require(tuple(mat.get("tile_size_m",()))==tuple(recipe["size_m"])
            and mat.get("tile_normal")=="tangent +Y", "材质物理周期或法线朝向与记录不符")
    if "height" in recipe:
        h=recipe["height"]
        require(mat.get("height_zero")==h["zero"] and mat.get("height_scale_m")==h["scale_m"],
                "材质高度零面或量程与记录不符")
    if "relief" in recipe:
        r=recipe["relief"]
        require(mat.get("tile_units_per_metre")==r.get("units_per_metre",1.)
                and mat.get("tile_subdivision")==r.get("subdivision",5)
                and mat.get("tile_displacement_scale_m")==r["scale_m"]
                and mat.get("tile_displacement_zero")==r["zero"], "材质置换设置与记录不符")


def state(mat):
    meta=json.loads(mat[META])
    require(meta['graph']==_fixed(mat), "检测到面板外改线或改值，需重新烘焙，未导出旧图")
    recipe=meta['recipe']
    require(BASIC<=set(recipe['maps'])<=KEYS, "未知通道")
    values={}
    for k in meta['controls']:
        require(k in LABELS and k in recipe['maps'],"控制与图像不符")
        gain=mat.node_tree.nodes[CONTROL+k].inputs[1].default_value
        require(math.isfinite(gain) and 0<=gain<=8, "倍率仅支持 0–8")
        values[k]=gain
    return recipe,values


def export_current(mat,folder,*,changes_only=False):
    """Exact packed bytes for untouched images. Re-evaluate supported scalar controls."""
    import numpy as np
    import struct
    from .contract import map_dimensions
    from .cycles_png import write_png
    recipe,values=state(mat)
    folder=Path(folder)
    folder.mkdir(parents=True,exist_ok=False)
    changed=[]
    for key,item in recipe['maps'].items():
        path=folder/(key+".png")
        im=mat.node_tree.nodes[key].image
        raw=im.packed_file.data
        current=hashlib.sha256(raw).hexdigest()
        replaced=current!=item['sha256']
        if replaced:
            require(key in values and raw[:16]==b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR"
                    and raw[24] in (8,16) and raw[25]==0 and im.colorspace_settings.name=="Non-Color"
                    and tuple(im.size)==struct.unpack(">II",raw[16:24])
                    ==map_dimensions(key,recipe['resolution'],recipe.get("micro")),
                    "替换图须为同尺寸、已打包的单通道灰度 PNG，限光学倍率通道 "+key)
            item['sha256']=current
            changed.append(key)
        gain=values.get(key,1)
        if gain==1:
            if not changes_only or replaced:
                with path.open('xb') as f:f.write(raw)
        else:
            require(im.colorspace_settings.name=='Non-Color', "只接受线性标量")
            pixels=np.empty((im.size[1],im.size[0],4),np.float32)
            im.pixels.foreach_get(pixels.reshape(-1))
            np.multiply(pixels,gain,out=pixels)
            np.clip(pixels,0,1,out=pixels)
            write_png(path,key,pixels)
            del pixels
            item['sha256']=sha(path)
            if not replaced:
                changed.append(key)
        item['path']=path.name
    record=dict(schema='surface.finish.delta.v1' if changes_only else 'surface.finish.maps.v1',
                recipe=recipe,changed=changed,gains=values,normal='+Y',colorspace='base_color sRGB; data Non-Color')
    if not changes_only:
        from .usage import finish_usage
        with (folder/'USAGE.md').open('x',encoding='utf-8',newline='\n') as guide:
            guide.write(finish_usage(recipe,digest(record)))
    write(folder/'manifest.json',record)
    return record


class SURFACE_OT_finish_export(bpy.types.Operator):
    bl_idname="surface.export_finish"
    bl_label="导出当前平铺贴图"
    bl_description="以当前倍率重算标量贴图并导出完整副本。自定义改线需重新烘焙"
    directory:bpy.props.StringProperty(subtype="DIR_PATH")
    def invoke(self,context,event):
        context.window_manager.fileselect_add(self)
        return {'RUNNING_MODAL'}
    def execute(self,context):
        try:
            require(self.directory and Path(self.directory).is_dir(),"先选择已有目录")
            m=context.object.active_material
            out=Path(self.directory)/("Surface-"+uuid.uuid4().hex[:12])
            export_current(m,out)
            self.report({'INFO'},str(out))
            return {'FINISHED'}
        except Exception as exc:
            self.report({'ERROR'},str(exc))
            return {'CANCELLED'}


def draw_controls(layout,material):
    if not material or META not in material:return
    from . import author_ui
    author_ui.draw(layout,material)
    box=layout.box()
    box.label(text="平铺材质  ·  1 原值，0 关闭，范围 0–8")
    try:
        meta=json.loads(material[META])
        box.label(text="周期  %.2f × %.2f mm" % tuple(x*1000 for x in meta['recipe']['size_m']))
        for k,label in meta['controls'].items():
            node=material.node_tree.nodes[CONTROL+k]
            box.prop(node.inputs[1],"default_value",text=label)
        if "metallic" in meta["controls"]:
            box.label(text="纯黑金属度图 × 任意倍率仍为非金属",icon="INFO")
        box.label(text="替换倍率底图请用同尺寸灰度 PNG 并打包")
        box.operator(SURFACE_OT_finish_export.bl_idname,icon='EXPORT')
    except (KeyError,ValueError,AttributeError,TypeError):
        box.label(text="控制记录与节点不匹配",icon="ERROR")


def register():
    if not _classes:
        from . import author_ui
        bpy.utils.register_class(SURFACE_OT_finish_export)
        _classes.append(SURFACE_OT_finish_export)
        try:
            author_ui.register()
        except Exception:
            bpy.utils.unregister_class(_classes.pop())
            raise


def unregister():
    if _classes:
        from . import author_ui
        author_ui.unregister()
    while _classes:
        bpy.utils.unregister_class(_classes.pop())
