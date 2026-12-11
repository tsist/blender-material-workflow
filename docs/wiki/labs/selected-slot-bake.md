# 只烘焙已占用的槽：面保护与贴图边界分开验

证据：便携工具箱原生正例、整件对照与扩边对照。Blender 5.3.0，blenderctl 0.64.0（4046c7a），Material Workflow 0f39fcf0。Linux 仅在研究副本为 batch 和只读验收接通既有文件保护。正式工具未修改。

## 做法

1. 以正确 UV 的白模运行 `material batch`。槽 0 创建可区分的对照材质；按明确面索引给槽 1 分配 32 个面。保留其余 590 个面。夹具保存重开后取摘要。
2. 用同一程序配方做整件槽 0 对照和夹具槽 1 导出。显式指定 `UVMap`；先烘 256²、16-bit Roughness，边距设 0，再仅把同一槽 1 作业的边距改成 4。
3. 解码原生 16-bit RGBA。按源 UV 三角形归类纹素中心，使用同类 3×3 范围筛出两槽内部；另测所有落在目标三角形外的非透明纹素与目标 UV 边的最短距离。
4. 将作者件和纯贴图件移到独立目录，用 `project verify` 分别重开。逐面索引 SHA、槽 0 材质节点快照、位置/拓扑/UV 子签名和新目录真实贴图路径单独对照。

```bash
blenderctl material batch "$source" --expected-sha256 "$source_sha" \
  --manifest "$face_assignments_json" --resources "$no_external_images"
blenderctl material procedural-run "$fixture" --expected-sha256 "$fixture_sha" \
  --manifest "$recipe_with_target_slot1" --resources "$declared_images" \
  --export "$export_settings"
```

## 实测

| 检查 | 结果 |
| --- | --- |
| 结构 | 622 面的索引逐项复核：32 面使用槽 1，590 面仍用槽 0。槽 0 材质节点快照未变。烘焙报告的实际来源槽为 `[1]`。作者与纯贴图件移位后重开通过，后者九张外部图均在新目录 |
| 零扩边的目标内部 | 10,552 个内部纹素 RGBA 与整件烘焙完全相同 |
| 零扩边的对照槽内部 | 10,614 个计数中 0 个读到槽 1 Roughness 或 Alpha；整件对照同区域全有值 |
| 零扩边的边线 | 1,703 个非透明纹素中心在目标三角形之外，其中 70 个中心落在槽 0 三角形。距目标 UV 边最远 0.699 px，均不超过半个纹素对角线；不能据此声称零边距等于纹素中心严格隔离 |
| 4 px Extend | 目标内部不变，但槽 0 内部 92 个纹素出现槽 1 写入；无正面积 UV 重叠仍可能串色 |

![UV 归属、全件及槽 1 两档间距的粗糙度对照](images/selected-slot-bake.png)

## 决策

独立材质槽可保护其他槽的面和节点，却不能替代 UV 岛间隙。锁定实际分辨率、扩边与缩图级别逐档验；需要绝对像素隔离时优先分图集，再验证目标 Mip 和滤波。程序 edge/cavity 的全物体辅助图仍按全物体 UV 校验；最后通道的面域与其不同。此次不证明其他分辨率或扩边算法安全。

[回执和数据](evidence/selected-slot-bake.json) · [逐面核验实现](https://github.com/tsist/blenderctl/blob/4046c7a8677514e45b2490a12133b9e587ec279f/tools/blenderctl/material_batch.py#L185-L205) · [按槽烘焙实现](https://github.com/tsist/blender-material-workflow/blob/0f39fcf0c62ee71f8264e807b52d18722ed20388/procedural_bake.py#L618-L627)
