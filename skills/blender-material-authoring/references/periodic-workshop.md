# 从参考图到可追加的周期材质

## 先冻结旧布局，再关指定的一簇

以镶板练习为例。在项目根用已有的 Python 与 NumPy 运行，`$work` 指向新的独立试验目录。布局表由第一次生成写出，同时锁定抽样、尺寸、量程、中心与单壳位置。下列三次只改变启用状态。

```powershell
$fields = 'skills/blender-material-authoring/scripts/tile_fields.py'
python -B $fields lattice "$work/on" --metres .72 --width 1024 --seed 91 --save-layout "$work/layout.json"
python -B $fields lattice "$work/off" --layout "$work/layout.json" --disable-cluster cluster-009
python -B $fields lattice "$work/restored" --layout "$work/layout.json"
```

每次先检查退出码再往下走。核对保留的 8 簇和 56 个单壳不挪位，原版与恢复版全部 PNG 内容一致，氧化遮罩在三次中不动。该练习有独立底层，换作品要另查底层的依据。按[分件改款](tile-author.md)做两态联动时，提前从放置表与滤波距离制备允许区。

重新分布用一套新输出目录和 `--metres .72 --width 1024 --seed 91 --clusters 8`。沿用相同的种子仍会改变单壳抽样序列。没有摆放表时先重放并对照原图，不凭肉眼相似承诺原位复原。

适用于通用平铺 Material。接到明确的指定模型涂装委托时返回 SKILL.md 的 B 分支。这里不需要球模型文件。源图只用来分析，禁止把球面高光、投影或边界拉成底色。

## 1　把可见事实和制作假设分开

先填[简报](../assets/tile-brief.json)。把参考缩到 160 像素辨认主要明暗分区，再看原尺寸的漫反射区、掠射高光和磨损边。逐项记下观察位置、成因假设、负责的通道、能推翻判断的对照。只有一张照片时无法唯一反推绝对尺寸、粗糙度或光源强度，写出采用的尺度与误差来源。用侧灯左右移动检查亮区是否跟着移动。若一块亮斑原地不动，单看底色和遮罩。

例如横拉丝可见连续细丝和稀疏斜划。假定周期 240 × 120 mm，2048 × 1024 的像素间距约 0.117 mm。小于两像素的丝束合入粗糙度，近看仍需分辨的沟纹提高分辨率并预滤。镶板若取 720 × 360 mm，六列三行的中心距均为 120 mm。记录主缝净宽、铆钉半径、附着范围和希望保留的最小壳口。退远后面板和压条必须仍能区分。

## 2　先做可修改的周期小样

从项目根用 PowerShell 7。可运行[周期场示例](../scripts/tile_fields.py)，需要 Python 和 NumPy，使用当前项目 Surface 的 PNG 编码器。示例仅生成原始通道与请求，材质制作、冷开和复建通过公共 CLI 执行。脚本的 filament 用于连续方向表面，lattice 用于有凸起筋条、紧固件、氧化与附着的镶板。先按参考改变宽度、周期与高度增益，再决定哪些形状需要重画。两例均为起点，强重复、过黑或模糊的附着物须退回。自编新图时可复制脚本到本次工作目录，保留 Period 和写出函数，替换场函数。不得改技能原件。

```powershell
$ctl = (Resolve-Path ./blenderctl.ps1).Path
$tool = 'skills/blender-material-authoring/scripts/tile_fields.py'
# $root 设为本次获准的新目录绝对路径。下级输出目录必须尚不存在。
$jobs = Join-Path $root 'jobs'
python -B $tool filament "$root/steel" --width 2048 --metres .24 --seed 42 --gain .85 --preview 384
if ($LASTEXITCODE -ne 0) { throw '方向纹生成失败，停止使用该目录' }
python -B $tool lattice "$root/panel" --width 2048 --metres .72 --seed 91 --gain .65 --preview 384
if ($LASTEXITCODE -ne 0) { throw '镶板生成失败，停止使用该目录' }
foreach ($case in @('steel','panel')) {
    $req = (Resolve-Path "$root/$case/maps.json").Path
    $key = (Get-FileHash -LiteralPath $req).Hash.ToLowerInvariant()
    $reply = & $ctl --jobs-dir $jobs --timeout 1200 surface tile-bake --request $req --expected-sha256 $key --rebuild-check
    $reply | Set-Content "$root/$case/result.json" -Encoding utf8
    $r = $reply | ConvertFrom-Json
    if ($LASTEXITCODE -ne 0 -or !$r.ok) { throw $reply }
    $r.data.cold.triage | ConvertTo-Json -Depth 8
    $r.data.cold.thumbnail
    $r.data.comparison.views | Sort-Object max_rgb8 -Descending | Format-Table engine,view,max_rgb8,mae_rgb8
}
```

