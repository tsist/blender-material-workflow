# 按槽交换标准贴图

> 本文保留研发时的接口与示例。独立发行版请先按[根目录说明](../../../README.zh-CN.md)构建。历史审计目录、试件和内部构建脚本依赖各自工作区。命令中的工程、回执与请求路径需替换为本次真实输入。

Windows Blender 5.3.0 `02f0899d78e3`，Surface 0.10.0。本机静态单场景、内置 OCIO、Linear Rec.709、米制、不透明、单图块 1001。使用可信来源的原白模。导出依赖[现有 Rust 交换程序](README.md)，接收程序只在独立的工厂进程里运行标准节点。

## 从项目根目录调用

下例使用已验的双槽样件。先确认请求内容和来源，再计算本地请求文件的摘要。命令行摘要固定请求文件本身，请求内的摘要分别固定工程或公开清单。收到文件时要与独立保存的可信摘要核对。

```powershell
$jobs = Join-Path $PWD ('runtime/audit/surface-exchange-' + [guid]::NewGuid().ToString('N'))
$sample = Join-Path $PWD 'runtime/audit/material-b7-integration-20261218/round01/wave'
$req = Join-Path $sample 'export.request.json'
$key = (Get-FileHash -LiteralPath $req -Algorithm SHA256).Hash.ToLowerInvariant()
$out = ./blenderctl.ps1 --jobs-dir $jobs --timeout 600 surface assembly-export --request $req --expected-sha256 $key | ConvertFrom-Json
if (-not $out.ok) { throw $out.error.message }
$out.data | Select-Object manifest,manifest_sha256,coverage
```

1. 导出请求提供作者工程 `file` 和 `expected_sha256`、白模 `white` 和 `white_sha256`、整数 `resolution`（64–2048）、`targets` 数组。每个目标给出 `object`、从 0 开始的 `slot` 和已有 `uv` 名称。接口接受 1–64 项，不重复选槽。当前导出适用私有 DATA 槽及受支持的材质和修改器。镜像、退化、真实重叠、越界、未知物性或白模变化会阻断。不要为了过检改 UV、降面或拆件。
2. 核对 `data.coverage.scope`。只有 `all_mesh_faces` 表示全覆盖，`partial` 时逐项核对 `unselected`。交接整个 `package` 中的 `manifest.json` 和原名 PNG，另给白模副本、白模摘要和 `data.manifest_sha256`。保留输出回执。作者工程和诊断文件留在作者端。
3. 以接收请求为例，把 `white` 与 `manifest` 指向接收处的绝对路径。填入上一步留存的 `white_sha256` 和 `expected_sha256`（清单摘要）。重新计算接收请求文件的摘要，用相同调用格式执行 `surface assembly-receive`。读取 `data.blend`、`blend_sha256`、`independent_reopen` 和 `coverage.domain`。成品内嵌贴图。接收仅验证收到的声明和白模能一致重建，`author_verified=false`。错误的 UV 声明若获重新背书，接收端不能推断原意。

## 干净工程接法

每槽独立的 16 位 PNG。用指定 UV 连接图像向量，线性插值、扩展边缘，原生 Principled BSDF 光照。基础色为 sRGB RGB，粗糙度和金属度为 Non-Color 灰度。三者必需。其余除绒光染色外均为 Non-Color，未声明则保留宿主默认值。

| 可选图 | 接法 |
| --- | --- |
| normal | RGB 经法线贴图节点，使用同一 UV、切线空间、OpenGL +Y、强度 1，接法向。已含高度扰动时不重复叠加 |
| ao | 单独保留，不乘基础色 |
| coat_weight、coat_roughness | 灰度分别接涂层权重和涂层粗糙度 |
| ior | 灰度乘 3 加 1 后接折射率 |
| sheen_weight | Non-Color 灰度接 Sheen Weight |
| sheen_roughness | Non-Color 灰度接 Sheen Roughness |
| sheen_tint | sRGB RGB 接 Sheen Tint，由图像节点解码到工作线性空间 |

任一绒光端口有连线或偏离工厂默认值时，导出实际三路，包括未接线的当前值。权重为零时仍保留非默认粗糙度和染色。三路都保持默认且没有接线时省略整组，原有 `surface.assembly.v1` 清单可直接接收。带绒光的清单需要支持这三项的接收程序。每张图的路径为 `t000_sheen_weight.png` 等，三位序号取清单中目标的次序，从 000 开始。灰度为线性 UNORM16，染色按 sRGB 转换后量化到 RGB16，含 sRGB 标记。禁止把染色图接为数据、使用其 Alpha 或把两张灰度图互换。

支持[受管分层](../layers/README.md)和可核查的原生绒光端口。原生贴图需打包并连接指定 UV，使用平面投影。标量可直接接等值灰度 Color，打包数据先按 RGB 分离并选择分量。颜色直接连接 sRGB 图的 Color。未知节点、非默认透射、涂层染色等未受支持物性会阻止导出。图像扁平化保留指定采样条件下的物性，不携带图层编辑历史。反复重采样可能改变数值，返修应回到作者版。旧的单槽 `surface.exchange.v1` 不接收这组新通道。

该宿主把 sRGB 16 位满码 65535 解为约 1.00002408。接收端仅在独立 Non-Color 解码确认对应原始分量为 1 时认可这一端点，并在该图回执写入 `verified_full_scale_components`。导出绒光染色时，对有满码证据的这类插值溢出恢复上界 1，记录峰值和分量数。不能用此例外提交越界参数。

应逐引擎同机位、同灯光对照原生与重建实图。白模和公开清单的可信摘要须独立留存。完全重写贴图和清单并重新背书时，接收端无法从文件自身判断原作者的意图。尚未验证跨软件和 64 项极限压力。

## 独立保留高度与凹凸前法线

默认按最终切线法线交付。对含高度斜坡的光亮表面，法线间线性插值可能多出高光，Cycles 烘焙的导数也可能与 EEVEE 不同。看到 `BUMP_FLATTENED_LINEAR_FILTER_HIGHLIGHT_RISK` 时，请在双引擎下检查高光边缘。默认模式及显式 `"height_mode":"flatten"` 均不再叠加凹凸。

需要由接收端按原高度计算凹凸时，在导出请求内逐槽指定，例如 `{"object":"Wave","slot":0,"uv":"LacquerA","height_mode":"separate"}`。其余槽可以沿用原参数。此选项仅支持已通过检查的 Layers 或 Studio 材质，组的法向输出直接来自单个标准凹凸节点。要求可追溯的独立图像法线、取自 RGB 之一的高度分量、线性采样、非颜色、无透明、浮点解码、各自为 64 至 2048 的方图。不支持混合法线、常量或程序化高度及任意手搭节点。超出范围会拒绝，避免悄悄改回扁平输出。

选择独立模式会交付原图完整网格，包括所选面以外的像素。原始两图各自的尺寸写在 `maps.normal.resolution` 和 `maps.height.resolution`，其余通道仍按目标 `resolution`。切线法线按原单位化规则编码 RGB16，标记 `stage=pre_bump`。高度用 Y16，无损保留原来 16 位单通道时的高度刻度。该可选扩展要求配套接收器。旧清单无需迁移。

手接时，在同一 UV 上将凹凸前法线经法线贴图节点接入凹凸节点的法向。高度图取红通道减 `zero`，接入凹凸节点的高度。距离使用 `metres_per_unit`，强度 1，过滤宽度 0.1，不反转。凹凸结果仅一次接入 Principled 法向。缺少高度的旧包不接第二次凹凸。请保留可信清单摘要，完整重写内容与摘要后，接收端无法独立恢复作者意图。
