# 做资产

自动生成。编辑工艺页，不手改此页。

## 01 · 烘焙

- [MW-004 · 按几何位置分配旧化信号](../techniques/004-mesh-map-roles.md) · 来源已核
- [MW-007 · 烘焙前查目标槽 UV](../techniques/007-uv-preflight.md) · 单件复现
- [MW-008 · 用缩图定位 UV 边缘渗色](../techniques/008-padding-mips.md) · 单件复现
- [MW-012 · 按镜头检验辅助图分辨率](../techniques/012-match-mesh-map-resolution.md) · 独立复验
- [MW-013 · 验证辅助遮罩的实际位深](../techniques/013-verify-helper-mask-depth.md) · 独立复验

## 02 · 图层和遮罩

- [MW-001 · 把手只改粗糙度](../techniques/001-grip-roughness.md) · 单件复现
- [MW-002 · 分开保存程序遮罩与手工加减](../techniques/002-local-mask.md) · 单件复现
- [MW-006 · 区分 CLI 能发现与事务能执行](../techniques/006-linux-procedural.md) · 单件复现
- [MW-014 · 定位窄阈值造成的局部遮罩跳变](../techniques/014-trace-narrow-mask-remap.md) · 单件复现

## 03 · 做旧

- [MW-003 · 分离掉漆、露钢和锈蚀](../techniques/003-chip-and-rust.md) · 单件复现

## 04 · 导出

- [MW-005 · 从贴图重建时保持颜色空间与切线](../techniques/005-rebuild-pbr.md) · 来源已核
- [MW-009 · 区分镜像切线与绿色轴错误](../techniques/009-mirror-tangents.md) · 单件复现
- [MW-010 · 搬运贴图后核对摘要再重建](../techniques/010-relocate-bake.md) · 单件复现
- [MW-011 · 把 AO 辅助遮罩与交付 AO 分开](../techniques/011-ao-routing.md) · 单件复现
- [MW-015 · 用偏斜样片核对法线 UV](../techniques/015-check-tangent-uv-basis.md) · 单件复现
- [MW-016 · 用异值样片验证 glTF 打包通道](../techniques/016-validate-gltf-orm.md) · 单件复现
- [MW-017 · 区分 glTF 透明裁切导出错误与远景掉边](../techniques/017-gltf-alpha-cutout.md) · 单件复现
