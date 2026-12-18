# 原生工程和标准贴图接收版配对审看

> 本文保留研发时的接口与示例。独立发行版请先按[根目录说明](../../../README.zh-CN.md)构建。历史审计目录、试件和内部构建脚本依赖各自工作区。命令中的工程、回执与请求路径需替换为本次真实输入。

沿用 [整件审看](README.md) 的 `surface inspection`、`surface.inspection.v1`、`execute(params, *, blender, jobs_dir, timeout=600, core=None)` 与四种操作。使用 Windows Blender 5.3.0、同版内置 Python 和已构建的 Surface。把原生作者工程放在审看端。按 [标准贴图交接](../exchange/ASSEMBLY.md) 先完成断源接收。接收程序不用打开作者工程，配对审看也不会再导出、重建或写入这两个成品。

## 固定上游版本

1. 保存作者工程及它在交接前独立确认的 SHA-256。已登记的候选使用原登记和原路径。原白模及公开清单分别从可信交接记录取摘要。请勿从待审目录盲目重算后直接背书。
2. 准备原白模的同字节副本、公开的 `manifest.json` 与同目录的所有 PNG。允许移动交接包。保留本机 `assembly-receive` 的作业树，包括 `request.json`、`build` 和 `reopen` 的 job、过程、结果、日志，以及 `result/assembly.blend`、`result/receipt.json`。使用接收完成时保留的真实结果摘要和回执文件摘要。无需旧的导出作业、接收临时输入目录或旧版接收程序。只有外来成品时，先从可信白模和公开包独立接收。
3. 从交接约定填写 `targets`，顺序和每项的 object、slot、uv 都必须与清单相同。默认意图为全件时显式给 `domain="all_mesh_faces"`。只授权部分面时给 `"partial"`。来源、接收回执和白模独立读取的覆盖范围必须吻合。不能仅凭一张全景声称所有面已交接。
4. 使用[标准镜头清单](README.md#视角与必查点)。每个检查点必须命中实际交接的对象和槽。整件、背面、接缝、特写均按眼点、注视点、画幅和检查框指定。配对可只拍 detail，结果会标明 `has_whole_view=false`。需要完整矩阵时在相应机位上同时指定两种光向和两种引擎。最多 32 对。灯组相对镜头水平镜像，眼点低于注视点时配对灯组也置于下方，便于审查底面。为与接收时的切线求值一致，配对阶段使用单线程、Cycles CPU 与 CPU 降噪，EEVEE 仅用图形上下文。

请求示例结构如下。替换路径与尖括号中的摘要。已有登记时将 author 替换成含 `kind`、`file`、`expected_sha256`、`receipt`、`receipt_sha256` 的对象，kind 使用 single、batch、reuse 或 procedural。整件交付必须包含本次修改槽，另行核验沿用的槽。局部交付限定登记范围。外部来源需有独立可信作者摘要，不能把原有作业中的 candidate.blend 降为 external。

```json
{
  "schema":"surface.inspection.v1", "op":"capture", "kind":"pair",
  "author":{"kind":"external", "file":"C:/SurfaceDemo/audit/author.blend", "expected_sha256":"<author>"},
  "receiver":{
    "file":"F:/jobs/receive-0123456789abcdef/result/assembly.blend", "expected_sha256":"<assembly>",
    "receipt":"F:/jobs/receive-0123456789abcdef/result/receipt.json", "receipt_sha256":"<receipt>"
  },
  "white":"F:/handoff/white.blend", "white_sha256":"<white>",
  "manifest":"F:/handoff/manifest.json", "manifest_sha256":"<public manifest>",
  "domain":"all_mesh_faces",
  "targets":[{"object":"Wave","slot":0,"uv":"LacquerA"},{"object":"Wave","slot":1,"uv":"LacquerB"}],
  "checklist":"C:/SurfaceDemo/audit/checklist.json", "checklist_sha256":"<plan>"
}
```

## 拍摄与技术复核

同一组的四个请求共用一个作业根。例中的 `$req` 指向已核对的请求文件。选择全新目录拍摄，复核时沿用原目录。

```powershell
$jobs = Join-Path $PWD ('runtime/audit/paired-' + [guid]::NewGuid().ToString('N'))
$req = 'C:/SurfaceDemo/audit/capture.request.json'
$key = (Get-FileHash -LiteralPath $req -Algorithm SHA256).Hash.ToLowerInvariant()
$out = ./blenderctl.ps1 --jobs-dir $jobs --timeout 1200 surface inspection --request $req --expected-sha256 $key | ConvertFrom-Json
if (-not $out.ok) { throw $out.error.message }
$out.data.frames | ForEach-Object { $_.view, $_.light, $_.engine, $_.author.file, $_.receiver.file }
```

`capture` 在独立进程读白模，分别从作者工程与接收工程另存审看副本，再冷开各自的副本拍摄。各侧使用的材料、图像、网格、UV、求值面槽、切线、相机、灯组与射线命中都参加核对。原有倒角旁件的派生 UV 沿用接收器的 1 ULP 规则，存储 UV 必须完全一致。未交接部件仍留在场景中，可能改变反射或遮挡。

`verify` 在 capture 请求基础上换 op，再传首次保留的 `evidence` 和 `evidence_sha256`。工具重读上游文件、原登记、程序版本、阶段输出、两份副本、逐图渲染报告与 PNG，重算像素差异。复核不重新渲染。程序位置、版本或上游变动后须重新 capture。请保留原作业目录及可信摘要。

每个 `frames[i]` 是一对图。用 view、light、engine 及两侧 SHA 定位。用 `views` 确认机位、世界环境、灯组与实际命中。打开 `author.file` 和 `receiver.file` 逐对判读，在换光及换引擎后复看相同细节。检查 `coverage.slots`、`targets_without_check` 以及 `has_whole_view`，主动补拍遗漏。矩形区域仅保证至少一条射线命中指定槽。

`difference.frame` 和 `difference.checks[检查点]` 使用显示空间 RGB8。bounds_px 从左上起，右和下边界不计入。mae_rgb8 是三通道平均绝对差，max_rgb8 为任意通道最大绝对差，peak_xy 是首个最大差异的像素坐标，无差异时为 null。统计覆盖整个矩形，可能含旁件、噪声与背景。只用于定位，不设自动通过阈值。

## 记录和退回

保留原请求字段，`record` 另给 review。每个检查点的 images 原样取该项 controls，observations 按同样顺序给每对图写作者侧、接收侧和比较结果，notes 给出检查点结论及需要返修的部位。以下是单项、单对图时的 Python 写法。多项时每项均需填写。

```python
verified = run(verify_request)
review = dict(reviewer="审看人", domain=verified["domain"], decision="return", findings={
    "highlight": dict(verdict="return", notes="橙色窄带两边出现新亮线，复查该槽法线采样。",
                      images=verified["controls"]["highlight"],
                      observations=[dict(author="亮区从上向下减弱",receiver="两侧出现白线",
                                         comparison="两条亮边改变原有反射形状")])})
recorded = run(dict(verify_request, op="record", review=review))
checked = run(dict(verify_request, op="verify-record", record_sha256=recorded["record_sha256"]))
```

任一项为 return，总判断也必须是 return。每组图证只能记录一次。返修后重新拍摄并另存意见。pass 仅表示具名审看人对所列检查点的意见。所有操作始终返回 `accepted=false`。技术核验无法证明审看人身份，也无法凭公开包证明任意外部文件的生产历史或判断材质艺术质量。若有人同时替换所有文件与可信摘要，须回到原交接渠道确认版本。


## 整件交接复核

诊断视图可只拍一个局部。需要主角整件证据时，将 verify-record 的 op 改为 verify-delivery，补 views 角色与机位的映射，如 {"whole":"whole","back":"reverse","seam":"joint","close":"ridge"}。要求 all_mesh_faces、所有目标双引擎覆盖、整件双光向、反向全景、接缝与特写以及全部判读通过。返回 scope_verified，保留 accepted=false。程序核实机位类型、方向与证据，审看人核实真实拍到了对应部位。