- 同一组修改只改一个变量。保持 seed、周期、采样、引擎与灯光不变。gain 只改变物理高度，自动重算斜率和高度跨度。比高度时先按 (值 − zero) × scale_m 解码成米。需要常量对照时另存 maps 请求，移除对应 maps 键，改在 params 写同名标量，再取请求摘要。只对支持参数的扩展通道这样做。
- 连续场在像素中心采样。噪声网格按整数格取模，逐层用固定独立种子。局部图元以 (u − 中心 + 0.5) % 1 − 0.5 求最短距离，V 同理，按真实宽高换算长度。四角、卷积和差分都循环取样。相同遮罩、磨损历史与扭曲坐标驱动同一处颜色、粗糙度和高度。导出前查裁切范围。高度中央差分除以两倍像素间距，归一化 (−dx,−dy,1) 再编码到 0–1。数组向下递增时反转 V 导数。+Y 法线只接一次。底色输入此脚本为线性，编码器转 sRGB。
- 拉丝按 U 建长丝与短划痕，保持活动 UV 切线。把 anisotropic_rotation 从 .25 改到 0 检查高光方向。木材先扭曲年轮再沿同一场排导管，节疤改变周围纤维走向。孔隙应同时影响起伏和漆层，用 coat_weight=0 的对照判断清漆。浇筑面先做骨料与浆体，再做气孔和规则对拉孔。判别大块重复时先关孔看浆体，后恢复孔，避免大尺度色阶随纬度变化。
- 釉砖按整格周期建立倒边和连续缝宽。图案高度用带变化半径的曲线路径生成，釉裂与修补共享裂纹，只有金属填料露出时才提高金属度。青铜先刻压条和铆钉，再积氧化层与潮湿膜，壳体沿潮区聚集。用关闭氧化层的对照查结构。蜂房错行使用偶数行，同一批循环邻居求最近与次近距离差作房壁。封盖按房间分簇，蜜液由厚度色与湿膜近似。用关膜及换光检查有无画死的反光。真实悬空、视差和体积透光不能靠高度辅助图实现。

## 3　烘焙与漏项

上例给出完整法线。要在相同场上检查真实起伏，给 lattice 新目录并追加 `--relief-sigma 3 --subdivision 4 --proof`，按[置换与分频](tile-relief.md)复核整套对照。微米划丝通常保留全法线与各向异性即可。切换任何参数都保留原输入与上次回执。

稳定的配准图直接走 maps。需要保留节点源或临时浮雕投射时按[烘焙模板](tile-baking.md)写请求，在同一条 tile-bake 命令加 `--strict-inputs`。它仅用于 material / projection，发现省略的原理化输入会在覆盖测试前报 TILE_OMITTED_INPUTS。比如遗漏清漆时在 channels 加 coat_weight、coat_roughness，常量 IOR 写入 params.ior。无法表达的输入单列损失，确需近似时保留警告跑普通模式。严格模式也无法推断未声明的独立遮罩、空图或错误语义。逐项对源端口、输出列表、极性和起伏位置。

投射时先按米测接收面至源最高和最低点。假设表面位于 Z=11–29 mm，起射高度可先用 32 mm，射程约 24 mm，前提是范围内无背衬。实测命中不足先看孔洞位置与邻片，命中全满仍要查背面串射。用同一小样比较两个射程，读高度解码极值和边界。AO 噪点提高 samples 做同位置复核。平铺全幅 margin 从 0 开始，禁止用扩边填漏射。

## 4　按回执返修与交接

