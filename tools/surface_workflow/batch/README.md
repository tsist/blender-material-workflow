# 同一工程批量接图或续编

> 本文保留研发时的接口与示例。独立发行版请先按[根目录说明](../../../README.zh-CN.md)构建。历史审计目录、试件和内部构建脚本依赖各自工作区。命令中的工程、回执与请求路径需替换为本次真实输入。

每批处理同一本地工作副本的 1–64 个目标，使用同一种 [v2 操作](../studio/README.md)。每个对象和槽位组合、每个新材质名均须唯一。初建和续编不能混用。握持生成、家族修订和 UV 修改不在此入口处理。

`surface.batch.v1` 的 `source` 和 `expected_sha256` 绑定工程，`targets` 逐项填写 `object`、`slot`、`expected_material`、`edit`。命令行传入的摘要绑定请求文件本身。

- 全部初建时使用 `expected_material=null` 和 `edit.op=compose`，指定已有具名 UV。可在符合条件的无槽网格创建首槽，或写入已有的、确有面使用的空槽。
- 全部续编时，`expected_material` 填当前私有 DATA 槽材质名。使用 `edit.op=retouch`，`name` 填未使用的新名称，`expected_instance` 和 `expected_record` 分别取该槽最新回执的 `report.instance`、`author_sha256`。每件仅有一个 `change`，可分别选择 `replace_image`、`strength` 或 `enabled`。只处理带有完整打包图和可信作者记录的普通图层。旧图从工程内读，无需找回旧批次或最初的 PNG。换图须提供图像 ID、旧图摘要、新 PNG 绝对路径和新图摘要。

预演后保留原请求、输入工程和本次引用的 PNG。续编时核对预演的 `prior` 和 `change`，验证后从每项的 `report.parent` 回查其来源。任一目标预演失败都不会启动写入。整批只交付一个经过独立重开核验的候选。

已实跑六件改色、断源双件换图和花瓶双槽修订。纯常量图层无须图像。已声明的图像必须全部打包。同一批修订中不同目标的 change 可不同。对同一网格的多个槽分别核对材质身份。续编直接沿用每个槽的坐标绑定。

若多个改动必须一起通过，优先批量。若需要逐步审图或小批次追求时延，先测实际输入。控制器六件修订批量明显提速，花瓶同网格双槽初建仍是逐槽更快。

从项目根目录用 PowerShell 7 执行。下例用全新作业目录，复用本机控制器输入。

```powershell
$file = (Resolve-Path './runtime/audit/material-b5-integration-20261217/full01/controller.json').Path
$jobs = Join-Path $PWD ('runtime/audit/surface-batch-' + [guid]::NewGuid().ToString('N'))
$common = @('--jobs-dir', $jobs, '--timeout', '250', 'surface')
$rid = 'monitor-13'
$argsBatch = @('--request', $file, '--request-id', $rid, '--expected-sha256', (Get-FileHash -LiteralPath $file).Hash.ToLowerInvariant())
$p = & ./blenderctl.ps1 @common batch-plan @argsBatch | ConvertFrom-Json
if (!$p.ok -or $p.data.phase -ne 'planned') { throw 'Inspect batch status before writing' }
$p.data.targets
# 核对目标、材质、坐标名和图像数量后继续
$b = & ./blenderctl.ps1 @common batch @argsBatch | ConvertFrom-Json
if (!$b.ok -or $b.data.phase -ne 'verified') { throw 'Inspect batch status before recovery' }
$b.data.receipt.candidate
$b.data.receipt.targets
```

一次直接 `batch` 可以跑完预演、写入、独立重开。单独做过 `batch-plan` 时会沿用其登记。任何一步失败均不得交付未复验工程。成功后每个目标返回实例、作者记录摘要、配方、图像及节点结构证据。后续单槽修改可从回执取 `report.instance` 和 `author_sha256`，或对最新候选重新 `inspect`。批次的 `verified` 只表示技术核验成功，`accepted` 仍为 false。

## 中断处理

保留本次 jobs 目录、原请求和输入文件，使用同一宿主和实现。运行 `$s = & ./blenderctl.ps1 @common batch-status --request-id $rid | ConvertFrom-Json`，确认 `$s.ok` 后查看 `$s.data.phase`、`error` 和 `next_action`。

- 返回 `batch` 时沿用原请求运行。返回空值且已复验时直接读回执。
- 仅当返回 `batch-recover` 且原执行进程已退出，执行 `& ./blenderctl.ps1 @common batch-recover --request-id $rid --expected-sha256 $s.data.state_sha256`。这里传最新状态摘要。只接续已登记的阶段，不接纳迟到的未登记文件。
- 相同请求号重放不会重新写入。已失败的重放仍报告失败。输入、程序或登记证据变动时，先查清原因，再用独立目录重新发起。不要从磁盘搜索未登记候选继续工作。
