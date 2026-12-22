"""The asset contains exactly one material plus packed PNGs. Scenes are disposable."""
from hashlib import sha256
from pathlib import Path
from shutil import copyfile

import bpy
import numpy as np

from ..jobs import require, sha, write
from .contract import NORMALS, SPLIT, map_dimensions, pixel_filter_width
from .grain import Grain, PREFIX as MICRO_PREFIX
from .ends import EndProjection, PREFIX
from .cycles_signals import PORTS as BAKE_PORTS
from .seams import analyze, band_profiles, triage, linearize_byte_color

PORTS = dict(BAKE_PORTS, ior="IOR", coat_ior="Coat IOR",
             subsurface_radius="Subsurface Radius", subsurface_scale="Subsurface Scale")


def _units(recipe):
    return recipe.get("relief", {}).get("units_per_metre", 1.)


def _normals(recipe):
    base = "detail_normal" if "relief" in recipe else "normal"
    yield "Normal", base, "normal_strength"
    if "coat_normal" in recipe["maps"] or "coat_normal_strength" in recipe["params"]:
        yield "Coat Normal", ("coat_normal" if "coat_normal" in recipe["maps"] else base), "coat_normal_strength"


def _value(recipe, key):
    v = recipe["params"][key]
    return v * _units(recipe) if key == "subsurface_scale" else v


def _transform(recipe):
    m = recipe.get("mapping", {})
    return (*m.get("scale", [1,1]), 1), (*m.get("offset", [0,0]), 0)


def _empty():
    require("FINISHED" in bpy.ops.wm.read_factory_settings(use_empty=True), "empty startup failed")


def _build(recipe, folder):
    mat = bpy.data.materials.new(recipe["name"])
    mat.use_nodes = True
    mat.asset_mark()
    mat["tile_size_m"] = recipe["size_m"]
    mat["tile_normal"] = "tangent +Y"
    if "height" in recipe:
        mat["height_zero"] = recipe["height"]["zero"]
        mat["height_scale_m"] = recipe["height"]["scale_m"]
    tree = mat.node_tree
    tree.nodes.clear()

    def node(kind, x, y):
        n = tree.nodes.new("ShaderNode" + kind)
        n.location = x, y
        return n

    link = tree.links.new
    capped = "end_projection" in recipe
    uv = node("TexCoord", -4500 if capped else -1550, 510)
    mapping = node("Mapping", -4250 if capped else -1290, -135)
    mapping.label = "Tile scale / offset"
    link(uv.outputs["UV"], mapping.inputs["Vector"])
    ends = EndProjection(tree, uv, recipe["end_projection"], recipe=recipe) if "end_projection" in recipe else None
    bsdf = node("BsdfPrincipled", 0, 240)
    mapping.inputs["Scale"].default_value, mapping.inputs["Location"].default_value = _transform(recipe)
    output = node("OutputMaterial", 360, 240)
    link(bsdf.outputs[0], output.inputs["Surface"])
    # Blender's implicit tangent is radial. Brushed finishes need the U tangent
    # from whichever UV layer the receiving object has active for rendering.
    if "anisotropy" in recipe["maps"] or recipe["params"].get("anisotropy", 0):
        tangent = node("Tangent", -340, 400)
        turning = ends and ends.turned
        tangent.direction_type = "RADIAL" if recipe.get("tangent")=="RADIAL_Z" and not turning else "UV_MAP"
        if tangent.direction_type == "RADIAL":
            tangent.axis = "Z"
            tangent.label = "Circumferential / UV Map for flat stock"
        tangent.uv_map = ""
        if turning:
            tangent.location=(-2100,1610)
            tangent.label="Straight stock / active UV"
        link(ends.tangent(tangent.outputs[0]) if turning else tangent.outputs[0], bsdf.inputs["Tangent"])
    for key in recipe["params"]:
        if key in PORTS:
            bsdf.inputs[PORTS[key]].default_value = _value(recipe, key)
    if "subsurface_scale" in recipe["params"]:
        bsdf.subsurface_method = "RANDOM_WALK"
    if "transmission" in recipe["maps"] or recipe["params"].get("transmission", 0):
        if hasattr(mat, "use_raytrace_refraction"):
            mat.use_raytrace_refraction = True
    if "relief" in recipe:
        r = recipe["relief"]
        mat.displacement_method = r.get("method", "DISPLACEMENT")
        mat["tile_units_per_metre"] = _units(recipe)
        mat["tile_subdivision"] = r.get("subdivision", 5)
        mat["tile_displacement_scale_m"] = r["scale_m"]
        mat["tile_displacement_zero"] = r["zero"]
    # Keep editable parts in aligned rows. Auxiliary images sit below the
    # active layers. No group nodes, drivers, callbacks or external assets.
    surface_keys = [k for _, k, _ in _normals(recipe)]
    order = list(dict.fromkeys(surface_keys + list(PORTS) + ["displacement"]))
    order = [k for k in order if k in recipe["maps"]] + sorted(set(recipe["maps"])-set(order))
    if "micro" in recipe:
        order.remove("microheight")
        order.append("microheight")
    for i, key in enumerate(order):
        path = folder / (key + ".png")
        img = bpy.data.images.load(str(path), check_existing=False)
        img.name = path.name
        img.colorspace_settings.name = "sRGB" if key == "base_color" else "Non-Color"
        if key in {"displacement", "microheight"}:
            # Differentiating a half-precision ramp creates false ridges in EEVEE.
            # Keep the original PNG bytes and request full precision on the GPU.
            img.use_half_precision = False
        require(tuple(img.size) == map_dimensions(key, recipe["resolution"], recipe.get("micro")), "image decode failed: " + key)
        img.filepath_raw = "//" + path.name
        # Pack the original bytes, never a view-transformed re-save.
        raw = path.read_bytes()
        img.pack(data=raw, data_len=len(raw))
        tex = node("TexImage", -3160 if capped else -960, -180 - 395*i)
        tex.image, tex.extension, tex.interpolation = img, "REPEAT", "Linear"
        tex.name = key
        if key != "microheight":
            link(mapping.outputs[0], tex.inputs[0])
    # The end blend may read both displacement samples before connecting
    # any other layer. All image nodes must exist before the first mix.
    for key in order:
        tex = tree.nodes[key]
        if key == "displacement":
            disp = node("Displacement", -190, -1290)
            disp.space = "OBJECT"
            disp.label = "Macro relief / object units"
            disp.inputs["Midlevel"].default_value = r["zero"]
            disp.inputs["Scale"].default_value = r["scale_m"]*_units(recipe)
            link(ends.channel(key) if ends else tex.outputs[0], disp.inputs["Height"])
            link(disp.outputs[0], output.inputs["Displacement"])
        elif key in PORTS:
            link(ends.channel(key) if ends else tex.outputs[0], bsdf.inputs[PORTS[key]])
        elif key in {"normal", "coat_normal_full"} and "relief" in recipe:
            tex.label = "Full +Y / flat fallback"
        elif key == "microheight":
            tex.label = "Micro height / linear scalar"
        elif key in NORMALS:
            tex.label = key + " / tangent +Y"
        else:
            # Never multiply AO into albedo or apply height twice.
            tex.label = key + " / auxiliary only"
    grain = Grain(tree, recipe, mapping, ends, bsdf) if "micro" in recipe else None
    for i, (pin, key, strength) in enumerate(_normals(recipe)):
        tex = tree.nodes[key]
        normal = node("NormalMap", -1270 if capped else -520, 690 + 345*i)
        normal.label = "Surface detail" if not i else "Coating detail"
        normal.space = "TANGENT"
        normal.convention = "OPENGL"
        normal.inputs["Strength"].default_value = recipe["params"].get(strength, 1.)
        link(tex.outputs[0], normal.inputs["Color"])
        direction = normal.outputs[0]
        if ends:
            normal.name = "UV | " + pin
            direction = ends.normal(key, pin, recipe["params"].get(strength,1.), direction)
        link(direction, grain.target(bsdf, pin) if grain else bsdf.inputs[pin])
    for n in tree.nodes:
        n.select = False
    tree.nodes.active = bsdf
    return mat


