# 普通层配方库与版本校验

使用 `blenderctl.ps1 --jobs-dir DIR --timeout 600 surface recipe --request PATH --expected-sha256 SHA`。SHA 指请求文件的原始字节。所有写入保留源，输出仅为候选，永不自动发布。库固定在 DIR/recipes/library。请求、PNG 与原始工程使用可信的本机绝对路径。

| surface.recipe.v1 的 op | 必填参数 | 检查 |
| --- | --- | --- |
| draft | source、expected_sha256、targets | 从[模板](../../../skills/blender-material-authoring/assets/recipe-draft.json)开始。每个目标为 object、slot、uv、name、recipe。每张图显式给出路径、摘要和 sRGB 或 Non-Color。图像输入由 image 与 component 引用，工具生成同一图的多路绑定。Rust 复核图像和连线 |
| save | item、donor | item 包含 id、正整数 revision、origin、license。donor 为 source、expected_sha256、object、slot、expected_material、uv、expected_record、expected_instance。只支持干净普通 v2 图层，拒绝手改和握持。独立追加再重开库文件，保留单材质、原图、配方、来源标签和清单摘要 |
| list | 无 | 只枚举本地版本，不将本地观察值当可信摘要 |
| check | manifest、manifest_sha256 | 复验包内文件、重新编译配方并检查原生材质 |
| apply | manifest、manifest_sha256、source、expected_sha256、targets、fit | 与 draft 同样列目标对象，省略每个 recipe。fit 要求 agent_confirmed 为 true，并写清 basis。目标重新绑定独立实例，不关联母版 |

draft 与 apply 返回 batch 和 batch_sha256。用同一请求号、同一文件和摘要、同一作业根依次执行 batch-plan 与 batch，几何检查以真正预演为准。检查结果用 inspection。程序化带几何约束的模板通过 [procedural](../procedural/README.md) 重算。资产插件准备候选时取 material.blend，不改库内母本。

用 `surface revision-check` 核实两份[交接清单](../exchange/ASSEMBLY.md)。参照[请求](../../../skills/blender-material-authoring/assets/revision-check.json)替换原白模、两版清单、独立保存的作者摘要、允许修改角色和禁改范围。同槽的角色、UV、网格分辨率与解释字段须可比。保护图为相同网格的 8 或 16 位灰度 PNG，任意非零像素都锁定。无禁改区时显式传 null。声明的角色逐个检查变化，其他图逐字节一致。拒绝同版、陈旧、未更新、越界或缺失。坐标从左下数。结果仅证明声明范围内的图像变化。另用 [配对审看](../inspection/PAIR.md) 核实整件、过滤导致的边界差异与关键高光。
