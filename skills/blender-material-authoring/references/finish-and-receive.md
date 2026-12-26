# 可调材质、实际导出与独立取用

以下步骤适用于 Surface 0.10.0 的原生倍率调节、完整贴图导出与接收。已有节点、投射或手工贴图先按[单周期烘焙](tile-baking.md)得到可用周期。阶段性检查选[判断与反证](material-evidence.md)里的相关对照。针对指定物体的多槽材质继续用整件流程。

新版后台有[分件改款](tile-author.md)时，分别将原版、改版和复原版的完整 `manifest` 与对应 `manifest_sha256` 交给下方流程。每次输出一套包。先核对预定状态的摘要，不能拿错版的文件现算一个摘要当依据。每个包内部的单项试改另算。接收只给单材质，另测只给完整周期图。对于灯光、双法线和物理尺寸，逐状态对照原生与重建画面。

隔离取用走 `surface tile-retrieve`，在原有 `source` 和 `expected_sha256` 外成对传入独立包的绝对目录 `candidate_root` 与该目录下 `index.json` 的 `index_sha256`。使用独立物理副本，工作目录与包分开。查找或取用不匹配即停。旧请求仍查默认库。候选验证不代表已正式入库。

## 只收到一套图

优先读同目录的 `USAGE.md`，核对所列清单摘要和可信交接记录。旧包没有说明时，核对物理尺寸、倍率是否已写入、接入的法线路径和以下采样条件。底色用 sRGB，其余 Non-Color，活动渲染 UV 经默认 Mapping 接图像纹理，双轴 Repeat、Linear。原理化 BSDF 保留未指定的默认值，未要求涂层法线时该插口留空。只有置换和独立微高度关闭 GPU 半精度。已经导出的倍率不再乘第二次。

在空白接收工程逐张载入 PNG，设置色彩空间后将实际接线的原图打包到工作副本，使用 `image.pack()` 并核对 `hashlib.sha256(image.packed_file.data).hexdigest()`。单独测试外链图，按交付场景决定是否也接受外链。在 Windows Blender 5.3.0 的 Cycles 换光试验里，镶板直接外链时局部曾偏差 70 个显示色阶，原图打包后降至 1。即使 PNG 字节和颜色空间一致，也不要省略同机位的画面对照。未验证的引擎或版本单独测试。

## 从单周期到原生可编辑资产

`tile-finish` 接收清单中的 `recipe.mode = maps`，每张图与清单同目录，文件名为通道名加 `.png`。用只有活动 UV 的版本。输入不能带 `mapping`、`tangent`、`end_projection`，有特殊适配时先另做直铺版。保留物理尺寸、分频、色彩空间和必要常量。不要把原始请求或 `surface.finish.delta.v1` 当作完整清单。

从配套仓库根目录运行 PowerShell 7。`$manifest` 是已核对的输入清单路径，`$known` 是从可信交接记录取得的对应文件摘要，`$jobs` 是独立作业目录。示例用粗糙度，不适合纯黑图或完全截断的区域。按实际活动通道同步修改 `labels` 和 `edit`。预览大小和采样按用途设定，模板用于小样。

```powershell
$ctl = (Resolve-Path './blenderctl.ps1').Path
$sk = (Resolve-Path 'skills/blender-material-authoring').Path
& $ctl discover --product surface --actions --limit 100
& $ctl surface tile-finish --help
$inputFile = (Resolve-Path -LiteralPath $manifest).Path
$hash = (Get-FileHash -LiteralPath $inputFile -Algorithm SHA256).Hash.ToLowerInvariant()
if ($hash -ne $known) { throw '输入版本与交接不符' }
$spec = Get-Content -LiteralPath "$sk/assets/tile-finish.json" -Raw -Encoding utf8 | ConvertFrom-Json
$spec.manifest = $inputFile
$spec.expected_sha256 = $hash
$run = New-Item -ItemType Directory -Path (Join-Path $jobs ([guid]::NewGuid().ToString('N')))
$req = Join-Path $run.FullName 'finish.json'
$spec | ConvertTo-Json -Depth 16 | Set-Content -LiteralPath $req -Encoding utf8
$key = (Get-FileHash -LiteralPath $req -Algorithm SHA256).Hash.ToLowerInvariant()
$raw = & $ctl --jobs-dir $run.FullName --timeout 1800 surface tile-finish --request $req --expected-sha256 $key
if ($LASTEXITCODE -ne 0) { throw '检查本次 finish 输出' }
$reply = $raw | ConvertFrom-Json
if (!$reply.ok) { throw $reply.error.message }
$raw | Set-Content -LiteralPath (Join-Path $run.FullName 'result.json') -Encoding utf8
$job = $reply.data.job
$pin = (Get-FileHash -LiteralPath "$job/receipt.json" -Algorithm SHA256).Hash.ToLowerInvariant()
$pin | Set-Content -LiteralPath (Join-Path $run.FullName 'receipt.sha256') -Encoding ascii
python -B "$sk/scripts/check_finish.py" $job --receipt-sha256 $pin
if ($LASTEXITCODE -ne 0) { throw '先核对作业、配方和回执' }
```

