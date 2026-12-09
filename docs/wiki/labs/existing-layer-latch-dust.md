# 保留八层，用原积灰遮罩并入局部修正

证据：Blender 5.3.0 / CLI 0.64.0（4046c7a）/ Material Workflow 0f39fcf0，隔离 CarryToolbox；已有 Linux 输入保护。原样材质有八层，第九层不通过。R37 替换划痕层只适合分离变量，没解决主配方的局部修补。

## 执行

1. 回读已命名 UV 的 evaluated 三角形。以下沿的面 614 为修补域，用实际箱体坐标生成淡出、颗粒化的数据遮罩。仅在该面 UV 里写 16 位灰度，Non-Color/VALUE。正例有 1,088 个非零纹素。
2. 不改八层顺序，不删 scoring。原积灰层的 mask 由 `protectedDust` 改为 `MAXIMUM(protectedDust, localMask × amount)`，保留原有 Base Color 和 Roughness 的通道合同及后续层。MAXIMUM 是补入已有积灰，不是一律覆盖。
3. 以原配方、合并后权重 0、合并后权重 1 三臂复验。固定 5× 真实近景和采样，分别用柔光、掠射光输出节点和纯贴图画面。2048² 导出逐项比 SHA；改变的两张图解码做逐纹素和 UV 面归属对照。

```bash
blenderctl --jobs-dir "$isolated_jobs" material procedural-run "$whitebox" \
  --expected-sha256 "$source_sha" --manifest "$arm_json" \
  --resources "$resource_sha_list" --export "$export_2k_json"
```

## 结果

- 原配方与零权重臂的十张贴图逐字节相同，也与 R35 同通道基准一致。四个固定近景的锁扣窗口差为零。
- 开启修正后只改变 Base Color（1,226 纹素）与 Roughness（1,216）；两张图所有改变中心仍在面 614，出原遮罩最远 1.414 px，另外八通道不变，包括划痕的 Normal 和 Height。
- 512² 柔光下，节点与重建的锁扣窗口分别有 4,719／4,729 像素变化至少 5/255，最大 38；掠射为 4,509／4,514，最大 29。远处对照窗口各最大 1/255。比较的是每像素最大 RGB 通道差，不作为光度或质量评分。
- 三组均在作业内保存重开并完成纯贴图重建。柔光和掠射都读得到局部变化，原图也可见棕色斑仍偏圆、偏整，尚未做成自然的缝隙积灰。

![同机位和同八层，原生节点与纯贴图的开关对照](images/existing-layer-latch-dust.png)

## 放行

先用原配方／零权重／开启三臂，实证原效果不丢再调整颜色和空间形状。优先把灰沿接缝做成断续、薄而低饱和的沉积，不为追求变化量铺一块大斑。此轮验证的是外部数据遮罩的同层组合，不是原生画笔、撤回、正式美术放行或跨形体泛化。

[检测数值](evidence/existing-layer-latch-dust.json) · [R37 粗糙度单通道点测](latch-roughness-pair.md)

后续：[R47 贴缝薄灰](seam-dust-profile.md)用同一层组合重做遮罩分布。目标缝线局部变化更多，面板其他区域的可见变化更少。
