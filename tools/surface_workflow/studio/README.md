# 用 CLI 组合图层、制作握持遮罩和升级母版

> 本文保留研发时的接口与示例。独立发行版请先按[根目录说明](../../../README.zh-CN.md)构建。历史审计目录、试件和内部构建脚本依赖各自工作区。命令中的工程、回执与请求路径需替换为本次真实输入。

Surface Workflow 0.10.0，Windows Blender 5.3.0 `02f0899d78e3`。开发和验收使用项目专用 Rust 构建、PowerShell 7 和本地工作副本。[上级说明](../README.md)列有构建、恢复和 v1 请求。扩展 ZIP 提供材质库、调节、导出与宿主检查。多个槽同时改动可使用[批量修订](../batch/README.md)。跨工程取用普通图层使用[独立取用](../reuse/README.md)。

## 选择请求

| 制作目的 | 输入 | 结果 |
|---|---|---|
| 将现成图像、常量和程序层组合 | 十图样例 | `compose` 生成原生节点，保留未绑定图像。无握持预设时省略 `grip`、`target_roughness`、`modes` |
| 按网格的接触面和禁区控制抛光 | 基础材质加握持 或 五层混合 | 在已有图层之上添加握持层，仅混合粗糙度 |
| 局部固定强度并接收新版参数 | 升级 和 解除固定 | `revise` 从一个已有握持实例生成新候选，原工程和原始信号保留 |
| 修改已打包的普通图层 | 换图、强度、关闭层 | `retouch` 从当前工程取出原图，每次只改一个明确指定的值 |

样例指向本机审计试件。换对象前由 Agent 确定接触范围、保护部位、目标观感和贴图来源，核对对象、面属性和 UV。工艺选择由 Agent 决定，插件不会根据图片猜测通道或抓握位置。

### 接收没有材质槽的上游工程

UV 插件负责制作和维护 UV。Surface 只读取上游提供的具名坐标。缺失时退回上游处理，不切换活动层或渲染层。使用 `surface inspect` 指定对象和槽 0，返回 `slot_exists=false` 表示尚未建槽。仅普通 `compose`（不带 `grip`）可在没有材质槽的私有网格上创建 DATA 首槽。请求中使用 `slot=0` 与 `expected_material=null`，`plan` 只报告将采用的链接方式，`run` 写入新候选。

带启用修改器的目标仅支持静态单 DATA 槽，所有面都须指向 0。允许视口和渲染同档的细分曲面或沿用原面材质的倒角。预演、写入和冷开都会核对求值后的面归属、网格与指定 UV。实例化器、共享网格、带动画的修改器栈和不支持的修改器会被拒绝。握持、重绑和标准贴图交换沿用各自原有要求。

原网格和原始 UV 始终精确比对。仅对符合条件、继承面材质的单个静态倒角，若求值 UV 全在 0–1 范围且不超过 512 KiB，允许同一分量相对首次记录最多相邻一个 float32 值且绝对差不超过 2⁻²⁴。预演、写入和后续复验沿用同一参考，不能逐轮漂移。其他情况继续精确比对。此检查不修改任何坐标。

### 从独立工程续编普通图层

先运行 `surface inspect FILE --expected-sha256 SHA --object NAME --slot INDEX`。使用新作业目录或新分支，取当前副本摘要填入请求的 `expected_sha256`，取 `data.target.material` 填入 `expected_material`。检查 `data.target.surface.issues` 和 `changes`，发现异常或手改先停下核对。将同处的 `instance_id` 和 `author_sha256` 填到 `edit.expected_instance` 与 `edit.expected_record`，指定新材质名并且只提交一项 `edit.change`。

- `{"op":"strength","layer":"paint","value":0.25}` 调整启用中的 over 或 roughness 层。强度范围 0–1。
- `{"op":"enabled","layer":"paint","value":false}` 关闭指定层，保留层参数。
- `{"op":"replace_image","image":"roughness","expected_sha256":"旧图摘要","path":"新图绝对路径","sha256":"新图摘要"}` 按图像 ID 换图。旧图摘要来自 `images[ID].sha256`，所有使用该 ID 的通道一起变更。图像尺寸、位深、色彩空间和路由须保持一致。

只接受已有几何记录、完整打包、无握持和受限来源标记的私有单用户 DATA 槽。使用 `surface run --request FILE --request-id TOKEN` 写入新候选。续编可脱离更早的图片目录和作业目录，换图需提供本次新图。下次编辑前重新读取新候选的身份和摘要。恢复同一笔未完成的作业仍需要本次登记和输入。

## 从试件新建一个候选

在项目根目录运行。用新的作业目录隔离分支和签收记录。命令引用本机试件，保留原始目录不动。

