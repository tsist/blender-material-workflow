# 双向平铺材质的制作、烘焙和取用

有[分件返修](tile-author.md)要求时，烘焙前保存底层、顺序、原始量程与局部变换。记录 PNG 左上起点、行列、循环位移、旋转和镜像顺序。半砖偏移时不能用未移位的网格裁成图。先按通道扣除仍被上层遮住的区域，再按实际滤波半径沿 U、V 回绕扩张。法线中心差分还读相邻一点。独立微高度按自己的尺寸检查，没参与改款就锁整图。拒绝依赖全局归一化或无限邻域的局部保证。

这里的“材质球”指独立 Material。交付时连预览球也不带。以可直接追加的材质库、周期贴图和清单为准。任何预览几何都不能参与验收。若用户指定真实产品涂装，改走文末的整件分支。

## 先把周期做对

1. 填[专用简报](../assets/tile-brief.json)，从参考提取材料构造、大小关系、光泽、色差成因和表面方向。声明一周期横宽与纵高（米）、U/V 方向、目标画幅、观察距离、色彩空间和样本边界。球的半径、轮廓和基座不进入周期设计。
2. 以展开后的二维单元为母版。图案跨出右边界的部分平移一个周期补到左边，上下同理，角落要补对角。程序噪声可用周期函数或把 U、V 的正弦余弦对输入四维噪声。经扭曲、遮罩、磨损和多层叠加后重新检查周期。主周期图同尺寸、同原点、同方向。用合适的周期边界采样生成法线，避免边缘差分读成黑色。不要把第一列复制到最后一列应付检查。
3. 砖缝、木纹、蚀坑、蜡壁与破损按相同物理位置组织。钢面让切线随 U 走，禁止用球纬度削弱极区反光。木纹沿纤维方向连续，清漆与木孔分别控制。浇筑层和潮线可用更大的重复单元或独立可控的周期变化。检查整片是否反复出现等距明暗条。蜂蜜的厚度色可近似，真实悬垂剪影超出纯材质能力时记录限制，禁止加实体。
4. 先用小图核验周期、极性和物理量。中性光与掠射光分别检验，缩小再看。先解决大形重复再加微结构。选用程序、已配准贴图、高模投射或混合工艺。不要烘焙预览球，也不要把球的 UV 岛、极点、球心渐变、镜头高光、环境投影、特定物件的积灰或阴影带入平铺单元。

## 公共入口与请求

从零制作可运行[方向纹与浮雕示例](periodic-workshop.md)。其中也给出严格输入检查、同视图双引擎重建、基础球缩略图与异常定位办法。砖雕、压条、蜂房等需要真实起伏时，先读[置换与残差法线](tile-relief.md)，把附加字段写到本次新请求中。任何模式都禁止烘焙球的高光与轮廓。

从项目根用 PowerShell 7。先查 `discover`、`describe` 和帮助。若当前安装缺少此动作，注明版本差距。已发布的旧版及只读扩展不会自动具有本地新增能力。使用完整项目和项目指定 Blender。

```powershell
$ctl = './blenderctl.ps1'
& $ctl discover --product surface --actions --limit 100
& $ctl surface describe
& $ctl surface tile-bake --help
$root = Join-Path (Join-Path (Get-Location).Path 'runtime/audit') ('tile-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $root | Out-Null
$jobs = Join-Path $root 'jobs'
$templates = './skills/blender-material-authoring/assets'
function Invoke-SurfaceTileRequest([string]$RequestPath) {
    $hash = (Get-FileHash -LiteralPath $RequestPath -Algorithm SHA256).Hash.ToLowerInvariant()
    $inputRequest = Get-Content -LiteralPath $RequestPath -Raw | ConvertFrom-Json
    $options = @()
    if ($inputRequest.mode -in @('projection','material')) { $options += '--strict-inputs' }
    $reply = & $ctl --jobs-dir $jobs --timeout 5400 surface tile-bake --request $RequestPath --expected-sha256 $hash @options
    $exitCode = $LASTEXITCODE
    $result = $reply | ConvertFrom-Json
    if ($exitCode -ne 0 -or !$result.ok) { throw ($reply -join [Environment]::NewLine) }
    $result.data
}
```

