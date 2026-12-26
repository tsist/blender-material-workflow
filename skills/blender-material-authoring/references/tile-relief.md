# 把高低起伏放进可复用的材质

**分频前先验物理尺度。** 只有同源同频的完整切线法线可与原高度作直接比较。按米制周期与网格间距分别求横纵中心差分，在 V 轴向上的坐标中核对方向、坡度幅度和对应位置。分别注入翻绿、横移一像素和量程翻倍作反例。常数偏移不会改变坡度，须另找未积水的已知零面。无基准写未知。额外雕刻、不同频带或艺术修过的法线分开评估。拆分后才做残差重组与折返检查。重组吻合本身不能证明真实高度正确。

单库单材质。外部交接 PNG 和参数，库内图像全部打包。默认球只显示结果，平面只检验双向重复。不要向材质库写入灯光、对象、场景、辅助模型或预览网格。用户另有约定时记录具体边界。

## 选择这次要传递的信号

| 参考现象 | 首选信号 | 反证 |
| --- | --- | --- |
| 抛磨、细丝、短划、木纹毛孔 | 完整切线法线、粗糙度与可选切线、漆层法线。高度保留米制信息，通常不用真位移 | 移动灯光，再旋转加工方向。看细丝和漆下毛孔会不会变成白色涂线 |
| 深缝、缺角、雕纹、压条、铆钉、壳口、蜡壁 | 完整高度、完整法线、低频位移及位移后的残差法线 | 看掠角和反射轮廓，逐层关掉验证。不能靠色斑替代凹槽 |
| 清漆、薄釉、湿润盐壳、蜡盖、黏附蜜珠 | 独立湿区、涂层粗糙度与法线，按介质测试 IOR、透射和次表面长度 | 在高光扫过时看边界与积液弯月面是否移动可信。背光和暗部另验。单值高度没有倒扣、游离液滴或薄壳背面 |

先查起始参考图、最终离线源和版本摘要。离线源可以是高模、程序场、AI 生成并配准的周期通道或混合结果。高模应先在平面重排一周期并补齐相邻周期，保留工艺，移除球壳曲率。高模球的正面照片不能作为底色或高度。列出每个通道的来源与精度，区分真实射线命中、程序补充和由高度估算的 AO。没有可靠物理依据时写清采用的尺度假设。

## 一次可复跑的小样

从项目根运行。先做 512×256，确认新建作业、两种引擎、贴图解码、命中和重建链路，再做目标分辨率。下面是可运行的带起伏周期场样例，不能当成实物还原证据。

```powershell
# 从 Surface 配套源码仓库根目录运行
$ErrorActionPreference = 'Stop'
$ctl = (Resolve-Path ./blenderctl.ps1).Path
& $ctl discover --product surface --actions --limit 100
if ($LASTEXITCODE) { throw 'discover' }
& $ctl surface describe
if ($LASTEXITCODE) { throw 'describe' }
& $ctl surface tile-bake --help
if ($LASTEXITCODE) { throw 'tile-bake help' }
$sk = (Resolve-Path 'skills/blender-material-authoring').Path
$root = Join-Path (Join-Path (Get-Location).Path 'runtime/audit') ('relief-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $root | Out-Null
function Invoke-PeriodicRelief ([string]$Request, [string]$Label) {
    $receipt = Join-Path $root ($Label + '-receipt.json')
    if (Test-Path -LiteralPath $receipt) { throw '请改用未占用的标签' }
    $spec = Get-Content -LiteralPath $Request -Raw | ConvertFrom-Json
    $key = (Get-FileHash -LiteralPath $Request -Algorithm SHA256).Hash.ToLowerInvariant()
    $options = @('--rebuild-check')
    if ($spec.mode -in @('projection','material')) { $options += '--strict-inputs' }
    $raw = & $ctl --jobs-dir "$root/jobs" --timeout 5400 surface tile-bake --request $Request --expected-sha256 $key @options
    $status = $LASTEXITCODE
    $raw | Set-Content -LiteralPath $receipt -Encoding utf8
    $reply = $raw | ConvertFrom-Json
    if ($status -ne 0 -or !$reply.ok) { throw "制作失败，查 $receipt" }
    $reply.data
}
python -B "$sk/scripts/tile_fields.py" lattice "$root/input" --width 512 --samples 2 --metres .72 --seed 91 --gain .65 --preview 256 --relief-sigma 2.4 --subdivision 4 --proof
if ($LASTEXITCODE) { throw '生成失败，勿复用旧输出' }
$r = Invoke-PeriodicRelief "$root/input/maps.json" 'emboss'
$r.split
$r.cold.relief_check
$r.cold.uv_consumers
$r.cold.previews | Select-Object engine,view,size,samples,path
$r.comparison.views | Sort-Object max_rgb8 -Descending | Select-Object -First 5
```

