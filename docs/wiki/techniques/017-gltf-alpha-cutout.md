# 区分 glTF 透明裁切导出错误与远景掉边

<!-- wiki-index: {"id":"MW-017","title":"区分 glTF 透明裁切导出错误与远景掉边","stage":"export","material":"通用","effect":"透明裁切","channel":"Base Color Alpha","symptom":"叶片、网孔或镂空贴花丢边，裁切阈值修改后无变化","evidence":"single","applies":"glTF 2.0；固定 Khronos GLB 与 CPU 对照，查看器需另验"} -->

## 任务

先确定问题在导出、查看器读入，还是远景滤波。只给二值裁切用 `MASK`；需要半透明时另按 `BLEND` 路线验收。

## 输入

下载固定的 Khronos AlphaBlendModeTest GLB，另准备一个含透明细边的实际导出件。记录查看器版本、相机距离、材质槽、UV 集和实际输出文件。

## 执行

1. 先在目标查看器近距离打开上游样例，比三档 `MASK`：0.25、缺省 0.5、0.75。与它的 OPAQUE、BLEND 参考并排看。
2. 查问题资产的 `alphaMode`、`alphaCutoff` 和 base color alpha 来源。追到实际图像、UV、`baseColorFactor.a`；若使用顶点颜色也查其 alpha。测试自有导出时一次只改一个变量。
3. 若两件近景正确、远景才掉边，用固定相机的近／远截图比较过滤与 mip；对照同纹理同阈值，不先把 MASK 改为 BLEND。

## 通过条件

MASK 最终 alpha 大于等于阈值才显示。阈值缺省是 0.5。主机哨兵 32、96、160、224 四条 8-bit alpha 带在三档阈值下应留下 3／2／1 条。目标查看器近景另外与官方图对齐，远景记录丢边的屏幕覆盖与滤波条件。

## 失败处理

上游样例近景也错，先查查看器导入和材质实现；仅自有导出件错，先比实际 payload，不能凭贴图文件名排除错误。两者近景均符合时，远景仍可因平均采样低于阈值而消失；是否支持保覆盖率的 mip 按引擎版本核对。

## 证据

[规范](https://registry.khronos.org/glTF/specs/2.0/glTF-2.0.html#alpha-coverage)、[固定上游样例与参考图](https://github.com/KhronosGroup/glTF-Sample-Assets/tree/e124e8d8d7330a5372bc2b4d00d39a4a9d7997ea/Models/AlphaBlendModeTest)、[实际 GLB 回读与正反证据](../labs/gltf-cutout-readback.md)。本卡已验 payload 与算术，不代表 Blender 导出或查看器实测。通道打包另见 [MW-016](016-validate-gltf-orm.md)。
