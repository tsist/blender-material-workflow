# glTF Alpha 裁切：固定 GLB 回读与反例

验证环境：Linux / Python 3 / Pillow 13.0.0。输入只读；上游 GLB 从固定提交下载，不随本库再分发。

```bash
work=$(mktemp -d)
curl -fsSLo "$work/sample.glb" 'https://raw.githubusercontent.com/KhronosGroup/glTF-Sample-Assets/e124e8d8d7330a5372bc2b4d00d39a4a9d7997ea/Models/AlphaBlendModeTest/glTF-Binary/AlphaBlendModeTest.glb'
python docs/wiki/labs/evidence/gltf-cutout/probe.py "$work/sample.glb" "$work/out"
cmp "$work/out/results.json" docs/wiki/labs/evidence/gltf-cutout/results.json
```

正例：五块测试面共用 texture 3 / image 3 / UV0，alpha 乘数为 1。内嵌 1024² PNG 确有 alpha，范围 0–255。三块 MASK 的实际阈值为 0.25 / 隐式 0.5 / 0.75；OPAQUE 与 BLEND 不取该阈值。

反例：在内存里分别删除 0.75 的显式阈值、将 0.25 那块的 alpha 乘数改半、把默认阈值那块切到 UV1。三次分别只触发 cutoff、factor_alpha、uv 失败。上游文件字节不变。完整字段与散列见[结果](evidence/gltf-cutout/results.json)。

![CPU 正例：四条 alpha 带在三档阈值下分别剩三、二、一条；远景平均反例中四点一实三空得到 0.25，过不了 0.5。](evidence/gltf-cutout/cutout-panel.png)

图是数字证据可视化，不是引擎截图；箱滤也不代表目标引擎的实际滤波。查看器实测时留存上游与自有资产各一对近／远图，并记录实际引擎版本、采样与 mip 设置。
