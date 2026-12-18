# Surface Exchange · 标准贴图交接

> 本文保留研发时的接口与示例。独立发行版请先按[根目录说明](../../../README.zh-CN.md)构建。历史审计目录、试件和内部构建脚本依赖各自工作区。命令中的工程、回执与请求路径需替换为本次真实输入。

在项目根目录运行。只支持 Windows Blender 5.3.0 `02f0899d78e3`，请使用 **PowerShell 7**。导出复用 v2 的 `surface.inspect`，使用随项目安装的 Rust 及其离线缓存。接收进程使用标准图及几何清单，不加载作者图或插件。

## 公共命令

以下示例使用两库复验中的通用配方实例 C。运行时新建作业目录。清单摘要应取自已核对的导出回执。

```powershell
# 从仓库根目录执行
$ctl = (Resolve-Path .\blenderctl.ps1).Path
$jobs = Join-Path $PWD ('runtime\audit\exchange-' + [guid]::NewGuid().ToString('N'))
$common = @('--jobs-dir', $jobs, '--timeout', '240', 'surface')
$proof = Get-Content -Raw .\runtime\audit\material-b3-catalog-20261217\release030\readback.json | ConvertFrom-Json
$source = $proof.receipts.bundle.final
$x = & $ctl @common export --file $source.file --expected-sha256 $source.sha256 --object C --uv FinishUV --resolution 512 --diagnostics | ConvertFrom-Json
if (!$x.ok) { throw $x.error.message }
$x.data.warnings
$r = & $ctl @common rebuild --manifest $x.data.manifest --expected-sha256 $x.data.manifest_sha256 | ConvertFrom-Json
if (!$r.ok) { throw $r.error.message }
$r.data.blend
```

工程和同目录 PNG 一起保留。两条命令的 `--render` 生成双引擎对照，`--diagnostics` 保留诊断数据。基础色、粗糙度和金属度为必需项，AO 和法线按真实输出生成。清单记录的任何贴图都不可缺失。旧清单仍要求 AO。

若贴图需要严格保留接触面和保护面之间的硬边，两条命令都加 `--require-face-boundaries`。带面属性保护的作者图或不含该声明的旧清单会被拒绝，须使用原生工程。常规展平返回的 `FACE_GATE_FLATTENED_LINEAR_FILTER` 表示线性过滤可能使邻面值渗入边界，`LEGACY_FACE_GATE_UNKNOWN` 表示旧清单缺少相关声明。平均误差小仍需看局部。严格选项只针对面属性约束。

公共导出使用固定路径 `exchange/target/release/surface-exchange.exe`。若需从源构建，在下节的 `build.ps1` 命令追加 `-StageForCli`。不同版本的既有文件不会自动覆盖。下节独立入口用于模块复验。

## 复跑

```powershell
# 从仓库根目录执行
$mod = Join-Path $PWD 'tools/surface_workflow/exchange'
$audit = Join-Path $PWD 'runtime/audit/material-b3-exchange-20261217'
$run = Join-Path $audit ("rerun-" + [guid]::NewGuid().ToString('N').Substring(0,8))
& .\blenderctl.ps1 --jobs-dir "$run/jobs" discover --product surface --actions
& "$mod/build.ps1" -Audit $run
$core = Join-Path $run 'build/target/release/surface-exchange.exe'
python -B "$mod/proof.py" --out "$run/test" --core $core --resolution 512
if ($LASTEXITCODE) { throw 'see per-step receipt and host.log' }
Get-Content -Raw "$run/test/checked.json" | ConvertFrom-Json
```

`--resolution 2048` 可在另一个空目录复跑两套 2K 试验。全套试验依赖已存在的 B2 文件、本机 Python 的 NumPy、Pillow、imageio_ffmpeg 及其本地 FFmpeg，证据图使用 Windows 微软雅黑。保存每通道 RGBA32F 中间值用于比对，单张 2K 约 64 MiB，请预留数 GiB。只编译本包，锁文件来自 B2 依赖，缓存与产物在指定审计目录下。无需联网或安装。