选择下面一种模板。模板里的文件、名称、米制尺度、采样和射程须改成现场值。小样建议 128 或 256，确认后重跑目标分辨率。输入是本地直接绝对路径和实取的小写 SHA-256。加载可信副本前核对版本，不信任来源不明的摘要。脚本只负责组装请求。烘焙、打包、复开和预览均由插件完成。

### 路线一　从可编辑节点烘一周期

复制[自烘模板](../assets/tile-material.json)。从工作副本读取确切材质名和节点名，源图先内嵌，库链接本地化，1 单位为 1 米。保留原作者配方和编辑版本作生产记录。用单一静态原理化 BSDF 直连材质输出的表面，Alpha 未连接且等于 1。多 BSDF 混合需先在副本把可导出的物理信号整理成明确输入，无法无损表示的成分列入差异。输出端体积、真位移不在此烘焙路径内。

```powershell
$p = Get-Content -LiteralPath "$templates/tile-material.json" -Raw | ConvertFrom-Json
$p.source = 'C:/SurfaceDemo/sample/periodic.blend'
$p.expected_sha256 = (Get-FileHash -LiteralPath $p.source).Hash.ToLowerInvariant()
$p.material = 'WaveTile'
$p.resolution = 256
$req = Join-Path $root 'material.json'
$p | ConvertTo-Json -Depth 12 | Set-Content -LiteralPath $req -Encoding utf8
$r = Invoke-SurfaceTileRequest $req
$r.bake | ConvertTo-Json -Depth 10
$r.cold | ConvertTo-Json -Depth 10
$diagnostics = Get-Content -Raw -LiteralPath $r.cold.diagnostics | ConvertFrom-Json
$diagnostics.normal | ConvertTo-Json -Depth 10
$r.cold.channel_sheets.PSObject.Properties | ForEach-Object { $_.Value.path }
$r.cold.uv_consumers
```

- 插件在离线进程做临时采样面，世界 XY 居中，Z=0，宽高由 `size_m` 决定，0–1 UV 名由 `uv` 指定。这个名字只供作者读源，生成的 Material 读取任意活动渲染 UV。指定对象坐标、缺失属性和非周期局部场须先解除。
- 要导出高度，在材质最外层提供归一到 0–1 的浮点输出，按 `signals.height.node` 与 `socket` 精确填写节点内部名称和输出名。没有明确高度就同时移除 channels 中的 height、顶层 height 和 signals.height，不从颜色猜高度。mask、wear 同样需要各自独立浮点输出。
- 自烘平面没有真实孔隙，几何 AO 常为白。需要真实凹槽遮蔽时用投射，或从周期母版接入独立 AO。AO 不应预乘进底色。

### 路线二　把高模烘到周期单元

用[高模投射模板](../assets/tile-projection.json)替换上例的模板，填写 `source`、源摘要和 `high` 对象名数组，删去脚本的 `$p.material` 赋值。先准备可见的静态高模副本。每个有效材质符合上面的直接接线要求。插件自动创建临时低模平面，接收端固定为这一周期。不要传预览球或原物件作为接收端。

1. 以一周期中心为世界原点，单位为米，正 Z 为凸起方向。将高模细节覆盖整个采样范围，四边和四角预备相邻周期，尤其是遮蔽和斜坡。不要让不相关零件落入投射列表。按遮挡关系检查从上方能否看到目标表面，单次投射不能表达倒扣和多层悬空结构。
2. `cage_extrusion` 是从接收面向外的起射偏移，略高于最高点。用 `ray_distance` 覆盖从起射处到最深凹处的实际距离并避开后面的表面。模板 0.05 与 0.10 仅适合示例。这里用自动挤出和射程，不支持任意形状的自制笼。选择高模到活动平面，先以白色发光、零边距测命中，再逐图烘焙。发现 `TILE_INCOMPLETE_COVERAGE` 时核范围、方向、显隐、射程与源列表。增加边距不能修复漏投。零漏投也可能串射，须看凹槽、斜坡与背衬。
3. 投射模式选 height 且省略 signals.height 时，自动按命中处世界 Z 编码。解码米值为 `(H - zero) × scale_m`。例如零位 0.25、跨度 0.05 米可表示 −0.0125 至 +0.0375 米。记录实际输出范围。若指定 signals.height，所有源材质须有对应浮点信号。
4. 只把覆盖合格的贴图及其独立材质送审。高模、低模和投射中间件不交付。平面周期外展只用于烘焙计算。需要真置换时保留完整 height、normal，按[分频操作](tile-relief.md)让插件将烘出的周期高度按米制拆分，或用离线设计的低频与残差走 maps。确认 AO 的实际来源、半径和边界。不要把从高度估算的遮蔽写成高模直烘。

