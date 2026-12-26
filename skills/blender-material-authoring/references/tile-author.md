# 在同一个周期内只改指定分件

## 先选范围

| 口头要求 | 要核实的事实与路径 |
| --- | --- |
| 只去这一簇，保留其他壳 | 先看有没有可重放布局与独立底材。已做成分层作者工程时按下方流程。只有镶板练习输入时用[冻结布局](periodic-workshop.md)的 `--disable-cluster` |
| 簇数少一些，允许换位置 | 新开布局并保留旧版。用 `--clusters` 重新抽样，重新验全部区域。若位置必须保持，按稳定 ID 逐簇改 |
| 只改窗下那一块 | 返回[指定模型流程](../SKILL.md)。用专属遮罩或独立 UV 隔开同 UV 的重复区域，先分离共用数据。每个周期都变化的方案会波及其他窗户 |
| 全体减湿 | [原生调节与接收](finish-and-receive.md)先试涂层覆盖倍率，锁住图案布局。若要改变真实水深或干湿分布，需干图和原湿膜规则，另建整体版本 |

支持带可核记录的独立创作副本。旧库的普通材质继续按原有调节与导出操作。尤其不能从旧青铜的成图唯一推回壳下铜锈。没有作者记录时可用原有完整图、明确遮罩和已核对的作者输入另制样板，禁止把它说成旧件无损恢复。后台缺失时保留原材质和原生调节，从冻结布局或完整周期图做得到的部分继续。

## 在 Blender 里操作

在已构建的 Surface 0.10.0 源码根目录运行 `python -B scripts/example_author.py`，打开打印出的原版作者文件。试选左右任一侧的橙色圆章（名称 `Orange disk`，ID `disk`）。隐藏时应露出连续的乳白色波纹。再按名称选回已隐藏的层，勾选显示并生成复原版。加 `--exercise` 会在独立目录自动测试全程。

此例隐藏后，PNG 左上原点下的像素 (0, 48) 与 (255, 48) 的红通道都应至少减少 180 级。底色与粗糙度各改变 2644 个像素，复原版清单与原版一致。这些数值只适用于脚本生成的 256 × 128 小样。下文 `upper` 是另一块招牌的图层，用圆章试跑时要换成 `disk`。

在三维视图打开 Surface 侧栏的“当前创作材质”。选“在图上点选”，将鼠标移到目标，左键选取。按 R 在单周期与 3×3 间切换，Esc 或右键取消。规则网格的橙框标识当前砖，蓝框表示同母模的其他砖。轮廓只用于定位，实际可改的纯釉面以稍后检查的高亮图为准。

需要带“分件改款”的侧栏版本。先另存独立的作者工程副本，选择预览球材质。在侧栏按名称或输入 UV 定位。跨边两半属于同一件。重叠处按名称区分上层和下层。只有已经标注的分件可以改。选择线性 RGB 倍率或切换显示，指定同一个本地工作目录和你信任的项目 `blenderctl.ps1`。工作目录应独立于素材库。

点击“高亮并检查范围”，再用“放大检查选区”看橙色区域。按 R 切换重复效果，左键或 Esc 返回。核对联动通道与保留的全局倍率。禁改区有误就退回作者资料。高亮缩略图用于定位可见主体，细线可能加宽显示，实际范围以各图的计划遮罩为准。生成只写新候选，当前窗口不会切换工程。复制候选路径，在新的独立进程继续。旧版本被拦截时读回最新候选。没有侧栏时直接用后台，只有侧栏时可只导出检查请求。

## 用公共入口做一次完整改款

以下 PowerShell 7 示例从项目根运行。先用 `discover` 查到 `surface tile-author` 并检查 `surface describe` 中原生能力 `tile_author` 为 1。四个操作都用 `surface.tile.author.v1`。同一修改线从开始到结束使用同一 `--jobs-dir`。换工作根相当于独立的改款历史。侧栏对应根为选定目录里的 `Surface-author-jobs`。不覆盖旧请求和母本。

```powershell
$ctl = (Resolve-Path './blenderctl.ps1').Path
& $ctl discover --product surface --actions --limit 100
& $ctl surface describe
# $jobs 为现有工作目录。$source 和 $known 为可信交接记录中的作者副本绝对路径和小写 SHA-256。
function Invoke-SurfacePartRequest([hashtable]$Body) {
    $Body.schema = 'surface.tile.author.v1'
    $req = Join-Path $jobs (([guid]::NewGuid().ToString('N')) + '.json')
    $Body | ConvertTo-Json -Depth 60 | Out-File -FilePath $req -Encoding utf8 -NoClobber
    $pin = (Get-FileHash -LiteralPath $req -Algorithm SHA256).Hash.ToLowerInvariant()
    $raw = & $ctl --compact --jobs-dir $jobs --timeout 1800 surface tile-author --request $req --expected-sha256 $pin
    $exitCode = $LASTEXITCODE
    $reply = $raw | ConvertFrom-Json -Depth 80 -AsHashtable
    if ($exitCode -ne 0 -or !$reply.ok) { throw ($raw -join [Environment]::NewLine) }
    return $reply.data
}
$src = @{path=$source; sha256=$known}
$s = Invoke-SurfacePartRequest @{op='inspect'; source=$src}
if (!$s.editable) { throw $s.reason }
$s.record.spec.layers | Select-Object id,label,kind,enabled,gain
$s.gains
```