将初次摘要另外留在可靠记录中。后续复验用留存的值，不能现场重新计算未知文件并称其版本可信。[只读检查脚本](../scripts/check_finish.py)针对原始完整作业目录，核对阶段、库、默认图、改图、倍率复原记录及两端图像文件与对应关系。默认要求两引擎，按委托单引擎时传 `--engine CYCLES` 或 `--engine BLENDER_EEVEE`。不运行 Blender、不判断画质、不证明源版保真或外部接收。命令回执 `accepted=false` 保留给人工判断。快测 `quick` 缺少必要视角。

## 检查三个不同的输出

- `package/material.blend` 和 `package/textures/` 是**默认版**。检查内嵌预览、各图原始字节、图像色彩空间、节点说明和材质标记。另一进程仅用默认图重建，按 `native` 和 `maps` 下的同引擎同视图对照。
- `native/edit/` 是**单项改动试样**。清单仍列全部图，但本目录只写变化图。调节量先选一项有效信号，例如拉丝粗糙度、清漆粗糙度、湿膜权重或透射。核对原图与改图的高光、孔位和遮罩边界。对受支持的线性标量，可逐像素复算 `clip(x × gain, 0, 1)`。先解原始位深，注意插槽是单精度，16 位灰度输出有量化。核对其余通道的摘要和复原结果。图像摘要变化仍可能是重新编码，需另验像素与实图。
- 要交付**改款全套**，取独立副本，取消同版复用。3D 视图按 N → Surface → 内置材质库，在活动材质下改倍率，选择“导出当前平铺贴图”。核对新目录中的 `surface.finish.maps.v1`、实际 PNG 与改动清单。以新清单另做默认倍率 1 的独立接收，与改款实图比较。不要把倍率乘两次。没有插件时可直接编辑节点，仍须用适合改动的方式重导。

面板可调范围 0–8，结果截断到 0–1。只在相应标量已接线时调节，1 恢复原信号，0 清零。纯黑金属度乘任何数仍为非金属。受控底图可换同分辨率已打包的 8 或 16 位非彩色灰度 PNG。先确认没有共用副本被连带更改。更换图后把倍率调回 1 只能恢复新底图，恢复旧版要换回原图。额外连线、未保存像素、驱动和动画要另行烘焙。合成进多路图的实体附着层需要重建底材及关联通道，单个倍率开关不足以证明可移除。

### 单独接收面板改款

先比对面板和 CLI 的实际倍率及图像版本。CLI 试改 1.5 倍、面板改为 0.5 倍时，两者即使都通过技术复核也不能合用。复制面板完整导出目录到新位置，令 `$full` 指向其中的清单，`$fullHash` 取自可信交接记录，`$run`、`$sk`、`$ctl` 沿用上例。下面从 PNG 生成接收请求。`saved` 保留配方，已写进图的倍率不再乘一遍。

```powershell
$dst = Join-Path $run.FullName 'edited-receiver.json'
python -B "$sk/scripts/tile_variant.py" $full $dst --expected-sha256 $fullHash --profile saved --both --proof --preview 512 --samples 16
if ($LASTEXITCODE -ne 0) { throw '需要完整导出目录和匹配的摘要' }
$stamp = (Get-FileHash -LiteralPath $dst -Algorithm SHA256).Hash.ToLowerInvariant()
$raw = & $ctl --jobs-dir $run.FullName --timeout 1800 surface tile-bake --request $dst --expected-sha256 $stamp --rebuild-check
if ($LASTEXITCODE -ne 0) { throw '检查改款接收' }
$received = $raw | ConvertFrom-Json
if (!$received.ok) { throw $received.error.message }
$received.data.comparison.views | Sort-Object max_rgb8 -Descending | Select-Object -First 5
```

