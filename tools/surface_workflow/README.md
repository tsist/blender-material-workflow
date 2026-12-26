# Surface Workflow 0.10.0 · 源码使用说明

Windows x64，Blender 5.3.0 构建 `02f0899d78e3`。公共入口为 `blenderctl.ps1 surface`。本地工作副本可逐槽或批量制作和续编。v1 请求保留固定喷漆钢材质，v2 请求支持图层组合、按网格生成握持抛光、固定与升级参数、普通图层局部修订。原生节点可脱离插件渲染，编辑记录通过材质直接引用的 JSON Text 随行。

## 公共命令

- [分件改款](tiling/author/README.md)使用 `tile-author` 创建、检查、预演并生成新版本。构建后从仓库根目录运行 `python -B scripts/example_author.py --exercise`，检查左右边缘同时变化、保护区和复原后的完整贴图。

- [遮罩笔迹](strokes/README.md)使用 `strokes` 局部增减、撤销与重放。

- [普通配方和版本对照](recipes/README.md)使用 `recipe` 批量组织图层、独立存取材质，使用 `revision-check` 比较两版公开贴图的槽位、角色及禁改范围。
- [程序化与混合路线](procedural/README.md)使用 `procedural` 预演、创建、修正、换件和重算。具名 UV 可混用普通图片层。
- [图层](layers/README.md)支持三路绒光和独立原生接线，多槽贴图交换可显式保留受支持的高度与凹凸前切线法线。

用 `./blenderctl.ps1 discover --product surface --actions --limit 100` 查询当前公共动作。独立仓库包含 Surface 专用入口。UV 由专门插件负责。材质工序读取上游明确给出的现有坐标，不切换活动层或渲染层，纯程序路线允许无 UV，标准图交付需要上游提供合格坐标。未接入外部生图模型。

- [多槽标准贴图交换](exchange/ASSEMBLY.md)使用 `assembly-export` 和 `assembly-receive`。保留原分件、面、平滑和已有 UV。按回执区分整件与局部。接收方仅需白模副本、贴图、公开清单与可信摘要。
- [整件审看](inspection/README.md)使用 `inspection`。按清单拍摄单件、批次或复用候选，核验来源、镜头和逐图意见。使用 [pair](inspection/PAIR.md) 同机位对照原生与接收版。见[验证范围](../../docs/VERIFICATION.md)。

- [批量初建或修订](batch/README.md)使用 `batch-plan`、`batch`、`batch-status`、`batch-recover`。一批只用一种操作。初建针对空槽，修订针对已有的普通私有 DATA 槽。独立重开后按件返回回执，批次不签收。
- [跨工程取用](reuse/README.md)使用 `reuse` 将已核验的普通图层放到另一网格的空槽，保留后续编辑能力。图层既可只用常量，也可带已打包的 PNG。需另存来源回执。
- [已打包工程续编](studio/README.md)复用 `run` 和 `edit.op=retouch`，每次修改一个私有 DATA 槽的一张图、一层强度或启用状态。握持实例沿用 `revise`。升级实现后请用新请求号，旧登记不能跨版本恢复。
- [物理材质输入](layers/README.md)支持不透明度、透射、折射率、涂层权重和涂层粗糙度。折射率图必须声明 `ior_x3_plus_1`，逐层还原后混合。多槽交换限不透明材质，可选涂层权重、涂层粗糙度和折射率。

- [换件与中断恢复](transfer/README.md)使用 `transfer`、`transfer-status`、`transfer-recover`。首次使用需另外[离线构建重绑程序](rebind/README.md)。只有父请求独立复验通过才返回最终候选，不签收中间材质。实现摘要变化后另起新请求，不能直接恢复旧登记。
- [本地独立材质](portable/README.md)使用 `portable`、`portable-check`。首次使用需另行构建预览编码器。当前限定[双库](catalog/README.md)中两类已验证来源。单材质副本与接收工作工程分别管理，限制发布和分发。
- [组合图层](studio/README.md)可给无槽网格创建首槽，在受检静态单槽目标上保留细分曲面或继承原材质的倒角。支持 8 位和 16 位基础色、切线法线及数据 PNG。
- [标准贴图交换](exchange/README.md)使用 `export` 和 `rebuild`，仍限已验证的单槽平面等输入。