示例指定招牌 `upper`，仅在确认 ID、预期位置、遮挡和倍率后使用。换青铜样板时目标是 `target`，镶板示例是 `cluster-009`。青瓷跨缝例改用 `@{id='tile-0-0'; gain=@(1.06,1.0,0.94)}`。修改的是线性 RGB 的绝对倍率。非默认的全局原生倍率须明确核准并一次性继承，按读回原值传递，不能把舍入后的面板显示值代回。

```powershell
$edit = @{id='upper'; enabled=$false}
$p = Invoke-SurfacePartRequest @{op='plan'; source=$src; revision=$s.record.revision; edit=$edit; inherit=$s.gains}
$p.preview
$p.allowed
```

**在此打开高亮图。** 检查跨缝两边是否选中同一处、同模其他实例和遮挡区是否锁住。计划文件旁的 `allow-*.png` 按通道声明邻域。对已知真值，可在上述计划请求增加 `expect`。例如这份招牌的两处跨边观察点可用 `@{base_color=@{min_pixels=39000; samples=@(@(0,239,0,-220),@(1023,237,0,-220))}}`。每行按 PNG 左上零基的 x、y、分量、带符号最小码值差排列，正数要求至少增加，负数要求至少减少，0 要求精确不变。分量 0 表示红通道或灰度。检验对象为应用全局倍率前的结构改款。此例的阈值不能挪给别的作品。未传正样本时，后台仅自动查保护区和基本改动量，仍要独立检查改对了什么。

```powershell
$next = Invoke-SurfacePartRequest @{op='build'; plan=@{path=$p.plan; sha256=$p.plan_sha256}}
$next.author
$next.author_sha256
$next.manifest
$next.manifest_sha256
$next.checks
```

用返回的作者路径与摘要做下一次 `inspect`。恢复时从改后版重新提交原始值，例如 `enabled=$true` 或 `gain=@(1,1,1)`。不得给量化后的成图乘倒数。另从原始作者版重做一次时在 `plan` 请求指定新的独立 `branch` 字符串。旧计划与旧摘要不能挪用。并行提交同父版只有一次可以生效。未保存修改、共享图、换图、改线、驱动、动画、物理标定冲突或版本失配时保留原件，先在作者工作副本内找出原因。

若旧工程提示已有新版本，保留原件，在同一工作目录选择“找回最新”。此操作按工程身份、主分支和文件摘要查找，不能跨工作目录或任意分支搜索。CLI 分支请保留每次成功返回的作者路径及摘要。不要按目录修改时间猜最新，也不要选中断后留下的临时目录。

## 新建作者工程

已确认的 `spec` 通过 `Invoke-SurfacePartRequest @{op='create'; spec=$spec}` 建立。输入图均为本地完整 PNG 的 `{path,sha256}`，使用绝对路径与已核对的小写 SHA-256。生成的作者文件会内嵌输入，不需要从旧目录取图。首版用活动 UV、单周期和同尺寸蒙版，平面位移和旋转已烘入输入。禁止在请求里加脚本、任意输出位置或重算命令。

- `spec` 包含固定非负种子 `seed`、`recipe` 与按从下到上排列的 `layers`。普通 `recipe` 用完整 `surface.tile.v1` 的 `maps` 模式，显式给出名称、物理周期 `size_m`、`resolution=[宽,高]`、`params` 和图。去掉 `preview/studio/engines` 等接收选项。特殊投射、未完成的分频不能直接使用。
- 每层有稳定小写 `id`、显示名 `label`、`kind`、`mask`。遮罩为单通道 8 位，255 选中，0 保护。金线、混边、裂纹、邻砖先锁定。只支持已确认的二值范围。半透明边缘由制作者另做覆盖率合成并校对。
- `tint` 另给 `gain=[1,1,1]`，仅改可见底色。普通 `cover` 另给 `enabled` 与 `maps`，替换底色、粗糙度、金属度或两项涂层信号。被后续启用层挡住的通道扣除相应区域。`switch` 只适合单组已解算的对应图，关闭态作底，开启态提供包含高度和完整法线的联动通道。对照先证明两态在允许区外一致。
- 规则网格可加 `grid={rows,columns,shift_px,cells}`。每个单元保留 `id,row,col,mould,quarter`。按 PNG 零基行列指定相位，U 向右、V 向上，向左半砖可为 `[-340,0]`。四分之一圈数仅记录已实施方向。散布可加 `placements`，逐项记录 `id,uv,radius_m`。旧摆放先冻结，不能只保留种子。
- 潮湿铜板用 `surface.tile.substrate.v1`，仅提供 `schema,name,size_m,resolution,params,height,maps`。高度为 `{scale_m,zero}`。底层与每个 `cover` 都提供原始 sRGB 底色、线性灰度粗糙度、金属度和灰度 16 位高度，保留壳下原有蚀坑。在 `spec` 加 `wet={film_m,radius_px,sigma_px}`。该方法只近似局部水膜外观，最多 8,388,608 个像素。体积守恒、整件径流、重排和整图自动拉伸不在适用范围。

## 出图

原版、改版与复原版各自走[完整接收](finish-and-receive.md)，在相同光向下比单材质与完整图重建，再换光找起伏残影。记录预定位置、颜色方向、保护区变化数、恢复和重做结果。用[审看简报](../assets/tile-brief.json)留证。作者文件只给继续编辑的人。下游拿 `material.blend` 和完整图，不需要新增插件或作者文件。
