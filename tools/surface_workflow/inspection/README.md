# 整件审看

> 本文保留研发时的接口与示例。独立发行版请先按[根目录说明](../../../README.zh-CN.md)构建。历史审计目录、试件和内部构建脚本依赖各自工作区。命令中的工程、回执与请求路径需替换为本次真实输入。

优先从项目根目录使用公共命令。需要同一工程的 `blenderctl`、灯光插件预设、Surface 本地构建、Blender 5.3.0 02f0899d78e3。支持本地单件、批次或跨工程复用的已复验候选。保留来源、登记和候选。用 [pair 配对审看](PAIR.md) 在一份清单下对照作者原生版与标准贴图接收版。

```powershell
$jobs = Join-Path $PWD ('runtime/audit/inspection-' + [guid]::NewGuid().ToString('N'))
$req = Join-Path $PWD 'runtime/audit/material-b7-integration-20261218/look01/single/capture.request.json'
$key = (Get-FileHash -LiteralPath $req -Algorithm SHA256).Hash.ToLowerInvariant()
$out = ./blenderctl.ps1 --jobs-dir $jobs --timeout 600 surface inspection --request $req --expected-sha256 $key | ConvertFrom-Json
if (-not $out.ok) { throw $out.error.message }
$out.data.frames | Select-Object view,light,engine,file
```

同组复核沿用原 `$jobs`。按下文的请求字段另存新 JSON，每步都固定新请求的摘要。把返回的 `data.evidence` 与 `data.evidence_sha256` 交给下一步。检查 `targets_without_check`，对漏掉的关键目标补清单重拍。审看意见需要逐图判读。核验时比较证据摘要，耗时字段随调用变化。以下 Python 例说明四种请求的结构。

## 请求

```python
from surface_workflow.inspection import execute
from surface_workflow.jobs import read

def run(request):
    return execute(request, blender=blender_exe, jobs_dir=jobs_dir, timeout=600)

capture = read(request_json, trusted_request_sha256)
images = run(capture)
pins = dict(capture, op="verify", evidence=images["evidence"],
            evidence_sha256=images["evidence_sha256"])
checked = run(pins)
```

`blender_exe` 和 `jobs_dir` 是本地绝对路径，工作区用单独的新作业根目录。可省略 `core`，如传入则须与包内 `surface-core.exe` 路径一致。每次 capture 创建新目录。以下为请求结构，摘要使用来自上游的 64 位小写十六进制。

```json
{
  "schema":"surface.inspection.v1",
  "op":"capture",
  "kind":"batch",
  "file":"C:/SurfaceDemo/local/batch/id-abc/<attempt>/write/candidate.blend",
  "expected_sha256":"<candidate_sha256>",
  "receipt":"C:/SurfaceDemo/local/batch/id-abc/<attempt>/verify/receipt.json",
  "receipt_sha256":"<receipt_sha256>",
  "checklist":"C:/SurfaceDemo/local/checklist.json",
  "checklist_sha256":"<approved_plan_sha256>"
}
```

- `single` 用公开 `surface/requests/id-…/receipt-….json` 和相应的候选。检查当前分支代数，旧分支头不可重用。未签收且无分支头时必须是第 0 代。
- `batch` 使用已登记的 verify 阶段回执，恢复过的批次按 state.parts 分别定位 write 和 verify。
- `reuse` 只认外层 `reuse/id-…/verified.json`。供体、接收件、取用请求和已封存的子作业须完整。
- 保存 capture 返回的可信摘要，verify 与 record 必须提供同一组上游引用和清单、同一作业根，并额外传 `evidence`、`evidence_sha256`。调用方负责选择要审的版本。批次及复用没有统一的“最新”指针，旧作业可以在其自身版本上重新审看，不能冒充另一个版本。

## 视角与必查点

```json
{
  "schema":"surface.inspection.plan.v1",
  "scene":"Scene",
  "context":[],
  "samples":16,
  "exposure":-0.75,
  "views":[{
    "id":"main", "scope":"whole",
    "eye":[0.064,-0.139,0.124], "aim":[0,0,0.017], "span":0.114,
    "width":704, "height":600,
    "lights":["left","right"], "engines":["CYCLES","BLENDER_EEVEE"],
    "checks":[{"id":"dial", "object":"Dial", "slot":0, "area":[0.36,0.27,0.66,0.49],
               "question":"换光后旋钮边缘高光是否随之移动？"}]
  }]
}
```

- 使用世界米坐标，Z 向上。正交相机从 eye 看向 aim，span 为画面宽度。默认正面朝 −Y 的物体，背面从 +Y 拍。改变相机沿视线的深度不构成新视角。至少一幅 `whole` 包含全部主体包围盒，近景用 `detail`。context 只给不参与取景计算的布景网格，仍参与遮挡和渲染，不允许排除已有 Surface 目标。
- 每个机位按 lights × engines 取全组合。left/right 将项目 natural 灯组相对机位水平镜像。固定 AgX，Cycles CPU 两线程和 CPU 降噪，EEVEE 使用宿主图形上下文。每维 96–2048 像素，采样 1–128，1–16 个机位，最多 32 幅图。
- 每机位 1–16 个必查点，id 全局唯一。area 是左上原点归一化矩形 [左,上,右,下]。在区域内取最多 25 条射线，记录一处实际对象和槽的首个命中。不能据此认定整个区域可见，透射、透明、光泽、接缝和审美需看图。未列入必查点的回执目标见 `targets_without_check`。
- 审看工作副本使用原有场景，灯光、世界与相机用于检查，不删除任何网格。新进程冷开后逐个切换相机和可渲染灯组。渲染参数来自清单，直接打开副本按 F12 不等价于复跑。
- 限单场景、单视图层、静态网格、米制、本地打包资源，不支持实例、动画、物理和任意修改器。支持等显示级别细分、倒角、加权法线和三角化。对带修改器的多槽网格，用求值后三角面再次投射，核对遮挡和实际面槽。配对还受标准贴图交接的范围限制。投影重复、无可见命中、纯色或同一侧完全相同的图像按失败处理。不同引擎真正输出相同像素时也会保守拒绝。

## 记录与退回

审看人逐张打开 `frames[].file`，核对 `controls` 列出的每个检查点对应的有序图像摘要。先确定具体结论，再按下列结构提交。实际有几个检查点就填几项。

```python
review = {
    "reviewer": reviewer,
    "decision": "return",
    "findings": {"dial": {"verdict":"return", "notes":observed_issue,
                          "images":checked["controls"]["dial"]}}
}
recorded = run(dict(pins, op="record", review=review))
verified = run(dict(pins, op="verify-record", record_sha256=recorded["record_sha256"]))
```

只有 `pass` 与 `return` 两种判读，任一项退回则总判断必须退回。每组图证最多一份不可覆盖的记录。verify 只检图证，verify-record 再检查审看结论。均返回普通 dict，错误抛 `surface_workflow.jobs.Failure`。判读是 Agent 署名意见，工具不能证明签名或读图动作。所有结果 `accepted=false`，不会改分支、数据库或资产库，也不能交给旧 accept 代签。旧 observe 与 accept 继续走各自的登记。

实现、工程、回执、上游文件或图证变化后请重新拍摄。核验以调用方留存的可信摘要为根，不防范有权同时改写全部文件和可信根的攻击者。工具不对未纳入清单的内容作验收承诺。