## 新版组合工序

从[组合与升级用法](studio/README.md)开始。两个版本共用预演、请求登记、写候选、独立冷开、观察和签收。以下为首版的最小复跑例子。跨代码更新时先读后面的版本说明。

## 从头跑一次

在[独立仓库根目录](../../README.zh-CN.md)准备 Rust MSVC、Blender 和 Python，按实际位置设置 $env:SURFACE_BLENDER。用 PowerShell 7 运行以下命令。已经构建过可跳过首条。

```powershell
# 从仓库根目录执行
& .\build.ps1 -Test
$ctl = (Resolve-Path .\blenderctl.ps1).Path
$jobs = Join-Path $PWD ("runtime\audit\surface-" + [guid]::NewGuid().ToString("N"))
$inputRoot = Join-Path $jobs "sample"
python -B .\tools\surface_workflow\tests\receiver\fixture.py --out $inputRoot --size 64
$source = Join-Path $inputRoot 'fixture.blend'
$sha = (Get-FileHash -LiteralPath $source).Hash.ToLowerInvariant()
$common = @('--jobs-dir', $jobs, '--timeout', '180', 'surface')
& $ctl @common describe
& $ctl @common inspect $source --object Case_A --slot 0 --expected-sha256 $sha
$request = Join-Path $jobs 'build.json'
@{
    schema = 'surface.request.v1'
    branch = 'sample'
    generation = 0
    source = $source
    expected_sha256 = $sha
    object = 'Case_A'
    slot = 0
    expected_material = $null
    edit = @{op='build'; intake=(Join-Path $inputRoot 'intake.json'); name='Surface A'; strength=0.75}
} | ConvertTo-Json -Depth 8 | Set-Content -Encoding utf8 -LiteralPath $request
$plan = & $ctl @common plan --request $request | ConvertFrom-Json
if (!$plan.ok) { throw $plan.error.message }
$build = & $ctl @common run --plan $plan.data.plan --expected-sha256 $plan.data.plan_sha256 --request-id a | ConvertFrom-Json
if (!$build.ok -or $build.data.phase -ne 'verified') { throw 'Check run or lookup' }
$build.data.receipt
$view = & $ctl @common observe --request-id a | ConvertFrom-Json
if (!$view.ok) { throw $view.error.message }
$view.data.images
```

此处看三角度、粗糙度和抛光权重。核实视觉结果和影响范围后，将 `$view.data.review` 另存为 JSON，填写 `decision` 为 `accept` 以及非空 `notes`。只接受该请求自身的审看目录、回执和未变的图片。工具核对图像来源和可解码性，审美判断由 Agent 或审看者负责。

```powershell
& $ctl @common accept --request-id a --expected-sha256 $build.data.receipt_sha256 --review $reviewFile
& $ctl @common lookup --request-id a
```

`$reviewFile` 指向填好的审看记录。签收只推进 `$jobs/surface/heads` 的工作分支。下一次编辑把 `source`、`expected_sha256`、`generation` 设为 `head` 中的 `candidate`、`sha256`、`generation`。严禁在候选上另存覆盖。原生手改另存后，使用新分支从世代 0 读回。快速调用可用 `run --request FILE --request-id TOKEN`，内含预演、写候选及独立复验。同步模式下超时值按各子进程计算，未接入公共异步队列。

## v1 编辑边界

每个请求携带如上的通用字段。分支名限小写字母、数字、下划线、连字符，共 1 到 64 个字符。请求号在同一作业根内唯一，另须以字母或数字开头。工程和清单使用本机绝对路径，材料名和对象名按 Blender 名称精确匹配。