保留这三种校验依据。命令参数 `--expected-sha256` 对应**请求文件的原始字节**，空白、换行或编码变化都要重算。回执的 `source_request_sha256` 对应解析后的请求按键排序、紧凑序列化为 UTF-8 的摘要，不能拿来校验原始文件。`manifest_sha256` 用于校验包内清单，复建或迁移时从可信回执读取。

小样的 --samples 是每轴源场的超采样数，和渲染采样无关。制作自烘和投射输入时，先按[烘焙操作](tile-baking.md)填写真实 source、expected_sha256、material 或 high、size_m、射程、编码范围及 channels。自烘须有明确的 signals.height。高模投射读命中 Z 或明确高度信号。报告中核对 bake.coverage、bake.warnings、bake.channels。漏投时先查相邻周期、源对象、正 Z、挤出距离和射程。不可通过增加边距掩盖漏投。严格输入拦下不支持的信号时，回源把可保存的信号另行导出，再在 maps 中重建。

## 选择分频方式

四种模式仍用 surface.tile.v1。height 和 normal 永远保留完整信号。Bump 已经烘进完整法线时，禁止重叠同一高度。只有要做真实起伏时才加 relief。下面是加入已有请求的字段片段，示例中一个周期横宽 1 米，默认半径 1 的球赤道绕一圈。

```json
{
  "height": {"zero": 0.25, "scale_m": 0.04},
  "relief": {"zero": 0.25, "scale_m": 0.04, "split_sigma_px": 3.2,
             "units_per_metre": 6.28318530718, "subdivision": 5, "method": "DISPLACEMENT"},
  "preview": 1024,
  "engines": ["CYCLES", "BLENDER_EEVEE"],
  "studio": {"device": "AUTO", "proof": true, "rig": "neutral", "samples": 48, "uv_smooth": "NONE"}
}
```

- 自动拆分适用于 material、projection、maps。必须提供完整 height 和 normal，height 与 relief 的 zero、scale_m 一致。split_sigma_px 取 0.25 至 24 像素。不要同时输入拆好的两图。横纵环绕高斯低通后先按 16 位位移量化，再按物理纹素间距求切线基，把完整法线旋转到新切面上。看 split.clipped_backfaces 和 displacement_m。相同世界尺度换分辨率时，按像素密度调整滤波半径。控制半径要结合受体细分密度实看，陡坡有折叠时先查完整法线方向、斜率与采样。
- 手工分频只走 maps。去掉 split_sigma_px，在 maps 中同时给 displacement、detail_normal 各自的 PNG 绝对路径和小写 SHA-256。displacement 必须为 16 位。detail_normal 应为切线 +Y、与位移同版，主角近景优先 RGB16。按高差和材质边界在源场分别滤波时，每层都用同一周期。height 和 relief 可各有解码，二者分别记录。
- 冷开读取最终贴图，把残差在理想平面上按单位强度与低频斜率重组，对比原始完整法线。检查 cold.relief_check 的 invalid、mean、p99、max、over_3、over_10 与 worst_xy_from_bottom。坐标原点在左下。若 percentile_method 是 nearest_rank_float32，p50、p95、p99 直接取全部角差由小到大排序后第 ⌈样本数 × 百分位 / 100⌉ 个，单位为度。旧版分位数用 0.01° 分箱，显示零仍可能有小于 0.005° 的偏差。高误差如果集中在砖缝、铆钉、透明液体边缘，要看原图、近景和掠角。理想平面的角误差不包含滤镜、球面拉伸和艺术强度。零均差不能保证画面合格。
- AO 独立保留，在有环境遮蔽输入的引擎接间接光，Blender 原理化没有独立 AO 插口。不要烘进基础色或叠在直接光上。离线射线 AO 需邻近周期和适当距离。高度近似 AO 不等同多层几何遮蔽。用换光、底色单独查看和凹隙实拍检查固定投影或重复压黑。