def _produce(job):
    p = job["request"]
    out = Path(job["package"])
    bake_info = None
    if p["mode"] == "maps":
        for key, ref in p["maps"].items():
            copyfile(ref["path"], out / (key + ".png"))
            require(sha(out / (key + ".png")) == ref["sha256"], "map changed")
        keys = p["maps"]
    else:
        from .cycles import bake
        path = job["token"]["source"]
        require(sha(path) == job["token"]["expected"], "stale source")
        require("FINISHED" in bpy.ops.wm.open_mainfile(filepath=path, load_ui=False, use_scripts=False),
                "open failed")
        require(not bpy.data.libraries and all(im.packed_file for im in bpy.data.images
                if im.source not in {"VIEWER","GENERATED"}), "pack source images and localize libraries first")
        require(bpy.context.scene.unit_settings.scale_length == 1, "expected one metre per unit")
        bake_info = bake(p, out, strict_inputs=job.get("strict_inputs", False))
        keys = p["channels"]
    recipe = {key:p[key] for key in ("schema","name","size_m","params","height","resolution","mapping","relief","end_projection","tangent","micro") if key in p}
    split = None
    if "split_sigma_px" in p.get("relief", {}):
        from .relief import split_maps
        _empty()
        split = split_maps(out, p)
        keys = sorted(set(keys) | SPLIT)
        recipe["relief"] = {k:v for k, v in p["relief"].items() if k != "split_sigma_px"}
    if "relief" in recipe:
        recipe["relief"] = dict(recipe["relief"], full_precision=True)
    recipe.update(mode="maps", maps={key:dict(path=key+".png", sha256=sha(out/(key+".png"))) for key in keys})
    _empty()
    mat = _build(recipe, out)
    if p["preview"]:
        from .preview import render
        views, _ = render(mat, out.parent, 256, ["CYCLES"], p["size_m"], thumbnail=True,
                          recipe=recipe, studio=p.get("studio"))
        with bpy.context.temp_override(id=mat):
            require("FINISHED" in bpy.ops.ed.lib_id_load_custom_preview(filepath=views[0]["path"]),
                    "failed to embed default sphere preview")
    library = out / "material.blend"
    bpy.data.libraries.write(str(library), {mat}, fake_user=True, path_remap="NONE", compress=True)
    active = set(keys) & set(PORTS) | {k for _, k, _ in _normals(recipe)}
    if "relief" in recipe:
        active.add("displacement")
    sampling="active UV; REPEAT both axes; normal tangent +Y"
    if "micro" in recipe:
        active.add("microheight")
        sampling += f"; scalar microheight x{recipe['micro']['repeat']} after normals"
    if "end_projection" in recipe:
        sampling+=("; turned ends" if "turn_radius" in recipe["end_projection"] else "; planar ends")
        if recipe["end_projection"].get("turn_sampling")=="DUAL":
            sampling+=" (dual tangential sampling)"
        if recipe["end_projection"].get("turn_frame")=="TOOL":
            sampling+=" (tool tangent and meridian correction)"
        if recipe["end_projection"].get("normal_core"):
            active.add("normal")
            sampling+=" (full central normal and displaced slopes)"
            if "coat_normal_full" in keys:
                active.add("coat_normal_full")
                sampling+=" (independent central coat normal)"
        sampling+=" via Generated XY (End | Blend (0 = UV) disables)"
    if recipe.get("tangent")=="RADIAL_Z":
        sampling+=("; axial tangent, UV on flats perpendicular to Z" if "turn_radius" in recipe.get("end_projection",{})
                   else "; anisotropic tangent RADIAL Z (select UV Map for straight stock)")
    stamp = write(out/"manifest.json", dict(schema="surface.tile.package.v1", recipe=recipe,
        material_sha256=sha(library), colorspace="base_color sRGB, data Non-Color",
        sampling=sampling,
        auxiliary=sorted(set(keys)-active), accepted=False))
    spare = sorted(set(keys)-active)
    extra = "独立保留的备用图包括 " + "、".join(k + ".png" for k in spare) + "。" if spare else ""
    with (out/"USAGE.md").open("x", encoding="utf-8") as guide:
        guide.write("# 可平铺材质候选\n\n"
                    "在新工程选择文件 → 追加 → material.blend → Material。直接赋给使用活动渲染 UV 的物体。"
                    "使用映射节点调重复数。无需原场景或插件。\n\n"
                    f"一个周期占 {p['size_m'][0]} × {p['size_m'][1]} 米。基础色是 sRGB，数据图是 Non-Color。"
                    f"法线为 OpenGL +Y，读取活动 UV。{extra}避免重复凹凸。\n\n"
                    "贴图、参数及可用的高度解码值见 manifest.json 的 recipe。导出只证明生成了候选，"
                    "双轴无缝、关键材质特征和实时引擎适用性须看对应版本的独立复核。\n")
        guide.write(_instructions(recipe,p.get("studio") or {}))
    if p["preview"]:
        # Nothing from the photographic scene may be written to the library.
        require(views[0]["view"] == "sphere", "missing default sphere thumbnail")
    return dict(manifest_sha256=stamp, bake=bake_info, split=split)


