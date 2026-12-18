# 将普通图层材质取用到另一件物体

> 本文保留研发时的接口与示例。独立发行版请先按[根目录说明](../../../README.zh-CN.md)构建。历史审计目录、试件和内部构建脚本依赖各自工作区。命令中的工程、回执与请求路径需替换为本次真实输入。

在另一工程的不同网格上，用 `surface reuse` 从已有的普通 v2 材质建立一个新实例。源工程保持只读。先核对接收件的外观用途、坐标布局、纹样方向和比例。跨件套用不保证贴花、磨损、遮罩位置正确。握持权重、FACE 限定、受限库来源、共享依赖、未确认的手改和未打包的图片都会被拒绝。几何对应与权重重绑见 [transfer](../transfer/README.md)。

## 输入

使用 `surface inspect FILE --object NAME --slot N --expected-sha256 SHA` 分别检查两个工作副本。检查供体的 `data.target.surface.issues` 和 `changes`。如有异常先处理来源。接收方使用有面分配的 DATA 空槽，也支持在符合条件的无槽网格上指定 0。

请求采用 `surface.reuse.v1`。完整实例见十图材质到底板和花瓶内釉到旋钮。

| 字段 | 取值 |
|---|---|
| donor | `source`、`expected_sha256` 绑定供体工程，`object`、`slot`、`expected_material`、`uv` 指定具名来源。将检查结果中的 `author_sha256` 和 `instance_id` 分别填入 `expected_record` 与 `expected_instance` |
| target | 指定接收工程的 `source`、`expected_sha256`、`object`、`slot`、`uv`，将 `expected_material` 设为 null，用 `name` 指定新的材质名 |
| fit | Agent 确认适配后填 `agent_confirmed=true`，以 `basis` 记录具体依据。配方只改读另一层已有的坐标，包括切线法线的坐标名。不会切换或编辑 UV |

## 本机示例

```powershell
$jobs = Join-Path $PWD ('runtime/audit/reuse-' + [guid]::NewGuid().ToString('N'))
$req = (Resolve-Path './runtime/audit/material-b6-integration-20261217/reuse01/enamel.request.json').Path
$digest = (Get-FileHash -LiteralPath $req -Algorithm SHA256).Hash.ToLowerInvariant()
$r = & ./blenderctl.ps1 --jobs-dir $jobs --timeout 250 surface reuse --request $req --request-id ivory --expected-sha256 $digest | ConvertFrom-Json
if (!$r.ok -or $r.data.phase -ne 'verified' -or !$r.data.receipt.independent_reopen) { throw 'Check reuse evidence' }
$r.data.receipt.candidate
$r.data.receipt_file
```

只取外层回执所指的候选。保留回执文件及摘要以追溯供体和适配判断。原工程、接收件、作业和实现均未变时，可用原参数原编号重放。中断后换新编号重新运行，不能直接取用内部中间文件。另起作业继续编辑时使用新候选的实例和作者摘要，参阅[单槽续编](../studio/README.md)与[批量修订](../batch/README.md)。受限于本地技术验证，不授权分发或发布。