## 独立微凹凸

先看近景。只有当主高度与完整法线已经还原大形，仍缺少壳板微晶、浆皮细砂或蜡壁粗粝感时，才额外准备一张**独立频带**的灰度高度图。原始底色、高度、AO 和法线都不应含这份额外凹凸。若只是贴图中同一批孔穴在掠光下不够深，先查单位、分频和受体细分。改变主高度或孔口形态后，同步重算完整法线、位移、残差及相关遮蔽，复查湿区、涂层和破口边界。

仅在 maps 请求中使用。先有 relief 和贴图 roughness。不能与回转端面 turn_radius 并用。自烘或高模投射先验覆盖，再用下方 saved 方式导出新请求，按下例追加。沿用上方 PowerShell 会话，给 $grain 传入一张已检查 U/V 双向周期、无透明、非隔行的灰度 PNG16 的绝对路径。下例尺寸和深度只适于测试细晶层，换材质重新标定。

```powershell
function Add-SurfaceGrain ([string]$MapsRequest, [string]$Grain, [string]$Destination) {
    if (Test-Path -LiteralPath $Destination) { throw '请换新文件名' }
    $q = Get-Content -LiteralPath $MapsRequest -Raw | ConvertFrom-Json -AsHashtable
    if ($q.mode -ne 'maps' -or !$q.relief -or !$q.maps.roughness -or $q.end_projection.turn_radius -or $q.micro -or $q.maps.microheight) { throw '需带真实位移和粗糙度图、无回转端面和既有微层的新接图请求' }
    $img = (Resolve-Path -LiteralPath $Grain).Path
    $q.maps.microheight = @{ path=$img; sha256=(Get-FileHash -LiteralPath $img -Algorithm SHA256).Hash.ToLowerInvariant() }
    $q.micro = @{ resolution=@(2048,1024); repeat=9; depth_m=0.000207; coat_depth_m=0; roughness=@(0.14,0.54); minimum=0.19 }
    $q | ConvertTo-Json -Depth 30 | Set-Content -LiteralPath $Destination -Encoding utf8
}
```

1. `micro.resolution` 为微图本身的 [宽,高]，每边 64–4096，允许与主图不同。保留原周期比例或说明使用的微观纵横比例。两轴均按整数 `repeat`（1–64）重复。微层一周期的物理宽度为 size_m[0] / repeat，关注能否解析每粒材料。核对 U/V 边缘、四角和内部相同长度截线。微图接 Non-Color，关闭 GPU 半精度。端面分支和主层共用位置及过渡权重。
2. `depth_m` 表示从 0 到 1 对应的凹凸距离，正值，单位米。原法线接入凹凸节点的法向，距离乘以 units_per_metre，输出接回着色器法向。微层只影响明暗和反光，不改变轮廓、主高度、置换、AO 或已有贴图。涂层深度 `coat_depth_m` 为 0 时保持原接法。非零须先有 coat_normal 图或 params.coat_normal_strength，再按更薄的涂层实看。不要给清亮蜜面和干蜡同等强度。
3. `roughness` 是读取主粗糙度图的低、高两个递增阈值，均在 0–1 内。低端强度为 `minimum`（0–1），高端为 1，中间平滑插值。检查本批粗糙度是否真能区分目标区域，尤其要看湿面、清漆边、暗部和金属。粗糙度分不开时请另做适当分层。
4. 同一输入、尺度、机位和光线分别跑未加与已加的 `Invoke-PeriodicRelief`。在 100% 近景、掠角、远景与换光检查闪点、砂纸感、重复纹和高光是否涣散，比较冷开与纯图重建。只关微层时，从新请求成对移除 micro 和 maps.microheight，或在独立副本中旁路末级凹凸。重组角误差只检主层。
5. 看清两种 flat。`studio.proof` 的 flat 视图用完整法线且保留微层，no_displacement 保留残差与微层，macro_only 关两条法线路径及微层。查每帧的 microheight 标记。下方脚本 `--profile flat` 是独立的纯 UV 无置换版本，同时移除微层。交接这类版本时须注明额外细纹的损失。

## 追加、真实尺度与降级