### 路线三　从已配准贴图或生成图重建

[贴图模板](../assets/tile-maps.json)的 maps 每项都填 `path` 和 `sha256`。只选同版、同相位 PNG。使用单个整数表示方图，或在 maps 模式用 `[宽,高]` 表示矩形。路径为绝对路径。法线源必须已经是 OpenGL +Y，DirectX 图先在上游明确反转绿色通道再检查。不得靠改文件名或色彩空间标签反转。通道打包图先按接收约定拆出，不假设 RGB 的含义。

```powershell
$p = Get-Content -LiteralPath "$templates/tile-maps.json" -Raw | ConvertFrom-Json
foreach ($row in $p.maps.PSObject.Properties) {
    $row.Value.path = Join-Path 'C:/SurfaceDemo/sample' ($row.Name + '.png')
    $row.Value.sha256 = (Get-FileHash -LiteralPath $row.Value.path).Hash.ToLowerInvariant()
}
$req = Join-Path $root 'maps.json'
$p | ConvertTo-Json -Depth 12 | Set-Content -LiteralPath $req -Encoding utf8
$r = Invoke-SurfaceTileRequest $req
```

## 通道、数值和接线

| 角色 | 生产与接收 |
| --- | --- |
| 必需 base_color | 原理化基础色信号单独接强度 1 发光烘焙，线性结果编码为 sRGB。切勿以带照明漫反射替代金属底色 |
| 必需 roughness、metallic | 标量信号分别转发光得到线性值，Non-Color。检查裸金属、釉和锈层边界与明暗是否一致 |
| 必需 normal | Cycles 切线 +X/+Y/+Z，Non-Color，经法线贴图节点接入法向。已含凹凸时不再用同一 height 二次叠加 |
| 可选 ao、height、mask、wear | 独立线性数据，保留在节点中供取用。默认不连基础色、法线或位移，必须另看原图与跨边连续 |
| 可选 coat_weight、coat_roughness、anisotropy、anisotropic_rotation、transmission、subsurface | 对应原理化输入的标量，贴图使用 Non-Color。直纹使用活动 UV 切线。厚度吸收、多层散射和视角效应需另行对照，不能仅凭权重宣称等效 |
| 可选 displacement、detail_normal、coat_normal | 外部图走 maps，低频位移与残差成对，另可配独立涂层法线。自烘与投射可从完整高度和法线自动拆前两图。仅在明确传入 relief 时启用真位移 |

