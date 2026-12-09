# 按几何位置分配旧化信号

<!-- wiki-index: {"id":"MW-004","title":"按几何位置分配旧化信号","stage":"bake","material":"通用","effect":"凸缘与凹槽","channel":"Mesh Maps","symptom":"磨损与积尘铺满表面","evidence":"source","applies":"0.9.2 辅助图；双箱未复验"} -->

适用：0.9.2 辅助图；双箱未复验。证据：来源已核。

## 任务

让旧化位置由实际凸缘、凹槽与接触区域决定。

## 输入

记录模型单位、方向、UV、倒角、凸／凹／鞍面三处对照。

## 执行

分别输出 edge、cavity 灰度。检查凸缘和凹槽；把接触区作为独立输入。水迹方向以重力为准，不从随机噪声推断。

## 通过条件

凸缘与凹槽可隔离；干净平面不统一蒙灰；换模型后用新几何重算。

## 失败处理

edge 不是带符号曲率，cavity 只取对象内。需要接触阴影时另记录环境，不能拿当前 cavity 代替。

## 证据

[0.9.2 辅助图实现](https://github.com/tsist/blender-material-workflow/blob/9d560ee71fa9ece6dab007f2159541823eb9c093/procedural_mesh_maps.py)；[Adobe Dirt](https://experienceleague.adobe.com/en/docs/substance-3d-painter/using/effects/generators/dirt)。

### 三向投影先核对混合权重的法线

[Painter 三向投影文档](https://experienceleague.adobe.com/en/docs/substance-3d-painter/using/painting/fill-projections/tri-planar-projection)明确区分网格顶点法线和烘焙 Normal 图：前者决定平面混合，后者不参与。需要同类行为时，把**应用微表面凹凸前**的网格法线转换到投影坐标，再计算权重；不要把材质层的最终着色法线反馈给投影。[Blender Mapping 的 Normal 变换](https://docs.blender.org/manual/nl/5.3/render/shader_nodes/utilities/vector/mapping.html)对非等比缩放使用逆转置再归一化。

- 最小样片：斜面局部法线 `(1,0,1)`，沿 X 放大 2 倍，投影基准固定在世界系。用 X 投影纯黑、Z 投影纯白，线性归一化绝对法线分量作混合；白色权重应为 `2/3`。把缩放写进网格后，同世界斜面读数仍是 `2/3`。再切换细节 Normal 图：只允许反光变化，不允许投影权重变化。
- 2026-12-09 离线数学探针：两正例通过；把法线当普通方向、误用物体局部法线、用细节法线轻易替换为 X 轴，分别得到 `1/3`、`1/2`、`0`。这是测试片的参考权重，不是 Painter 内部混合曲线；Blender 与 Painter 原生结果未跑。