1. 新建干净工程，文件 → 追加 → material.blend → Material，选材质。新建默认 UV 球，保留出厂 UV，光滑着色。独立取用不需要安装 Surface。实际检查 cold.asset、packed、independent_append、isolated_library_only、objects_in_library=0、meshes_in_library=0，打开 cold.thumbnail.path 和同版本球面实图。
2. 真置换优先看 Cycles。给默认球加普通“细分曲面”，Catmull-Clark，视口和渲染同级，UV 平滑“无”。预览器读取 relief.subdivision 1–6，默认 5。无位移可用 studio.subdivision 0–4，不能和 relief 同传。材质无法替使用者增加受体细分。先在副本观察所需采样密度，6 级有较高显存代价。赋予材质后检查材质设置中的置换方式。DISPLACEMENT 指仅置换，BOTH 指置换和凹凸，切换后重验细节，防止同频率叠加。EEVEE 表现需另看实帧。
3. 数据贴图 Non-Color。用 displacement → 置换节点高度，物体空间，中点 zero，缩放 scale_m × units_per_metre，接材质输出的置换。解码米值为 (像素 − zero) × scale_m。若一周期在物体空间宽 W，倍率为 W / size_m[0]。默认半径 1、赤道 U 方向 n 次时 W=2π/n。物体空间为米且按真实尺寸铺时用 1。改 UV 密度、对象缩放或涂层厚度后重算。确认纵横比，避免把 2:1 的周期强拉到方形。
4. detail_normal → 切线空间法线贴图 → 原理化法向。可指定独立 coat_normal 图或让涂层用较弱的同源法线，检查 params.coat_normal_strength 与 coat_ior。SSS 需要明确 subsurface、subsurface_radius、subsurface_scale。采用 Random Walk 时物理缩放按同倍率换算，未提供 relief 时倍率为 1。没有体吸收、背面的信号不能假作真实厚玻璃或悬滴。
5. 仅法线模式下断开材质输出的置换，把所有读 detail_normal 的法线节点改接完整 normal。保留端面时同步给 End | detail_normal 换图，启用 normal_core 时把 End | Core amount 的 To Min 设为 0。保留高度过渡的内部采样。微凹凸如需保留仍放在最末一级。检查平面、近景、反光、轮廓变化。
6. 有显式分频和独立涂层时，可提供与主图同尺寸的切线 +Y RGB 数据图 `coat_normal_full`。其中 `coat_normal` 为相对于低频置换面的涂层残差。新图是同一套原始数据在未位移切线基上的完整方向。用置换图实际量化值的周期中心差分建基，按物理纹素间距重组 T、B、N 方向。检查 `cold.relief_check.coat` 和亮边。关置换时同步把侧面和端面的 `coat_normal` 换成 `coat_normal_full`，保留强度。旧包缺此图时先判定涂层法线基，不能把仅切换基底的图当成涂层还原依据。
7. 手工复接含透射的材质时，还要在支持的宿主启用材质的光线追踪透射 `use_raytrace_refraction`，核实场景光线追踪、厚度、载体背面。用相同参数对比掠角和正面。端面开关归零只换投射，不能代替物理长度换算。

平面取用优先米制活动 UV 版。已应用缩放、1 单位代表 1 米、UV 与平面轴对齐时，映射的 X、Y 各用该轴长度除以周期米数与 UV 跨度的乘积。例，1 米方板、UV 0–1、0.4096 × 0.2048 米木纹，用 2.44140625 × 4.8828125。等比放大图案时同步换算位移、两路微高度距离和次表面长度。两轴倍率不等先查密度，模型 UV 问题交给 UV 流程。

### 掠角光下出现弧形条纹时

先保留同版本、同机位、同灯光的基线。对照完整法线、仅低频和组合三组，先定位条纹出现在哪层。低频图有条纹时核实元数据、实际有效位数与坡面采样。若只在 EEVEE 出现，检查图像数据块的半精度选项。用同一张位移图，只把 `Image.use_half_precision` 关掉重拍，再单独改法线图作负对照。即使 16 位灰度 PNG，在缓坡求导时也可能因 GPU 读图精度丢失细节。关闭半精度会增加显存占用，无法修复源图本身的量化。

新版含置换的包自动记录 `recipe.relief.full_precision=true`，冷开检查 `cold.displacement_gpu_half_precision=false`。旧版未声明时报告实际值。若为 true，先用相同 PNG 和配方重建并对照掠角，避免直接改母本。诊断完成后仍需在新进程中复验写盘材质和纯图复建的两套画面。