## 单独导出和重建

```powershell
$b2 = Join-Path $PWD 'runtime/audit/material-b2-integration-20261217'
$inputRecord = (Get-Content -Raw "$b2/release02/ten.json" | ConvertFrom-Json).data.receipt
$cmd = @('-B',"$mod/cli.py",'--jobs-dir',"$run/jobs",'--timeout','180')
$x = python @cmd export --core $core --file $inputRecord.candidate --expected-sha256 $inputRecord.candidate_sha256 --object Case_A --uv FinishUV --resolution 512 --render --diagnostics | ConvertFrom-Json
if (!$x.ok) { throw $x.error.message }
$r = python @cmd rebuild --manifest $x.data.manifest --expected-sha256 $x.data.manifest_sha256 --render --diagnostics | ConvertFrom-Json
if (!$r.ok) { throw $r.error.message }
$r.data.blend
```

换成 `hybrid/repair.json` 和 `Case_B` 可测五层候选。务必保留 `FinishUV`。两端可以在不同位置运行，复制整份版本目录，使用从导出回执获得的清单摘要。相对路径在改名和迁移后仍须维持同一层级。仅将 `data.manifest` 或 `data.blend` 指向的成功版本用于交接。`.staging` 仅供诊断。每次调用新建独立作业，不更新分支、不签收、不覆盖旧版。失败保留日志和未完成目录，重试需新作业。

## 接入

公共分派可将导出、重建两种请求交给 `surface_workflow.exchange.cli.execute(action, params, *, blender, jobs_dir, timeout=180, core=None)`，返回与现有接口风格相同的 Python 字典。原生程序路径由可信启动器传给 `core`，不采纳请求指定的可执行路径。只对导出需要此参数。上游若统一调度，仍需沿用主流程的请求号、世代、签收和恢复机制。不要把此处的本地回执当成分支签收。

- `action="export"` 需要 `file` 绝对路径、`expected_sha256`、`object`、`uv`，可传 `resolution`（正方形 64–2048，默认 512），仅允许槽 0。成功返回 `data.manifest` 与 `data.manifest_sha256`。
- `action="rebuild"` 需要绝对路径 `manifest` 和可信导出回执的 `expected_sha256`。成功返回 `data.blend`、`data.blend_sha256` 和 `data.cold`。两种动作的 `render`、`diagnostics` 为可选布尔量，默认关闭。诊断分别保留图层权重和接收端解码样本，渲染保存双光向双引擎对照及上方光重复帧。
- 检查 `ok`、`error.message`、`artifacts.folder`、`receipt.json`，并核验实际交付文件的摘要。冷开核对几何、三角划分、面角法线、显式 UV、连接、颜色空间、四个法线标记、独立依赖。对于未受信任的新清单，文件摘要本身无法证明外部作者对方向和通道的陈述。

## 文件语义

`surface.exchange.v1` 由 `manifest.json`、只含坐标和拓扑的 `geometry.json`、标准 PNG 构成。基础色为 sRGB RGB16，标量为 Non-Color 灰度 16，切线法线为 Non-Color RGB16 OpenGL +Y。AO 取自图层输出并单独交付。未绑定的深度不参与。基础色未乘 AO。十图合成法线包括一次高度扰动。接收时不再使用高度。五层样件无原始法线插口，保留几何法线。方向标记和探针坐标均以 UV 左下角为原点，PNG 字节按上行在先，16 位大端。中间值是小端 RGBA float32，首行对应底部，标量读 R。

当前边界为受检的 B2 原生栈、默认不透明 Principled、单一独占 DATA 槽、平面着色静态网格、米制、已应用旋转缩放，允许平移。只交换指定 UV。最多 8192 个三角形，仅支持单块 1001。导出侧拒绝镜像、越界、退化和有面积的 UV 重叠。三角化和面角法线依赖 Blender 版本，接收端按实际值核对。对 UV 岛间距、滤波后的边界和贴图分辨率是否足以保真仍需按作品审看。无多槽、动画、平滑自定义法线、其他着色模型或 UDIM 的生产支持。
