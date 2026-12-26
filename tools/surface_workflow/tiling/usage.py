"""One source for tile wiring, shared by the backend and the standalone export panel."""
from .contract import pixel_filter_width
from .cycles_signals import PORTS as BAKE_PORTS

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


def finish_usage(recipe, manifest_sha256):
    """Documentation travels with full exports, without changing the material or v1 manifest."""
    return ("# 用完整周期贴图重建材质\n\n"
            f"本说明对应同目录的 `manifest.json`，SHA-256 为 `{manifest_sha256}`。"
            "先和交接方确认版本，再按清单逐图核对。\n\n"
            "当前倍率已写入贴图。重建时对带倍率的标量图使用 1 倍，限幅到 0–1，不再乘原倍率。"
            "采用 Blender 5.3 原理化 BSDF 的默认值，按下文修改对应输入。"
            "未指定涂层法线时该插口留空。切线空间法线采用 OpenGL +Y。\n"
            + _instructions({"params":{}, **recipe}, {}))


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
             "主体图像纹理使用活动渲染 UV，双轴重复，线性过滤。只有 base_color 用 sRGB，其余用 Non-Color。", "",
             "设置色彩空间后，将实际接线的原始 PNG 打包进当前工作副本。"
             "在 Blender 5.3 中可在图像编辑器按图执行“图像 → 打包”，也可对新载入的图执行 `image.pack()`。"
             "检查 `image.packed_file.data` 的 SHA-256 与清单一致。无需重新编码或改变位深。"
             "同图直接外链在本机 Cycles 测试中出现过局部亮度差异。"
             "仅关闭位移图和独立微高度图的 GPU 半精度，其他图保持默认。", ""]
    scale, loc = _transform(recipe)
    parts.append(f"映射缩放 {scale}，位置 {loc}。")
    width_m, height_m = recipe["size_m"]
    parts.append(f"一周期 {width_m:.10g} × {height_m:.10g} 米。物体已应用缩放、1 单位等于 1 米时，"
                 "在轴对齐平面上，沿各轴分别用实际长度 / (周期米数 × UV 跨度) 设映射缩放。"
                 "按原物理尺寸使用时各长度的倍率设为 1。")
    parts.append("")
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