可选 `params` 可设后六项常数、`ior`（1–4）和 `normal_strength`（0–10）。同一项不可重复提供图和常量。法线强度默认 1。烘焙方图边长 64–4096，samples 1–256，margin 0–64。周期全幅优先 0，扩边不能创造无缝性。自烘和投射产出 16 位 PNG。maps 输入为 8/16 位 RGB 或单通道灰度 PNG，底色和法线须 RGB，标量图若 RGB 必须等灰。单张不超过 160 MiB，矩形边长 64–8192，像素总量不超过 8192×4096。常数图也要与主图尺寸一致。仅 maps 的可选 [microheight](tile-relief.md#独立微凹凸) 单列分辨率，必须是灰度 PNG16。

## 从回执到交接

1. 读 `bake.coverage`、`bake.channels` 和 `bake.warnings`。发现未导出的链接、常量或非默认物性时，选择补图、补参数或明确记录无法保真。不要用未知默认值放行。maps 只接图，无烘焙回执。每次换源或改图都重跑，原包不覆盖。
2. 查看 `cold.diagnostics` 与 `cold.flagged`。计算比较边界跳变与邻域、方向偏移、角点，以及法线长度和方向。首尾像素是相邻采样中心，无需完全相等。规则花纹可能误报，缓慢渐变和重复焦点也可能漏报。始终看全幅、边缘两侧、四角和贴图原值，凹凸要查斜率。U 断裂优先修左右，V 断裂优先修上下，四角连同对角邻片一起修。
3. `preview` 可设 128–2048，0 只做技术复核。逐张打开 `cold.channel_sheets` 的通道四格图。左上是 3×3，右上横移半周期，左下纵移，右下双向移。找边界移到画面中央后仍出现的折线、周期色带或断纹。四格用最近邻抽样，细节或锯齿须回到原尺寸 PNG 核对。按 `cold.previews` 看最终着色，各指定引擎提供同样四种平铺、普通球和换光。查 `cold.uv_consumers` 的球、平面改名前后名称和对应实图，不能只凭 active_uv 布尔值放行。再按用途补足原尺寸近景、缩图与实物参考对照。若球极变形，检查平面与活动 UV 采样，不得改几何。
4. `package/material.blend` 仅含一个带资产标记的 Material 和打包 PNG。独立进程只带该文件追加，无原场景、原球和外部贴图。手动取用时在新文件选“文件 → 追加 → material.blend → Material”，直接赋给默认 UV 球。按 USAGE.md 设置普通细分、UV 平滑和材质位移。切换任意名称的活动渲染 UV，检查采样、切线和粗糙度，在临时副本试改映射尺度再还原。禁止添加专用物体、属性或造型修改器。
5. 用受信的初次回执复验和只图重建。重建请求只用 PNG、参数和语义，不读取作者或已有材质库。移动交付包后，verify 更新 manifest 路径并保留可信摘要。重建请求按实际目录更新 PNG 路径并核对原有摘要，禁止用重新散列掩盖换图。只交付 package 内的材质、清单、PNG 和 USAGE.md。清单 recipe 记通道、参数和尺度，USAGE.md 给通用接法。交付人另附本案的视觉偏差、适用范围、来源许可与复核结论。预览与审看记录分放。

```powershell
if ((Get-FileHash -LiteralPath $r.verify_request).Hash.ToLowerInvariant() -ne $r.verify_sha256) { throw '复验请求已变' }
$check = Invoke-SurfaceTileRequest $r.verify_request
if ((Get-FileHash -LiteralPath $r.rebuild_request).Hash.ToLowerInvariant() -ne $r.rebuild_sha256) { throw '重建请求已变' }
$rebuilt = Invoke-SurfaceTileRequest $r.rebuild_request
```

复验和重建后均按[材质验收](acceptance-and-delivery.md#独立材质验收)看实图。状态 `review_required`、`accepted=false` 保留给人工或独立 Agent 判断。游戏引擎中的切线、压缩、mip、动态和预算只记录实际测试结果。

## 可调资产和接收

基础烘焙回执只对应当前输入及选定接法。需要调节、按实际状态导出、在 Arnold 等目标端试渲或做库内回取时，继续[可调资产与独立取用](finish-and-receive.md)。若出现跨界尖峰、缩远重复、方向高光或涂层残差争议，按[案例对照](material-evidence.md)选择能区分原因的试验。

## 仅当委托指定模型

需在指定实物上展平材质时按[整件交接](acceptance-and-delivery.md#两版交接)使用 assembly-export / assembly-receive，明确具名 UV、白模、覆盖范围和 height_mode。它会依赖原模型，不能签收独立材质。指定模型自烘另查 [UV 双向交接卡](uv-handoff.md)。本周期投射工具只接收到临时 XY 单元，不支持任意高低模配对、定制笼或 UDIM。不得误报或调用已退出主线的旧插件。
