# 分离掉漆、露钢和锈蚀

<!-- wiki-index: {"id":"MW-003","title":"分离掉漆、露钢和锈蚀","stage":"weathering","material":"喷漆钢","effect":"掉漆和锈蚀","channel":"Metallic、Roughness","symptom":"每处掉漆都长出同样的锈","evidence":"single","applies":"Material PR 3；Blender 5.3.0 双箱"} -->

适用：Material PR 3；Blender 5.3.0 双箱。证据：单件复现（按所列范围）。

## 任务

给掉漆和氧化独立控制。

## 输入

凸缘、凹槽、完好面、新鲜划伤、一处积水；统一模型单位。

## 执行

用两段阈值分出掉漆与露钢，再令氧化 = 露钢 × 潮湿 × 强度。水迹用独立强度和明确坐标系。[消融和命令](../labs/weathering-native.md)。

## 通过条件

所有覆盖像素满足氧化 ≤ 露钢 ≤ 掉漆，存在露钢少锈和仅底漆区。分别关闭氧化、水迹，非目标遮罩 SHA 不变。仿重力另验坐标；物体局部方向不等于世界方向。

## 失败处理

两遮罩同源同阈值：把氧化条件从损伤阈值拆开；不要把相同遮罩改个名字当新工艺。

## 证据

基线合同复现同掩膜；新版做法通过两箱原生消融、局部轴旋转和 512² 出图。此证据不代表独立质量复验或智能材质定稿。[对照命令](../labs/mask-baseline.md)；[剥漆教程](https://www.adobe.com/us/learn/substance-3d-painter/web/substance-painter-peeled-paint-effect)。

源点与尾迹也分开：原地氧化受露钢限制，流痕沉积可以越过完好漆面。验证时只改流痕方向或长度，保护原地锈、露钢与流痕起点不变。分别读遮罩，不从最终颜色反推。[两份 Material Maker 源图与端口检查](../labs/weathering-native.md#material-maker-源图先查斑点和流痕有没有独立出口)。

薄层流痕只写颜色和粗糙度时，显式设置 `affects: ["base_color", "roughness"]`。省略该字段不是继承：实测颜色、粗糙度都没变，高度仍误改 219 个纹素。[方向与漏写通道的正反对照](../labs/weathering-native.md#r24单向沉积层必须显式限制写入通道)。

要在旋转、镜像或不等密度的 UV 岛上保持世界流向，先将重力投到几何切平面，再按世界边与 UV 边的对应关系换算步长。水平试件应没有沿面流动；不同 UV 像素距离不等于不同世界长度。[方向、尺度与切口筛选](../labs/weathering-native.md#r25世界下坡先投到表面再换算-uv)。

跨 UV 岛先找共享几何边，在同一世界交点换算两侧 UV；不要在图集留白中连线。下游平面、陡折、开放边及分叉边分别记录停止原因。[跨缝和余量账本](../labs/weathering-native.md#r26共享边上换岛不在图集上接线)。

把跨缝流痕按各岛范围分别光栅化。在目标输出尺寸对照缝两侧中心强度、等效宽度、邻岛串色；写入零污染与采样后不断线是两项测试。[128²、512² 和箱式缩图正反例](../labs/weathering-native.md#r27按岛写入后还要验目标分辨率)。

相邻无关岛也要在目标缩图读回。扩边就算从未写入邻岛，缩图仍可能把它读进去；同时查源岛边缘保留和邻岛混入，不用原图零写入放行。[紧邻双岛各相位反例](../labs/weathering-native.md#r28附近的无关-uv-岛原图干净缩图仍会串)。

### 换模型后按实物长度核对颗粒

[Adobe Painter Physical Size](https://experienceleague.adobe.com/en/docs/substance-3d-painter/using/features/physical-size) 的尺寸参数用厘米；无单位的 OBJ 默认为厘米。这个默认不是资产真实尺寸的证据。我们的 [Material PR #3 配方合同](https://github.com/tsist/blender-material-workflow/blob/0f39fcf0c62ee71f8264e807b52d18722ed20388/procedural_contract.py#L115-L128) 只声明 OBJECT/UV 坐标及缩放，没有实物单位字段。以下是智能材质接收规则，不是已有功能。

1. 接收配方时记录实物周期（米）、来源单位、接收单位、物体变换与投影基准。优先核对一段已知实物长度；无单位且无标尺时标为待定。沿用 UV 局部刷痕，重新生成有实物尺度的程序颗粒。颗粒可跟着物体平移和转动；水迹仍按另设的重力坐标系，不能共用颗粒轴。
2. 用可数的 10 mm 条纹替代随机颗粒做验收。两片等 UV、实宽分别 320/480 mm，应跨过 32/48 个周期。分别用米、厘米和未应用物体缩放表示相同的实宽时，结果保持一致。实际材质另看同机位带标尺截图，比较颗粒尺寸，不要求随机图逐像素相等。
3. 2026-12-09 离线数学探针：两个正例通过；固定 UV 重复数、忽略物体缩放、默猜无单位输入、来源单位错误四个反例被拒绝。未在 Blender 或 Painter 执行；不能作为原生尺寸验收。