## 方向与端面

主体默认跟随活动渲染 UV，各纹理双向重复，名称留空。mapping 含二维 scale 和 offset。金属直纹优先用 UV_MAP。环绕轴加工的表面可选 tangent 为 RADIAL_Z，需有各向异性。径向切线只管反射方向，切线空间法线仍读 UV。直纹板材切回 UV_MAP，检查中心是否消除旋光。UV 制作与修改交 blender-uv。

验方向性反射时做两次独立对照。先固定材质和相机，镜像灯组，检查反射是否跟随光源。再恢复灯位，固定活动 UV、粗糙度、法线和全部贴图，单独把接入原理化 BSDF 的切线转 90°。可在材质副本里将着色法线与原切线做叉乘再归一化。分别在每个引擎内核对亮带方向、宽度和局部亮度。第二次没有可见差异时，只记录已证实的表面丝痕和换光，不推断该引擎响应各向异性。另用实际板材纹向核对 UV 方向。旋转了整套贴图的对照不能证明单独转动切线起效。

拉丝钢实证中，Blender 5.3 的 Cycles 在只转切线后明显改变亮带。EEVEE 的同条件全帧 RGB8 最大差为 3，肉眼无法分辨。此结果限于这套材质和场景。跨引擎使用时优先保住真实法线和粗糙度的拉纹。禁止将亮条涂进底色来模拟另一引擎的反射。

有经线汇聚的圆头可选 end_projection。该项只影响材质内部采样。局部生成坐标 G 的 XY 减去 0.5，乘 scale，加 centre 或 bottom_centre，采样同一组周期图。abs(2Gz−1) 从 start 到 end 平滑接入。若含真置换，可设 height_priority 0–0.9 在过渡带优先保留凸处。检查上下端图案尺度、接合带和两极形变，尤其观察砖缝、铆钉和六角房的重影。禁止涂抹两极或另投球的特制纹理。改物体比例需重新评估。把绿色数值节点 End | Blend (0 = UV) 设为 0 即恢复全域活动 UV。

### 保留浮雕高度，检查端面中心

同一套贴图先在平板、接合带、正对上端和下端查看。如果换光后仅轴心的凹槽冒出放射高光，分别关涂层法线、残差法线、独立微凹凸和置换，区分表面方向与真实高度造成的痕迹。先查 GPU 高度精度与采样密度。检查侧面、两端是否被同一张图的错误色彩空间或反向绿通道影响。禁止用平滑掉主高度、压平全部法线或降低出图尺寸掩盖问题。

仅适用于轴心附近近似平面、两端沿局部 Z 的平面端投射。在已配准的 `mode="maps"` 请求中，保留 `relief` 和 `end_projection`。给后者增加 `"normal_core":[0.015,0.032]` 可作为起测值。内外半径以生成坐标为单位，均在 0–0.15 内，外减内至少 0.001。基底和涂层的法线强度均不得超过 1。两路共用方向源时，轴心均读取 `normal`。独立涂层要同时提供 `coat_normal` 残差和 `coat_normal_full` 完整图，后者在轴心实际参与着色。对照 `cold.active_maps`、`cold.uv_consumers.core_coat`、`cold.relief_check.coat` 和两端换光近景。无完整涂层图时先按实际位移重组再接入。加工回转端不适用。不同长宽比、异形物件或有真实端面展开时，先试活动 UV 版。

1. 取 `r=length(G.xy−0.5)`，轴心替换权重为现有端面权重乘 `1−smoothstep(内半径,外半径,r)`。仅在内圈按同位置的完整法线给定方向，外圈保持置换后的表面和残差。此项不改位移、不叠两次主起伏。绿色端面开关置 0 时该权重也要归零。
2. 完整方向按 +Y 解码，局部下端反转 Z。若某一路强度小于 1，按位移图 U 与 V 两轴各取前后一个纹素，以高度跨度换米，再除以两倍的单纹素米数。用归一化的 (−dh/du,−dh/dv,±1) 作低频方向。按该路强度从低频插值到完整方向，然后做法向空间变换。Blender 5.3 的矢量变换节点按 `inputs["Vector"]` 接线，切勿依靠隐藏输入的序号。
3. 保持灯光和主高度不动，检查轴心、过渡外圈及侧面近景。避免明亮辐条变成暗洞、环痕或浮雕失焦。另验两个引擎。要在保留端投射的前提下切到无位移完整法线，把 `End | Core amount` 的 `To Min` 调到 0，断开置换输出，把侧面与端面残差图都换成完整法线。保留过渡需要的位移采样。只切断置换用于诊断时，原法线分支仍在。