```powershell
# 从仓库根目录执行
$ctl = (Resolve-Path .\blenderctl.ps1).Path
$jobs = Join-Path $PWD ("runtime\audit\surface-v2-" + [guid]::NewGuid().ToString('N'))
$common = @('--jobs-dir', $jobs, '--timeout', '240', 'surface')
$demo = Join-Path $PWD 'runtime\audit\material-b2-integration-20261217\release02'
$request = Join-Path $demo 'compose.request.json'
$inputSpec = Get-Content -Raw -LiteralPath $request | ConvertFrom-Json
& $ctl @common inspect $inputSpec.source --object $inputSpec.object --slot 0 --expected-sha256 $inputSpec.expected_sha256
if ($LASTEXITCODE) { throw 'inspect failed' }
$plan = & $ctl @common plan --request $request | ConvertFrom-Json
if (!$plan.ok) { throw $plan.error.message }
$build = & $ctl @common run --plan $plan.data.plan --expected-sha256 $plan.data.plan_sha256 --request-id coat | ConvertFrom-Json
if (!$build.ok -or $build.data.phase -ne 'verified') { throw 'Inspect the request with lookup' }
$build.data.receipt.candidate
$build.data.receipt.report.family
$view = & $ctl @common observe --request-id coat | ConvertFrom-Json
if (!$view.ok) { throw $view.error.message }
$view.data.images | Select-Object path, sha256
```

先看正面、左右斜视、粗糙度和权重五张图。样例的提手应有局部抛光、保护带保持底材，面板不应被抛光。检查通过后按[工作版签收方法](../README.md)保存本次 `$view.data.review`，填写实际意见和决定。示例请求号改为 `coat`。只有登记过的观察记录、五张原图和本次回执摘要匹配时才可签收。签收只推进本地工作分支。观察图和自动核验均不替代作品的美术审看。

## 接续与升级

- 每份请求使用 `surface.request.v2`。新分支 `generation=0`。已有分支必须使用最新 `lookup` 返回的 `head.candidate`、`head.sha256` 和 `head.generation`，分别填到 `source`、`expected_sha256`、`generation`。对象名按实际名称填写，槽位从 0 开始。
- 初建要求目标槽有面使用且为空，`expected_material=null`。传入原始 [layers.prepare](../layers/README.md) 对象和本地 PNG 路径。握持预设沿用同一 UV 和[网格上的属性](../grip/README.md)，不接收 `exports`、`coverage_png`、`instance`、`prior` 或 `rebind`。最终权重已含强度，无需再乘强度。接触面和禁区还在着色节点上做一次二值范围检查。
- `modes.material` 与 `modes.mask` 各自默认为 `independent`。需要接收该侧母版后续变更时，在初建时显式选 `linked`。没有自动联网和热更新。当前公共入口只接入[母版模块](../lineage/README.md)的三个值。材质侧 `roughness` 是抛光目标值，遮罩侧 `strength` 是强度，均在 0 到 1 之间。遮罩侧 `falloff` 为 0 到 20 毫米。
- 升级请求指定当前材质 `expected_material`、新名称 `edit.name` 和上次 `receipt.report.family.record_sha256` 作为 `edit.expected_record`。每侧升级的 `revision` 须递增。局部 `pin` 带来源和数值，0 仍是有效固定值。用 `release` 回到继承值。同字段冲突、独立实例收到升级、工程偏移和缺失输入都会阻止写入。查明原因后用新请求号再做。
- 下面从刚才的候选另开试验分支。使用本次回执替换样例引用，保留原分支。若延续已签收分支，按上面的规则更新世代。

```powershell
$next = Get-Content -Raw -LiteralPath (Join-Path $demo 'upgrade.request.json') | ConvertFrom-Json
$next.source = $build.data.receipt.candidate
$next.expected_sha256 = $build.data.receipt.candidate_sha256
$next.edit.expected_record = $build.data.receipt.report.family.record_sha256
$file = Join-Path $jobs 'upgrade.request.json'
$next | ConvertTo-Json -Depth 50 | Out-File -LiteralPath $file -Encoding utf8NoBOM -NoClobber
$upgrade = & $ctl @common run --request $file --request-id upgrade | ConvertFrom-Json
if (!$upgrade.ok -or $upgrade.data.phase -ne 'verified') { throw 'Check upgrade with lookup' }
$upgrade.data.receipt.report.family
```

预期两侧修订号均为 2，强度固定在 0，目标粗糙度 0.1，衰减 5 毫米。解除固定时再取此次升级生成的候选、摘要和作者记录，按解除固定样例提交。

## 复跑与限制

```powershell
$out = Join-Path $PWD ("runtime\audit\surface-proof-" + [guid]::NewGuid().ToString('N'))
python -B .\tools\surface_workflow\tests\integration\proof.py --out $out --large
```

[集成试验](../tests/integration/proof.py)依赖本机保留的三组输入目录 `material-b-receiver-20261217/input64`、`material-b2-layers-20261217/release01` 和 `material-b2-grip-20261217/trial03`。脚本生成新候选和诊断图，未自动签收。已有 v1 工程可用新版读取，旧计划和登记绑定旧实现，换版本后应另开请求。保留旧实现、回执和工作副本用于追溯。复杂 UV、自动重投、任意图层冲突合并及正式库发布仍需独立验证。详见本轮验收。
