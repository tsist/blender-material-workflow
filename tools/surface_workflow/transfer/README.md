# 换件重绑与恢复

> 本文保留研发时的接口与示例。独立发行版请先按[根目录说明](../../../README.zh-CN.md)构建。历史审计目录、试件和内部构建脚本依赖各自工作区。命令中的工程、回执与请求路径需替换为本次真实输入。

在项目根目录用 PowerShell 7 运行。示例使用已校验的换件请求，对应当前本机构建。

```powershell
$jobs = Join-Path $PWD ('runtime/audit/replace-' + [guid]::NewGuid().ToString('N'))
$q = Join-Path $PWD 'runtime/audit/material-b4-integration-20261217/rebind-fix/request.json'
$common = @('--jobs-dir', $jobs, '--timeout', '180', 'surface')
$key = (Get-FileHash -LiteralPath $q -Algorithm SHA256).Hash.ToLowerInvariant()
& ./blenderctl.ps1 @common transfer --request $q --request-id sleeve --expected-sha256 $key
$v = & ./blenderctl.ps1 @common transfer-status --request-id sleeve | ConvertFrom-Json
# 仅中断且确认需继续时调用。已完成或状态已变会拒绝恢复。
# & ./blenderctl.ps1 @common transfer-recover --request-id sleeve --expected-sha256 $v.data.state_sha256
```

先检查 `ok` 和 `data.phase`。仅从 `verified` 父回执读取 `data.receipt.candidate`，用 `data.receipt.candidate_sha256` 核对工程。保留受信请求、源文件、计划、对应表和完整作业目录。

先构建公共 Surface 核心与 [重绑程序](../rebind/README.md)。父进程和 Blender 后台预检都只使用 `rebind.REBIND` 指定的模块内程序。计划仅提供摘要。驱动会核对计划、对应表、供体快照和原图、接收件以及运行实现。

`surface.transfer.v1` 请求含 `schema`、`material`、`plan`、`chart`，后两项分别含本机绝对路径 `path` 和原始字节摘要 `sha256`。最终材质名不能使用中间材质保留名 `Grip inherited`。接收工程已有任一名称时，预检在写入工程之前拒绝。更换名称后需以新请求号提交新输入。

试验入口为 `python -B tools/surface_workflow/transfer/proof.py --batch <新批次名>`，使用已准备好的本地电钻试件，批次名以小写字母开头，可用小写字母、数字及下划线，总长不超过 12 个字符。驱动先核对 release030 的原计划和原引擎摘要，仅将新构建摘要写入本批次计划的 `engine_sha256`，请求引用新计划。此操作只适用于已核实的历史试件。普通任务遇到摘要变化会拒绝继续，禁止直接改旧计划或旧登记。

父步骤依次为准备、初建、恢复固定值和独立冷开。初建与恢复的子登记保存在各自的 `sealed` 目录。仅取父级 `phase=verified` 时返回的候选，复用前重验其摘要。该结果尚未签收。恢复时必须使用上次状态摘要及原实现，跨版本变更后需另起任务。