### 方形边框与角钉

先看正对两端、侧斜接合及换光图。如果完整方形板框在四角被圆形过渡切掉，可试 `end_projection.corner_bias`。取 0–1，只有平面端投射可用，与 `turn_radius` 互斥。缺省 0 沿用原接法。值越大，过渡区越向四角延伸，采样坐标和贴图不变。令 (x,y,z)=2G−1、b=corner_bias。把上述过渡的输入距离改成 |z| × [1+b×(x²+y²−(x¹⁰+y¹⁰)^0.2)]，所有通道共用，随后才用高度参与过渡。

先选定一个完整周期单元的中心，按物理纵横比调 scale 使边框中点连上，再从 0 逐步增加四角延伸。检查四角是否截钉、压住相邻花纹或出现折线，另看侧面压条有没有多出的半截。回到平面复测普通 UV。平铺图本身有缝时，端面过渡无法修复。

### 有轴向加工纹的端部

金属车纹和随轴旋转的连续木纹可试回转采样。前提是已有 `anisotropy` 贴图，`tangent` 设为 `RADIAL_Z`，没有 `relief`。保留同一组完整周期图。以下字段可加到满足条件的请求中，数值是起点。

```json
{
  "tangent": "RADIAL_Z",
  "end_projection": {
    "start": 0.94, "end": 0.988, "turn_radius": 0.012,
    "scale": [0.32, 0.65], "centre": [0.37, 0.9922], "bottom_centre": [0.056, 0.0078]
  }
}
```

`turn_radius` 是生成坐标下的轴心半径，范围 0.0005–0.15。端部径向采样和法线同时转向，加工方向在轴心退弱。木纹另看短孔在交接处有无交叉重影。钢材另看反光有无扇形断面。不要依靠一圈明显模糊或已画好的球极贴图来消除拉伸。真实木材端面若需要横截年轮，应另行准备端纹。直板和无固定转轴的物件请用下文的 uv 版本。已追加回转版时，绿色开关归零也会恢复 UV 切线。

回转面拍到很小的木孔时，沿圆周检查上下左右四个方向。单向采样 `turn_sampling="SINGLE"` 是默认值，左右两侧的短孔可能变成长弧。把 `end_projection.turn_sampling` 设为 `"DUAL"`，用同一组图沿两个正交方向分别读取短纹。过渡共用径向 V，法线沿加工轴转向。若某一区域变软或出现四向镜像，再核尺度、光向与过渡。此模式会增加纹理采样次数，适合有局部短纹的表面。对无孔、长而均匀的加工丝先验单向版本。两者转交平面都用活动 UV 版本。

### 轴心扇条

同心车纹在上下端近拍时，检查宽高光里是否出现等间距辐条。先固定灯光，对比关闭各向异性、关闭法线、提高普通细分三组。若痕迹随切向变化，已有 turn_radius 时可用 `"turn_frame":"TOOL"`，仅适合绕局部 Z 轴的回转加工表面。省略或 SURFACE 沿用原方法。

TOOL 由未经变形的局部 XY 确定加工切向。端部法线以真实受体法线为基础，去除沿转向的抖动分量，在轴心按方向权重退弱。保留母线斜率和贴图细节。不要用球心指向表面的向量替代通用着色法线。对照两个端部、补光、接合与直纹平铺，检查细丝、中心是否失焦以及有无接片。定量时可在同一像素环带沿半径求均值，比对周向周期分量与细丝径向相邻差。这个读数依赖采样位置和机位，不能替代实看。非回转表面优先用纯活动 UV。

## 分层反证