| edit 示例 | 目标槽和语义 |
|---|---|
| `{"op":"build","name":"Surface A","intake":"C:/SurfaceDemo/intake.json","strength":0.75}` | 有面使用的空槽，expected_material 为 null。清单见[示例](tests/receiver/intake-template.json)，文件在清单相邻的 A 目录 |
| `{"op":"clone","source_object":"Case_A","source_slot":0,"name":"Surface B"}` | 空槽，按现有实例深复制可写依赖。只复制本次读取的版本，没有母版更新关联 |
| `{"op":"set_strength","strength":0}` | 具名材质。零表示有效覆盖 |
| `{"op":"adopt","strength":0.25}` | inspect 报告的原生公开值与记录不同，核对实际值后接纳。未知结构改动阻止写入 |
| `{"op":"patch_mask","points":[{"x":3,"y":4,"value":1}]}` | 具名材质，1 到 4096 个唯一像素，左下原点，8 位 gM，修改 RGB 并保留 Alpha。冷开核整张 RGBA |

贴图为单块 1001、同尺寸、非交错 8 位 PNG，pH 用 16 位，单边不超过 4096，每文件不超过 64 MiB。实跑覆盖 64² 和 2048² 两种合成输入。固定切线 +Y、UV、单次凹凸和 AO 单独输出，深度图保持未绑定。完整节点说明见[宿主适配层](host/API_USAGE.md)。现阶段只接收自包含的本地工程与可独立修改的目标。对跨场景复用、未知引用、活动修改器、视图层材质覆盖等保守拒绝。尚未覆盖普通生产工程里的所有外部资源类型，使用前需另核依赖。

## 中断与复验

1. `lookup --request-id TOKEN` 读取状态。重复 run 只回读同一意图，异意图冲突。要检查实际候选用 `verify --request-id TOKEN`。查看响应中的 phase 和 receipt，命令本身成功不表示签收。
2. 对 planning、registered、written、failed，用 `recover --request-id TOKEN --expected-sha256 STATE_SHA --action verify` 复验已存在的完整写回执。STATE_SHA 取自最新 lookup 的 state_sha256。
3. 明确没有完整写回执、原进程已退出且输入未变时，用相同恢复命令及 `--action retry` 重新预演。保留原尝试，撤销旧写入许可。活动进程持有文件锁时拒绝恢复。输入、分支或执行代码改变时重新立项。请保留完整 jobs 目录及其来源，工具不会清理候选。
4. 运行实现和原生二进制摘要会随计划绑定。当前版本没有跨代码升级的登记迁移机制。升级前保留原实现和工作文件，升级后用新请求检查另存副本。不能直接重放旧登记。

## 源码与试验

- [Rust](native/src/main.rs) 负责输入语义、图像解码、请求身份、预期遮罩、冷验对比和审看图校验。一次调用一个受限 JSON 请求。可执行文件在 `native/target/release/surface-core.exe`。
- [CLI 调度](api.py) 与[进程管理](jobs.py) 负责登记、文件锁、独立进程、回执和工作版。[Blender 适配](worker.py) 执行原生操作。[观测](observation.py) 在临时场景中渲染。
- Blender 扩展 ZIP 提供[内置库、材质调节与导出](tiling/README.md)及只读命令 `surface_audit`。完整制作需要本地项目 CLI、Rust 可执行文件和宿主源码。无需把扩展安装进个人配置。
- [无插件接收](tests/receiver/README.md) · [三次取用](tests/placement/README.md) · [性能对照](tests/bench/README.md)。用 `python -B tools/surface_workflow/tests/inputs.py --fixture DIR --out NEW` 和 `tests/recovery.py` 同参数复验异常和中断。DIR 为 64² 试件目录，NEW 为各自全新的绝对目录。中断测试只退出自行发起的试验子进程。断源接续后用 `tests/receiver/reopen.py --receipt RUN_JSON --out NEW` 验证原试件六个指定采样点，手改时保留这六点。