def _instructions(recipe,studio):
    r = recipe.get("relief")
    parts = ["", "## 给新载体赋材质", "",
             "默认 UV 球仅作预览。新建半径 1 的默认 UV 球，光滑着色，保持活动渲染 UV 和物体缩放 1。"]
    steps=r.get("subdivision",5) if r else studio.get("subdivision",2 if studio else 0)
    if steps:
        parts.append(f"用普通细分曲面，Catmull-Clark，渲染级别 {steps}，UV 平滑 {studio.get('uv_smooth','NONE')}。"
                     "高细分会增加显存与时间。使用其他载体时按目标画面选择细分密度。")
    if "end_projection" in recipe:
        parts.append("平铺面和完整 UV 展开的物件请把着色器中的绿色数值节点 End | Blend (0 = UV) 设置为 0。"
                     "保持 1 会按物体的局部 Z 在两端启用指定端面采样。"
                     "归零会关闭端面投射。若设置了 turn_radius，还会同时把加工切线切回活动 UV。"
                     "单独使用 RADIAL_Z 的普通端面需要另改切线。另行校正平铺次数、置换、微凹凸和次表面长度。")
    if "anisotropy" in recipe["maps"] or recipe["params"].get("anisotropy",0):
        if "turn_radius" in recipe.get("end_projection", {}):
            if recipe["end_projection"].get("turn_frame") == "TOOL":
                parts.append("沿物体局部 Z 轴加工。曲面切线取自生成坐标 XY 的环向向量 T，详见下文。"
                             "局部 Z 与表面法向的叉积仅用于识别水平平板。")
            else:
                parts.append("沿物体 Z 轴加工。切线随局部 Z 与表面法向的叉积变化。")
            parts.append("水平平板自动跟随活动 UV 的 U 切线。"
                         "其他方向的板材请把 End | Blend (0 = UV) 切为 0，或直接用纯 UV 版。")
        elif recipe.get("tangent")=="RADIAL_Z":
            parts.append("环向加工模式使用切线节点的径向 Z 轴。直纹板材或其他展开表面请将切线节点改为 UV 映射，"
                         "名称留空以跟随活动渲染 UV。切线控制各向异性，法线贴图仍用切线空间 +Y。")
        else:
            parts.append("切线节点采用 UV 映射，名称留空，接原理化 BSDF 的切线。")
    if "height" in recipe:
        h=recipe["height"]
        parts.append(f"完整起伏为 (height − {h['zero']}) × {h['scale_m']} 米。避免再次叠加同一高度。")
    parts += ["", "## 从贴图重建", "",
             "主体图像纹理使用活动渲染 UV，双轴重复，线性过滤。只有 base_color 用 sRGB，其余用 Non-Color。"]
    scale, loc = _transform(recipe)
    parts.append(f"映射缩放 {scale}，位置 {loc}。")
    width_m, height_m = recipe["size_m"]
    parts.append(f"一周期 {width_m:.10g} × {height_m:.10g} 米。物体已应用缩放、1 单位等于 1 米时，"
                 "在轴对齐平面上，沿各轴分别用实际长度 / (周期米数 × UV 跨度) 设映射缩放。"
                 "按原物理尺寸使用时各长度的倍率设为 1。")
    for k in sorted(recipe["maps"]):
        if k in PORTS:
            parts.append(f"- {k}.png → Principled BSDF / {PORTS[k]}")
    for k in sorted(recipe["params"]):
        if k in PORTS:
            parts.append(f"- Principled BSDF / {PORTS[k]} = {_value(recipe,k)}")
    for pin, k, strength in _normals(recipe):
        parts.append(f"- {k}.png → Tangent Normal Map，强度 {recipe['params'].get(strength,1)} → {pin}")
    if "transmission" in recipe["maps"] or recipe["params"].get("transmission", 0):
        parts.append("- 当前版本支持时，启用材质光线追踪透射（Material.use_raytrace_refraction）。"
                     "另核接收场景的 EEVEE 光线追踪与背面物体。折射和光程受实际载体影响。")
    if "subsurface_scale" in recipe["params"]:
        parts.append(f"- 次表面散射选择 Random Walk。以 {recipe['params']['subsurface_scale']} 米为物理缩放，"
                     f"当前按每米 {_units(recipe):.9g} 单位换算。更改世界尺度时同步调整散射长度。")
    if "turn_radius" in recipe.get("end_projection", {}):
        e=recipe["end_projection"]
        parts += ["", "## 回转端面", "",
                  f"生成坐标 G 的 XY 减去 0.5 得 (x,y)。r² = x² + y²，转心半径 c = {e['turn_radius']}，"
                  "d = √(r² + c²)。令 s 为 2Gz−1 的符号，按局部轴位选择中心。"
                  f"上端 {e['centre']}，下端 {e.get('bottom_centre',e['centre'])}。"
                  f"在中心上加 (u, −s × (d−c)) 乘以 {e['scale']} 采样原周期图。"
                  + ("双向采样的 u 分别为 −sign(y)×x + 0.26×y 与 sign(x)×y + 0.1664×x。"
                     "第二组权重为 smoothstep(0.158, 0.842, x² / max(r², 1e-9))。所有通道共用该权重。"
                     if e.get("turn_sampling")=="DUAL" else "单向采样使用 u = x。") +
                  "各向异性乘 r² / d²，避免轴心出现发散方向。"
                  "法线 U、V 分量分别沿 (−y,x,0)/d 与 −s × (x,y,0)/d 计算，在切平面上与纵向分量合成。"
                  f"按 abs(2Gz−1) 从 {e['start']} 到 {e['end']} 平滑转入。"
                  "切到纯 UV 时关闭整个回转计算，保留原周期图。"]
        if e.get("turn_frame")=="TOOL":
            parts.append("此版按回转轴定向，限绕局部 Z 轴加工的同心表面。"
                         "令 T = (−y,x,0)/d，曲面切向用 T。回转端法线合成以单位化的 "
                         "N − (r²/d²) × project(N,T) 为基准，保留实际母线的斜率。"
                         "平板与非回转面请使用活动 UV 版。")
    elif "end_projection" in recipe:
        e=recipe["end_projection"]
        parts += ["", "## 侧面 UV 与端面平面投射", "",
                  "默认保留活动 UV 侧面。在圆头、端盖等经线聚合处，端面改取同一套贴图的局部 XY 投射。"
                  "若接收端有完整展开或平面铺设，把 End | Blend (0 = UV) 调至 0 即可恢复纯 UV。"
                  "仅需纯 UV 工作流时也可移除请求中的 end_projection 后重建。",
                  f"局部生成坐标 G 的 XY 减去 0.5，再乘 {e['scale']}。上端加 {e['centre']}，"
                  f"下端加 {e.get('bottom_centre',e['centre'])}。"
                  f"以端面距离在 {e['start']} 到 {e['end']} 间平滑过渡。"
                  "对颜色、参数及位移使用相同权重。端面法线按 +Y 解码后与 (0,0,1) 按强度插值。"
                  "XY 投影至物体空间的着色切平面，加上沿法向的 Z 分量（最小 0.001），按法向变换到世界空间。"
                  "与侧面法向混合后归一化。"
                  "投射交界应另看掠角，换物体比例时可调中心、尺度或关闭。"]
        if e.get("normal_core"):
            start,end=e["normal_core"]
            parts.append(f"端面轴心用完整法线。令 r = length(G.xy − 0.5)，"
                         f"取端面权重 × [1−smoothstep({start},{end},r)]。"
                         "完整切线图按 2×RGB−1 解码，下端反转 Z。在同一投射的位移图上，"
                         "沿两轴各取前后一纹素的米制中心差分，归一化 (−du,−dv,±1) 得低频朝向。"
                         "按法线强度从低频朝向插值至完整法线，按法向变换到世界空间。"
                         "用轴心权重替换原方向并归一化。保留原置换。")
            if "coat_normal_full" in recipe["maps"]:
                parts.append("轴心基底读取 normal.png，涂层独立读取 coat_normal_full.png。"
                             "两路共用轴心权重和上下朝向。侧面与外圈仍各自使用对应的残差法线。")
        if e.get("corner_bias"):
            parts.append(f"端面向方框四角延伸，b = {e['corner_bias']}。取 (x,y,z) = 2G−1，"
                         "距离为 |z| × [1 + b × (x²+y²−(x¹⁰+y¹⁰)⁰·²)]。"
                         "只改变过渡边界。端面内的贴图坐标保持线性。")
        else:
            parts.append("端面距离为 abs(2Gz−1)。")
        if e.get("height_priority"):
            parts.append(f"高度参与过渡，k = {e['height_priority']}。先取上述平滑权重 w 乘以端面开关。"
                         "用 smoothstep(k−1, 1−k, 2w−1 + k×(端面置换图值−侧面置换图值)) 作为最终权重。")
    if r:
        parts += ["", "## 置换与细分", "",
            "真实置换以 Cycles 为准。预览球的细分由接收方设置，材质不会改物体。",
            "请关闭 displacement.png 图像的半精度（Image.use_half_precision = False），避免 EEVEE 在缓坡高光上出现条纹。"
            "这项设置控制 GPU 采样精度，源 PNG 位深保持原值。",
            f"材质设置 {r.get('method','DISPLACEMENT')}。displacement.png → 置换节点的高度，物体空间，"
            f"中点 {r['zero']}，缩放 {r['scale_m']*_units(recipe):.10g} → 材质输出的置换。",
            f"低频置换按 (像素 − {r['zero']}) × {r['scale_m']} 米解码，当前每米为 {_units(recipe):.9g} 个物体空间单位。"
            "更改 UV 周期或载体尺度时用一个实际周期的物体空间宽度除以周期米数重新计算倍率。"
            "需要米制原值时用 1。height.png 是完整高度，禁止与低频置换和细节法线再次叠加。",
            "无细分或不支持真置换的接收端请断开置换，把使用 detail_normal 的法线贴图节点改接完整 normal.png。"
            "仅法线模式无法保留轮廓。"]
        if "end_projection" in recipe:
            parts.append("保留端面投射时，还须将 End | detail_normal 节点的图像切换为 normal.png。"
                         "若启用高度过渡，保留 displacement 的内部采样，只断开输出的置换。")
            if "normal_core" in recipe["end_projection"]:
                parts.append("同时将 End | Core amount 的 To Min 设为 0，避免继续补偿已断开的低频法线。")
        if "coat_normal" in recipe["maps"]:
            if "coat_normal_full" in recipe["maps"]:
                parts.append("涂层也有独立残差。关闭置换时将 coat_normal 换成 coat_normal_full.png，"
                             "保留原有的涂层强度、微凹凸和切线方向。"
                             + ("同步替换 End | coat_normal 的图像。" if "end_projection" in recipe else ""))
            else:
                parts.append("本包未配独立的完整涂层法线。先确认 coat_normal 的切线基。若它是置换后的残差，"
                             "还须按同源低频位移重组完整涂层法线。仅换基底法线会丢失涂层的大尺度起伏。")
    if "micro" in recipe:
        m = recipe["micro"]
        width, height = m["resolution"]
        lo, hi = m["roughness"]
        parts += ["", "## 独立微高度", "",
                  f"microheight.png 为 {width} × {height} 的单通道 16 位灰度图，Non-Color，关闭半精度。"
                  "微高度只改变着色法线，不加入真实置换、完整法线或残差贴图。",
                  f"侧面先取上述映射节点输出，再用矢量运算的缩放乘 {m['repeat']}。"
                  "图像纹理采用平面投射、重复、线性过滤，取颜色输出。"]
        if "end_projection" in recipe:
            parts.append(f"端面先完成尺度、中心与上下偏移，再乘 {m['repeat']}，采样同一张图。"
                         "用低频置换的最终过渡权重混合侧面和端面灰度，再接凹凸。端面开关置零恢复纯 UV。")
        parts.append(f"取接入原理化 BSDF 粗糙度的同一信号，接范围映射节点，设平滑阶梯 SMOOTHSTEP 并钳制。"
                     f"输入范围 [{lo}, {hi}]，输出范围 [{m['minimum']}, 1]，作为凹凸强度。"
                     "凹凸节点关闭反转，过滤宽度 0.1，高度接微高度。")
        for pin, field in (("Normal", "depth_m"), ("Coat Normal", "coat_depth_m")):
            depth = m[field]
            if depth:
                parts.append(f"- 在 {pin} 前插入一个凹凸节点。原有法线接其法线输入，输出接回 {pin}。"
                             f"距离为 {depth} 米 × {_units(recipe)} = {depth*_units(recipe):.10g}。")
        if not m["coat_depth_m"]:
            parts.append("涂层路径保持原样，不叠加微高度。")
        parts.append("无置换时仅按上节切换完整法线，保留每条路径最末一级微凹凸。调整尺度时同步换算距离。"
                     "如需移除微层，直接旁路这些凹凸节点，或从重建请求中同时删除 micro 和 maps.microheight。")
    if "ao" in recipe["maps"]:
        parts.append("AO 供有独立环境遮蔽输入的接收端使用，与直接光分开。底色不预乘固定阴影。")
    if any(key in studio for key in ("filter_width", "eevee_filter_width", "eevee_shadow_pool_mb")):
        parts += ["", "## 复现审看场景", "",
                  f"渲染像素过滤宽度采用 Cycles {pixel_filter_width(studio, 'CYCLES'):g} px、"
                  f"EEVEE {pixel_filter_width(studio, 'BLENDER_EEVEE'):g} px。"
                  "这是影棚的渲染设置。追加材质不会改变接收场景的像素过滤、采样和光线追踪。"
                  "复拍时同时检查高光细线、阴影和成片颗粒，不要用增大滤宽掩盖贴图错位。"]
    if "eevee_shadow_pool_mb" in studio:
        parts.append(f"本次 EEVEE 影棚的阴影池设为 {studio['eevee_shadow_pool_mb']} MiB。"
                     "多灯时若接触阴影不稳定，保持机位和光照不变，按显存余量对照阴影池大小。")
    return "\n".join(parts)+"\n"