固定版本、镜头和曝光，打开 studio.proof。按回执的 engine 和 view 匹配，不能用序号猜内容。preview 取 128–2048，0 无图。主图和关键近景按请求出图。平铺、偏移、远景、原姿态、背面、侧缝、两端及接合图默认上限 768 像素、16 采样。带 `proof: true` 时可单独提高 `studio.proof_size`（128–2048）和 `studio.proof_samples`（1–512）两项上限。它们受 preview 和 studio.samples 限制。EEVEE 的有效采样限制在 16–64。2K 主角端面检查可送 `"preview":2048,"studio":{"proof":true,"samples":96,"proof_size":2048,"proof_samples":64}`。核实各帧 size、samples、requested_samples，缩略图与通道表另计。

每个视图的 `filter_width` 回读本次渲染的像素滤宽。共用值 `studio.filter_width` 默认 1.15 像素。可另给 `studio.eevee_filter_width`，仅覆盖 EEVEE。两者范围均为 0.5–2.0。若含透射的液面在 EEVEE 像密集砂点，先固定光线、机位、采样和曝光，用同一材质比较 1.15、1.5、2.0 三档，同时看露出的液面、蜡壳边缘和气泡。优先选择不损失关键细节的较小值。把采用值和剩余噪点写进交接记录。追加材质不会改变接收方的像素滤宽或光线追踪设置。不要把像素滤宽与凹凸节点的过滤宽度混用。

若原库和纯图重建在 EEVEE 某张远景大面积变亮，先检查两次拍摄的接触阴影。保持分辨率、光源、样本、相机和着色器不变，用同一库连拍两次。若同库也丢影，可按显存余量为该次请求设置 `studio.eevee_shadow_pool_mb`，如从 512 提到 1024。Blender 5.3 可选 16、32、64、128、256、512、1024、1536、2048。回读视图的 `shadow_pool_mb`、`raytracing`。复拍稳定后再做原库与重建的独立进程对照。这个选项仅影响本次审看，默认沿用宿主值。

灯组 rig 可选 neutral、strip、glaze、amber，或给 1–16 组 lights，每组为 [位置 XYZ，瓦数，宽度，高度，线性 RGB]。用 focus 和 close_span 锁观察窗，pitch、yaw 改机位，tilt、roll、spin 只改摆放。不要靠姿态隐藏失真。

壳壁、断边和深孔等陡面返修后，按新的完整高度和实体来源重新核 AO。保留投射来源和修订范围，明确区分射线烘焙和有限半径的周期高度场估算。检查开口、坡脚、跨缝邻接及凸缘，别把旧壳的遮蔽交出去。AO 分开提供，不能混入底色。若已改动低频置换，按写盘后的实际量化值重算残差法线。理想平面上的法向重组误差只能核数据。另按接收物实际细分步长复拍掠角，核对单独低频、仅完整法线及低频加残差，检查拖纹、锐刺和细口消失。面数不足时先试局部放宽分频。保留全高、完整法线及主轮廓，核对换灯后的实图才决定是否采用。

| 实图 | 检查 |
| --- | --- |
| sphere、relight、sphere_near、sphere_far | 原图对应范围、左右换光、改名活动 UV 的近远景。观察划痕是否游离、材质是否发塑或频闪风险明显 |
| factory、back、seam、north、south、grazing | 出厂姿态、背面、侧缝、两极与掠角。逐张看破口、悬浮和拉丝 |
| repeat、offset_u、offset_v、offset | 纯活动 UV、完整法线、3×3 平铺与半周期偏移。须另外查看原尺寸法线、遮罩、AO 和高度 |
| tile_cross、可选 tile_direct | 前者按真实周期在四角交点检验，启用位移时保留它，改用活动 UV 和直纹。后者保留原材质端面或切线，查适配差异 |
| end_join、uv_north | 启用端面后检查接合，并与不采用端面投射的极区比较 |
| flat、no_displacement、macro_only | 分别是完整法线无位移、只断开位移输出、低频位移关法线。前两张保留独立微层。第二张保留原残差和可能的轴心方向分支，仅用于诊断，不能拿它交付 |

