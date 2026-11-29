# 用异值样片验证 glTF 打包通道

<!-- wiki-index: {"id":"MW-016","title":"用异值样片验证 glTF 打包通道","stage":"export","material":"通用","effect":"glTF 通道打包","channel":"AO、Roughness、Metallic","symptom":"贴图看似正常但光泽反向或金属区域错位","evidence":"single","applies":"glTF 2.0 标准与 RGB PNG 主机试样"} -->

## 任务

从独立主贴图制作 glTF 的 ORM（AO、粗糙度、金属度）交付副本。验证写入通道、传递函数和材质引用，保留主图。

## 输入

三张已对齐、同尺寸、同 UV 的标量数据图；记录粗糙度来源是 Roughness 还是一减粗糙度定义的 Glossiness。AO 使用有独立来源和验收证据的交付图，参见 [MW-011](011-ao-routing.md)。

## 执行

1. 写 R=AO、G=Roughness、B=Metallic。用线性数据读取；PNG 为 RGB，不走显示变换。只有明确属于一减粗糙度的 Glossiness 才转成 `1−值`；8-bit 原码等价为 `255−值`。
2. 查导出 glTF 的 `pbrMetallicRoughness.metallicRoughnessTexture` 和 `occlusionTexture`。共用 ORM 时两者解析到同一张图；分别检查 UV、纹理变换、采样器与目标材质槽。缺有效 AO 时省略 `occlusionTexture`，仅给 G、B 路由；文件的 R 有数值不代表读取了它。
3. 核对 `roughnessFactor`、`metallicFactor` 和 `occlusionTexture.strength`。一比一重建用 1 或缺省；有意调整则记录数值。AO 不乘进 Base Color。

## 通过条件

挑两个以上 R、G、B 各不相同的定位点，解码后逐通道与主图比较。8-bit 无损写入要求字节相同；正式交付另在目标查看器用同灯位检查遮蔽、高光宽度和露钢位置。主机样片第一点应读出 `(255, 64, 0)`，第二点 `(96, 192, 255)`。

## 失败处理

G/B 交错先修打包或引用；G 单独变小先查是否做了 sRGB 解码，亮暗完全反向再查是否误接 Glossiness。R 正确但遮蔽不变，查 `occlusionTexture`、强度、UV 和查看器的环境光；标准 AO 只作用于间接光。不要靠重调主材质掩盖传输出错。

## 证据

[glTF 通道与线性编码](https://registry.khronos.org/glTF/specs/2.0/glTF-2.0.html#materialpbrmetallicroughnessmetallicroughnesstexture)、[glTF 附加纹理](https://registry.khronos.org/glTF/specs/2.0/glTF-2.0.html#additional-textures)、[Adobe 输出模板](https://experienceleague.adobe.com/en/docs/substance-3d-painter/using/export/export-window/output-templates)。见[复跑命令、读回截图和三组负例](../labs/orm-channel-readback.md)。本证据是实际 PNG 往返，不包含 Blender 导出器或目标引擎测试。