def _cold(job):
    token, recipe = job["token"], job["recipe"]
    path = Path(token["source"])
    require(sha(path) == token["expected"] and list(path.parent.iterdir()) == [path], "isolate library first")
    _empty()
    with bpy.data.libraries.load(str(path), link=False) as (src, dst):
        require(src.materials == [recipe["name"]] and
                sorted(src.images) == sorted(k + ".png" for k in recipe["maps"]) and
                not any((src.objects, src.meshes, src.scenes,
                src.node_groups, src.collections, src.texts, src.actions, src.curves, src.cameras, src.lights)),
                "expected one Material without scene, objects, mesh or extra dependencies")
        dst.materials = list(src.materials)
    mat, = dst.materials
    require(mat and mat.asset_data and not mat.library and not mat.animation_data and
            not bpy.data.objects and not bpy.data.meshes and not bpy.data.node_groups and
            not any(block.library for block in bpy.data.user_map()), "non-local asset")
    tree = mat.node_tree
    require(tuple(mat["tile_size_m"]) == tuple(recipe["size_m"]) and mat["tile_normal"] == "tangent +Y",
            "wrong physical scale or normal convention")
    if "height" in recipe:
        require(mat["height_zero"] == recipe["height"]["zero"] and
                mat["height_scale_m"] == recipe["height"]["scale_m"], "wrong height scale")
    nodes = tree.nodes
    expected = ["TEX_COORD","MAPPING","BSDF_PRINCIPLED","OUTPUT_MATERIAL"]
    brushed = "anisotropy" in recipe["maps"] or recipe["params"].get("anisotropy", 0)
    extra = ["NORMAL_MAP" for _ in _normals(recipe)]
    if "relief" in recipe:
        extra.append("DISPLACEMENT")
    additions = {n for n in nodes if n.name.startswith(PREFIX)}
    micro_nodes = {n for n in nodes if n.name.startswith(MICRO_PREFIX)} if "micro" in recipe else set()
    require(not tree.animation_data and sorted(n.type for n in nodes if n not in (additions | micro_nodes)) ==
            sorted(expected + extra + ["TEX_IMAGE"]*len(recipe["maps"]) + (["TANGENT"] if brushed else [])), "unexpected graph")
    coord, mapping, shader, output = [next(n for n in nodes if n.type == k) for k in expected]

    checked_links = set()

    def wired(socket, src):
        require(len(socket.links) == 1 and socket.links[0].from_socket == src and socket.links[0].is_valid
                and not socket.links[0].is_muted, "unexpected link " + socket.node.name + "." + socket.name)
        checked_links.add(socket.links[0])

    wired(output.inputs["Surface"], shader.outputs[0])
    ends = EndProjection(tree,coord,recipe["end_projection"],wired,recipe) if "end_projection" in recipe else None
    if brushed:
        tangent = next(n for n in nodes if n.type == "TANGENT")
        turning = ends and ends.turned
        radial = recipe.get("tangent")=="RADIAL_Z" and not turning
        require(not tangent.uv_map and tangent.direction_type == ("RADIAL" if radial else "UV_MAP")
                and (not radial or tangent.axis == "Z"), "invalid tangent direction")
        wired(shader.inputs["Tangent"], ends.tangent(tangent.outputs[0]) if turning else tangent.outputs[0])
    wired(mapping.inputs[0], coord.outputs["UV"])
    scale, loc = _transform(recipe)
    require(not any(n.mute for n in nodes) and not coord.object and mapping.vector_type == "POINT"
            and np.allclose(mapping.inputs["Location"].default_value, loc)
            and np.allclose(mapping.inputs["Scale"].default_value, scale)
            and not any(mapping.inputs["Rotation"].default_value) and output.target == "ALL", "mapping changed")
    active = set(PORTS)
    if ends and ends.core:
        active.add("normal")
        if ends.separate_core:
            active.add("coat_normal_full")
    grain = Grain(tree, recipe, mapping, ends, shader, wired) if "micro" in recipe else None
    if grain:
        active.add("microheight")
    normal_nodes = set()
    for pin, key, strength in _normals(recipe):
        target = grain.target(shader, pin) if grain else shader.inputs[pin]
        require(target.is_linked, "unconnected " + pin)
        normal = nodes["UV | " + pin] if ends else target.links[0].from_node
        require(normal.type == "NORMAL_MAP" and normal.space == "TANGENT" and not normal.uv_map
                and normal not in normal_nodes and not normal.inputs["Strength"].is_linked
                and abs(normal.inputs["Strength"].default_value-recipe["params"].get(strength,1)) < 1e-5,
                "tangent frame or strength changed: " + key)
        require(normal.convention == "OPENGL", "expected tangent +Y for " + key)
        normal_nodes.add(normal)
        active.add(key)
        direction = normal.outputs[0]
        if ends:
            direction = ends.normal(key, pin, recipe["params"].get(strength,1.), direction)
        wired(target, direction)
        wired(normal.inputs["Color"], nodes[key].outputs[0])
    r = recipe.get("relief")
    if r:
        disp = next(n for n in nodes if n.type == "DISPLACEMENT")
        wired(disp.inputs["Height"], ends.channel("displacement") if ends else nodes["displacement"].outputs[0])
        wired(output.inputs["Displacement"], disp.outputs[0])
        active.add("displacement")
        require(disp.space == "OBJECT" and mat.displacement_method == r.get("method","DISPLACEMENT")
                and mat["tile_units_per_metre"] == _units(recipe) and mat["tile_subdivision"] == r.get("subdivision",5)
                and mat["tile_displacement_scale_m"] == r["scale_m"] and mat["tile_displacement_zero"] == r["zero"]
                and np.isclose(disp.inputs["Midlevel"].default_value, r["zero"])
                and np.isclose(disp.inputs["Scale"].default_value, r["scale_m"]*_units(recipe), atol=1e-10),
                "wrong displacement mode, zero, or scale")
    else:
        require(not output.inputs["Displacement"].is_linked, "unexpected displacement")
    for key in recipe["params"]:
        if key in PORTS:
            pin = shader.inputs[PORTS[key]]
            require(not pin.is_linked and np.allclose(pin.default_value, _value(recipe,key)),
                    "parameter mismatch: " + key)
    if "subsurface_scale" in recipe["params"]:
        require(shader.subsurface_method == "RANDOM_WALK", "scatter method changed")
    reference = nodes.new("ShaderNodeBsdfPrincipled")
    overrides = {PORTS[k] for k in recipe["params"] if k in PORTS}
    for pin, default in zip(shader.inputs, reference.inputs):
        if not pin.is_linked and pin.name not in overrides and hasattr(pin, "default_value"):
            require(np.array_equal(pin.default_value, default.default_value), "untracked value " + pin.name)
    nodes.remove(reference)
    from .preview import render, channel_sheet
    reviews, sheets = {}, {}
    split_pixels={}
    proof = Path(job["evidence"])
    for key, row in recipe["maps"].items():
        tex = nodes[key]
        im = tex.image
        require(tex.type == "TEX_IMAGE" and tex.extension == "REPEAT" and tex.projection == "FLAT"
                and tex.interpolation == "Linear" and im and im.name == key + ".png"
                and im.source == "FILE" and im.packed_file
                and sha256(im.packed_file.data).hexdigest() == row["sha256"]
                and tuple(im.size) == map_dimensions(key, recipe["resolution"], recipe.get("micro")) and
                im.colorspace_settings.name == ("sRGB" if key == "base_color" else "Non-Color"),
                "packed image or sampler mismatch: " + key)
        if key != "microheight":
            wired(tex.inputs[0], mapping.outputs[0])
        else:
            require(im.is_float and not im.use_half_precision and not getattr(im, "animation_data", None) and
                    im.packed_file.data[24:26] == bytes((16, 0)), "microheight precision or format changed")
        if key in PORTS:
            wired(shader.inputs[PORTS[key]], ends.channel(key) if ends else tex.outputs[0])
        elif key not in active:
            require(not tex.outputs[0].is_linked, "unexpected auxiliary signal")
        w, n = map_dimensions(key, recipe["resolution"], recipe.get("micro"))
        buffer = np.empty((n,w,4), np.float32)
        im.pixels.foreach_get(buffer.reshape(-1))
        require(buffer[...,3].min() == 1., "non-opaque PNG: " + key)
        if key == "base_color":
            require(buffer.max() <= 1.00003, "albedo outside sRGB")
            np.minimum(buffer, 1, out=buffer)
            if not im.is_float:
                linearize_byte_color(buffer[..., :3])
        elif key not in NORMALS:
            for block in range(0, n, 64):
                require(np.max(np.ptp(buffer[block:block+64,:,:3],axis=2)) < 1e-5, "non-gray scalar: " + key)
        reviews[key] = analyze(buffer[...,:3], key)
        if key == "microheight":
            reviews[key]["gpu_half_precision"] = bool(im.use_half_precision)
            reviews[key]["micro"] = recipe["micro"]
        if key == "displacement":
            reviews[key]["gpu_half_precision"] = bool(im.use_half_precision)
            if r.get("full_precision"):
                require(not im.use_half_precision, "displacement GPU precision changed")
        if r and (key in {"normal","detail_normal","displacement"} or
                  ("coat_normal_full" in recipe["maps"] and key in {"coat_normal","coat_normal_full"})):
            split_pixels[key] = buffer[...,0].copy() if key=="displacement" else buffer[...,:3].copy()
        if key in ("height", "displacement"):
            unit = recipe["height" if key == "height" else "relief"]
            reviews[key]["range_m"] = [(float(v)-unit["zero"])*unit["scale_m"]
                                       for v in (buffer[...,0].min(),buffer[...,0].max())]
        reviews[key]["pixel_source"] = "float" if im.is_float else "byte"
        profiles = band_profiles(buffer[...,:3], key, candidates=True)
        reviews[key]["profiles"] = profiles
        reviews[key]["bands"] = {a:p for a,p in profiles.items() if p["rms_ratio"] >= .8}
        if job["preview"]:
            from .preview import edge_crops
            reviews[key]["crops"] = edge_crops(buffer[...,:3], key, proof, reviews[key])
            sheets[key] = channel_sheet(buffer[...,:3], key, proof, job["preview"])
        del buffer
    require(additions == (ends.nodes if ends else set()), "unexpected projection graph")
    require(micro_nodes == (grain.nodes if grain else set()), "unexpected micro graph")
    require(checked_links == set(tree.links), "unexpected extra link")
    check_relief=None
    if r:
        from .relief import reconstruction_stats
        check_relief=reconstruction_stats(split_pixels["displacement"],split_pixels["normal"],
                                          split_pixels["detail_normal"],recipe["size_m"],r["scale_m"])
        if "coat_normal_full" in split_pixels:
            del split_pixels["normal"], split_pixels["detail_normal"]
            check_relief["coat"] = reconstruction_stats(
                split_pixels["displacement"], split_pixels["coat_normal_full"],
                split_pixels["coat_normal"], recipe["size_m"], r["scale_m"])
        split_pixels.clear()
        write(proof/"relief_check.json",check_relief)
    write(proof/"seams.json", reviews)
    summary = triage(reviews, sheets)
    write(proof/"triage.json", summary)
    thumb = mat.preview
    thumbnail = dict(size=list(thumb.image_size), custom=thumb.is_image_custom) if thumb else None
    if thumb and thumb.is_image_custom and min(thumb.image_size):
        from .cycles_png import write_png
        target = proof/"embedded.png"
        pixels = np.asarray(thumb.image_pixels_float[:]).reshape((*reversed(thumb.image_size),4))
        write_png(target, "normal", np.clip(pixels[...,:3],0,1))
        thumbnail.update(path=str(target), sha256=sha(target))
    previews, consumers = render(mat, proof, job["preview"], job["engines"], recipe["size_m"],
                                 recipe=recipe, studio=job.get("studio"))
    pairs = []
    if job.get("compare"):
        from .preview import compare_views
        pairs = compare_views(job["compare"], previews)
    return dict(pairs=pairs, material=mat.name, asset=True, objects_in_library=0, meshes_in_library=0,
                independent_append=True, isolated_library_only=True, packed=True, active_uv=True,
                flagged={k:v["reasons"] for k,v in reviews.items() if v["flagged"]},
                triage=summary, thumbnail=thumbnail, diagnostics=str(proof/"seams.json"), previews=previews, channel_sheets=sheets,
                uv_consumers=consumers, active_maps=sorted(set(recipe["maps"]) & active),
                auxiliary=sorted(set(recipe["maps"]) - active), relief=r, relief_check=check_relief,
                displacement_gpu_half_precision=reviews["displacement"]["gpu_half_precision"] if r else None)


def run(job):
    if job["token"]["mode"] == "tile-produce":
        return _produce(job)
    return _cold(job)