检查 cold.flagged、cold.triage、角点和跨图同向条带。把异常点放回完整边界并和邻近纹理比较。核对 comparison.views 两引擎各自原包与重建的像素误差、最大偏差位置与可见范围。跨引擎比较材质特征，不能按平均像素差认定某引擎正确。再依[独立材质验收](acceptance-and-delivery.md#独立材质验收)复查并记录还原差距。

在 `comparison.views` 中用 `engine`、`view` 找到同一对 source 和 rebuilt。用 `peak_xy_top_left` 在**左上为原点**的实图打开同一局部。`peak_channels` 给出峰值通道，`source_rgb8` 和 `rebuilt_rgb8` 是该点两边的实际值。`pixels_gt8` 统计单点任一通道相差超过 8 级的像素个数。与左下原点的贴图坐标分开记录。大差值要看是否成片、沿缝或改变关键细节，少数差异点也可能落在蜜滴尖部。旧回执缺这些字段时从原尺寸图片重新测量。

### 看见陡壁拖纹或液滴末端平切时

在同一掠角裁片记录具体纹素与高度剖面。对照完整高度、真实低频与遮罩，检查高模薄片是否被投成实心断崖。普通高度图每个纹素只有一个高度。确需保留倒扣或悬空间隙时，标明该表面做不到的部分。若采用贴壁形态，固定未改对照区，沿接触面重构坡脚和上缘，逐层检查表皮归属、重新分频，复算 AO。留存原投射与改动范围，勿把重算结果称为未修改的投射。

液体即使在缓坡也可能出现硬切。先分别关闭透射、清漆、次表面、基底和涂层法线，用同一裁片和相同光线比较。若硬边随透射消失，检查折射路径、体厚、透射强度和基底粗糙度，保留液面独立高光。换光再看是否像不透明的漆。EEVEE 出现密集颗粒时，另测固定采样的滤宽变化和固定滤宽的采样变化，保留原尺寸蜡面、透明区域和一条亮边作为对照。标明原生表现、预览设置和材质调整的区别。单一画面改善不能推断所有接收端都适用。

## 仅用贴图再造一个取用版本

若来源为面板改款，按[完整导出接收](finish-and-receive.md#单独接收面板改款)使用 saved，避免把已进图的控制再乘一遍。下面的原始清单演示不同接法。

承接上文小样。用可信原回执的 manifest_sha256 核实清单和同目录 PNG。迁移包只改脚本的清单路径，保持包内相对路径。脚本不读取作者工程、旧库或灯光。saved 保留材质配方，uv 使用物理尺度、无偏移活动 UV 和直纹切线，二者都保留已声明的独立微层。flat 进一步去除位移、残差和微层。位移包若有独立涂层法线，flat 将 coat_normal_full 作为新包的 coat_normal。缺完整图时拒绝自动转换。

```powershell
$variant = "$sk/scripts/tile_variant.py"
foreach ($profile in @('uv','flat')) {
    $dst = Join-Path $root ($profile + '.json')
    python -B $variant $r.manifest $dst --expected-sha256 $r.manifest_sha256 --profile $profile --name "Sample $profile" --both --proof --samples 24 --preview 256
    if ($LASTEXITCODE) { throw "转换失败 $profile" }
    $proof = Invoke-PeriodicRelief $dst $profile
    $proof.library
    $proof.cold.previews | Where-Object view -in @('sphere','tile_cross','grazing')
}
```

每次转换都会重新选择审看影棚。复拍已确认的像素过滤时，用 `--filter-width` 给两个引擎设共用值，再按需要以 `--eevee-filter-width` 覆盖 EEVEE。滤宽范围 0.5–2.0 像素。需要复核阴影池时加 `--eevee-shadow-pool-mb`。两个 EEVEE 参数均需 `--both`，只影响审看场景。例示的滤宽和阴影池来自蜂巢小样，其他材质先看原尺寸对照再选。

```powershell
$dst = Join-Path $root 'meter-filter-proof.json'
python -B $variant $r.manifest $dst --expected-sha256 $r.manifest_sha256 --profile uv --name "Meter filter proof" --both --proof --samples 64 --preview 1280 --filter-width 0.735 --eevee-filter-width 2 --eevee-shadow-pool-mb 1024
if ($LASTEXITCODE) { throw '滤宽复拍请求生成失败' }
$trial = Invoke-PeriodicRelief $dst 'meter-filter-proof'
$trial.cold.previews | Where-Object view -eq 'tile_cross' | Select-Object engine,filter_width,shadow_pool_mb,path
```

无位移且要看未细分的 UV 切线可加 --smooth-level 0。转出的米制版本应用在实际单位合适的接收物，半径 1 的球占一周期时高度观感可能变弱。各版本分别验图，禁止把球面版的实图当作米制版证据。正式入库需单独获准。