| 回执与图 | 判断和下一步 |
|---|---|
| cold.triage.bands | v 是横带，u 是竖带。按左下原点查 low_index 和 high_index。标量或底色亮度沿整行列取均值，仅看每周期 1–4 波。低频标准差占全图至少 0.8 且跨度至少 0.12 才提示。细方向纹、斜带、局部亮斑及法线可能漏掉。规则宽条也会触发。看 3×3 和常量对照，不能据此自动判坏。 |
| cold.triage.edges 和 cold.diagnostics | U 边看自下起第 index 行，V 边看自左起第 index 列，均从零起。以顶行为零的图像查看器换算为 H−1−行号。只合并同轴同原因的最坏位置，index=null 表示整边统计。按 sheets 回看半移和四角，再查原尺寸对应点前后各 8 像素。共址可能是同一木孔跨边，先用双倍分辨率周期预滤再降采样，保持相位。整边偏移则先关掉非周期包络和错误边界滤波。 |
| cold.previews 和 cold.uv_consumers | 每个引擎有 repeat、offset_u、offset_v、offset 四种平面诊断。球看 sphere、relight、sphere_near 和 sphere_far，后两张使用改名活动 UV。只允许默认球预览和缩略图，平面只查重复。preview=0 没有实图和新缩略图，不能作为交付凭据。老库 verify 不会补缩略图。打开 cold.thumbnail.path 核实冷开读回内容。 |
| comparison.views | --rebuild-check 要求非零 preview。原包与仅 PNG 重建包分别冷开。每个引擎内部逐视图比较，最大误差和平均误差按 RGB8 计。核对 source、rebuilt 与跨引擎同机位实图。检查峰值区域和关键光学层，低误差不能证明原版正确。比较保存在原 job/comparison.json，重建回执在 comparison.job/receipt.json。 |
| 返修后 | 新目录、同视图重跑，对照改动及未改通道摘要、接线和遮罩位置。用 verify_request 单独复开，检查 package 内只有材质库、PNG、清单及用法。记录近似、退回、实机未验和样本版本。独立追加和纯图重建均不能替代用户或独立评审的画面判断。 |
| studio.proof | 逐一按 engine 和 view 查找附加视图，视材质功能而定。带真置换时看 flat、macro_only、no_displacement 及近景。平面 tile_cross 查有真实起伏的四角。含端面或环向切线时同时检查 tile_direct，辨认坐标适配的影响。 |

## 5　复现窄边异常和较弱的多图横带

第二次复核优先看 `cold.triage.crops`。每个触发 local_jump 的通道按轴提供最突出位置的 64 × 64 跨边原尺寸 PNG。图内没有插值、箭头或亮度拉伸。U 缝在中间两列之间，V 缝在中间两行之间。用最近邻放大，连同通道四格和原图判断变化是贯穿断线还是局部纹理。preview=0 不生成裁片，非局部偏移仍要看全边。角点另看 diagnostics 的 corners。

`cold.triage.joint_bands` 补查单图阈值以下的共同调制。每图跨度至少 0.12、低频标准差占比至少 0.25，至少两图同轴同主频且一图占比达到 0.5 时列组。核对每图高低位和实际湿区，不能把同频视为同相或错误。合法分层、相反的高低变化也会提示。局部重复焦点、斜带仍按实图审看。

下面按一格 120 mm 和 10 × 5 布局生成双波纹镶板。脚本支持偶数列 4–16，行数为列数的一半。rib-width 是整条筋宽与格距之比，clusters 取 0–48，waves 取 1 或 2。三个参数只影响 lattice。可将 clusters 单独改为 0 查壳缘，其他造型仍需编辑场函数。改变 width 会改变最细噪声频率。验证采样时锁定 width、seed、物理尺寸和所有造型参数，仅切换 samples。2 表示每轴二倍，每输出像素平均四个子采样的线性信号，再从滤过的米制高度求法线。width × samples 上限 4096。该参数与 Cycles 烘焙射线样本无关。

```powershell
foreach ($n in 1,2) {
    python -B $tool lattice "$root/test$n" --width 1024 --metres 1.2 --seed 173 --gain 1.35 --columns 10 --rib-width .198 --waves 2 --clusters 23 --samples $n --preview 320
    if ($LASTEXITCODE -ne 0) { throw "场生成失败" }
    $req = (Resolve-Path "$root/test$n/maps.json").Path
    $key = (Get-FileHash $req).Hash.ToLowerInvariant()
    $result = & $ctl --jobs-dir $jobs --timeout 1200 surface tile-bake --request $req --expected-sha256 $key --rebuild-check
    $result | Set-Content "$root/test$n/result.json" -Encoding utf8
    if ($LASTEXITCODE -ne 0 -or !($result | ConvertFrom-Json).ok) { throw $result }
}
```

同尺度检查两版的铆钉中心、波峰、壳口与湿区位置。先对比原位置的局部跳变，再检查是否出现新的最坏点，最后在近景确认结构没有被抹掉。不能用报警数下降换取轮廓模糊。仅有单图时无法从既有图恢复更高采样的源场。