`tile_variant.py` 接受原始 `surface.tile.package.v1` 和面板完整 `surface.finish.maps.v1`，拒绝增量清单。它核对图像与真实位深。`tile-bake` 的比较是这套改图自身的复建，仍需以相同光照、坐标与画幅对照实际改款的原生材质。若要重新提供调节控件，将完整清单作为新的 `tile-finish` 输入，先用默认倍率接收，另选一次试改。基础版与改款的原生材质和手册分开保留。

## 外部接收时交给对方什么

按委托选择目标端。交每轴周期、主图与微图的重复次数、文件名、色彩管理、取色分量、常量、方向与零位、位移量程、细分和互斥接法。每项标明对应文件或不适用的理由。使用干净进程，不读作者材质、预览球或现成转换场景。记录实际读取的图、接线、渲染器版本、警告、实图和未用原因。使用命令逐节点连接时按实记录，不能写作手动鼠标拖线。

### Maya / Arnold 的接线起点

新建单周期平板，工作单位为厘米时尺寸为米制周期乘 100。主图共享一套 `place2dTexture`，连接 UV 及滤宽，U/V 双向重复。微图另接约定倍数。使用 `aiStandardSurface`，核对实际版本的插槽名称。下表为这一接法的起点，不同材料按配方取舍。

| 输入 | 读法和连接 |
| --- | --- |
| base_color | sRGB 颜色 → baseColor。仅在配方指定共色时接 transmissionColor 或 subsurfaceColor |
| roughness、metallic | Raw 标量 R → specularRoughness、metalness。另设 IOR，避免把光泽图当粗糙度 |
| anisotropy | Raw → specularAnisotropy。核对切线基底和旋转单位，用转向实图校准，不能把所有目标端的方向值直接照抄 |
| coat_weight、coat_roughness | Raw → coat、coatRoughness，按配方填 coatIOR 与独立涂层法线 |
| transmission、subsurface | Raw → transmission、subsurface。记录半径、散射尺度、透射色与厚度假设，米转厘米时只换长度量 |
| displacement | Raw R → 减零位 → 乘 `scale_m × 100` → displacementShader → 着色组位移输入。检查细分和包围范围 |
| detail_normal 或 normal | Raw RGB → aiNormalMap → normalCamera。确认切线 +Y。开位移用残差，关闭位移换完整法线，有独立涂层时同样切换到 coatNormal |
| microheight | 按配方使用独立重复、深度和调制，aiNormalMap 先入 aiBump2d.normal，再接法线目标。避免把同一高度算两遍 |
| AO、全频高度、遮罩 | 记录是否只作辅助、派生或备用。没有明确约定不把遮蔽乘进底色 |

回读线性 EXR 是否可解码、有限、有细节，记录显示变换。比较同一幅面下的材种、工艺、起伏和高光方向。灯光、采样、单位、降噪与显示变换不同的两端不要承诺像素一致。外部端未实测就写未测。

## 取用与放行

先判用途，再按项目授权选位置。通用款可进插件内容库，少用或风格化款可进现有分类资产库。保存独立版本、预览、手册、贴图和许可记录。插件代码包、材质内容包、工程交付与公开分发分别核实。

- `tile-direction` 与 `tile-retrieve` 的请求只含 `source` 和 `expected_sha256`，对应实际 .blend 绝对路径与文件摘要。命令外层仍校验请求文件摘要。前者按 240 × 120 mm、原向映射、活动 UV 切线和各向异性控件等条件校验，不识别真实材种。合成彩釉也可能跑通，仍需亲看丝纹与高光。其他规格按[平板对照](material-evidence.md)另做试验。后者要求默认内容库清单中有唯一匹配的路径和摘要。隔离验收不读取活动窗口选中的目录。在 PowerShell 运行前把 `$env:SURFACE_BUILTIN_LIBRARY` 指向含 index.json 的本地可信目录。
- 已注册资产库核对真实库根、原生标记、分类路径与版本。独立索引和父库的分类表可能分开维护。能搜索到名称不证明分类正确。使用新工程实际赋槽、保存、关闭、另起进程重开，核对内嵌字节、外链、控制项和复原。空场景的几何项目应注明不适用，缺图与错误依赖仍须拦截。
- 复核者只读检查**同一版**参考、实图、控制、重建、接收与用途。分别写通过、退回、未核实和未委托。发布后用库内文件摘要核回签收版。如内容变化，回到受影响的最早阶段，禁止拼接不同版本的证据。
