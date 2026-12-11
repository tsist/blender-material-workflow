# 原始资料与取舍

核对日期：2026-11-26。下列商业能力查官方文档；开源项目查固定源码；本插件实测另见[基线](../labs/mask-baseline.md)。此处不做画质或性能排名。

| 来源 | 借鉴动作 | 用到的工艺 |
| --- | --- | --- |
| [Painter 遮罩与效果](https://experienceleague.adobe.com/en/docs/substance-3d-painter/using/interface/layer-stack/masking-and-effects)、[通道混合](https://experienceleague.adobe.com/en/docs/substance-3d-painter/using/interface/layer-stack/blending-modes) | 区分禁用通道与下层合成；独立查看灰度遮罩 | [粗糙度隔离](../techniques/001-grip-roughness.md) |
| [Mari 遮罩](https://learn.foundry.com/mari/content/user_guide/layers/add_layers_masks.html) | 把画笔目标与程序来源分开，不复制投影绘制界面 | [局部修正](../techniques/002-local-mask.md) |
| [Toolbag 烘焙](https://docs.marmoset.co/docs/setting-up-a-bake-project/) | 高低模投射独立检查 cage、偏斜、接缝 | [重建](../techniques/005-rebuild-pbr.md) |
| [Ucupaint 的遮罩实现](https://github.com/ucupumar/ucupaint/blob/9807cd716304aa1c26fa03ea56bc2da3ac0b981d/Mask.py) | 保留遮罩身份、通道状态、预览及生命周期；用像素断言加强旧测试 | GPL-3.0；不复制实现 |
| [ArmorPaint 的层对象](https://github.com/armory3d/armorpaint/blob/deac70436ea784308180071e576d1f8e66c57b74/paint/sources/slots/slot_layer.c) | 分开保存层、组、遮罩和撤销数据 | 根许可 zlib/libpng；不带其 GPU 依赖 |
| [Material Maker 的几何贴图](https://github.com/RodZill4/material-maker/blob/7d6daae3c74c09720afe4138ce09699ab3591ce1/addons/material_maker/engine/nodes/gen_meshmap.gd) | 换模型只替换几何信号；固定配方参数与随机种子 | 默认 MIT，例外另核；不引 Godot |
| [Adobe 剥漆实操](https://www.adobe.com/us/learn/substance-3d-painter/web/substance-painter-peeled-paint-effect)、[工具箱作者拆解](https://80.lv/articles/how-to-make-tool-kit-with-history-using-zbrush-substance-3d-painter) | 先学伤口如何驱动翘边与渗锈，再用自己的输入做正反例；前者是旧版界面，后者是作者经验 | [分开掉漆与锈](../techniques/003-chip-and-rust.md) |

补充三条设计对照：

- [Adobe Anchor Points](https://experienceleague.adobe.com/en/docs/substance-3d-painter/using/effects/anchor-point)：同纹理集里的显式引用有层序约束。我们先借鉴有标识的单向依赖，保留错序、错图层和循环反例，不做隐式跨纹理集查找。
- [Blender 5.3 Texture Paint](https://docs.blender.org/manual/en/5.3/sculpt_paint/texture_paint/introduction.html)：保存工程不能代替检查编辑图像是否实际保存或打包。先做好独立笔迹提交，再考虑图集复用。
- [Toolbag 投射工具](https://docs.marmoset.co/docs/projection-tools/)：投射偏移与偏斜按烘焙组控制，UV 改变要重新核对修正图。与 Blender 的投射命中见证分开记录。

只存原创测试与具备再分发许可的资产，逐件记录来源、许可、版本和摘要。代码许可与素材许可分开。不把商业教程附件或旧项目工程放进公开仓。

### 笔迹副本：结构相同，不等于数据独立

2026-11-28 源码定点复核。[Ucupaint 2.4.9 图层复制](https://github.com/ucupumar/ucupaint/blob/138cdfc74702f2f61c1f342dece26b8ff67a933b/Layer.py#L5413-L5540)先复制节点结构，再按外部图／打包图选项处理数据；外部图复制未启用时可沿用原图。处理图集与 UDIM 时还单独管理区段和映射；同批节点原来共用一幅普通图时，可共用一份新图。其[图像复制辅助函数](https://github.com/ucupumar/ucupaint/blob/138cdfc74702f2f61c1f342dece26b8ff67a933b/common.py#L7875-L7947)特意处理未提交的像素，说明不能只检查复制出的名称。这里只读源码，不运行、不引入 Ucupaint。

### TextureCraft 0.7.2：大型烘焙失败后还要能继续工作

[正式发行](https://github.com/storytold/texturecraft/releases/tag/v0.7.2)固定在 `49d74b4ef81a6beb263d30ce4526777a29dc33cc`。以下是发行源码与回归断言，未执行上游 GPU 测试，也不代表 Blender 已通过。

| 要分开测的问题 | 上游实际合同 | 迁移到材质工作流时的验收 |
| --- | --- | --- |
| 单次上传小，连续上传累积仍可能拖垮界面 | [按批上传](https://github.com/storytold/texturecraft/blob/49d74b4ef81a6beb263d30ce4526777a29dc33cc/crates/render/src/gpu_memory/staging_budget.rs#L8-L68)在此实现用 8 MiB 窗口分段传输并回收中转；目标缓冲区没有被限制在 8 MiB。[几何和漏射颜色对照](https://github.com/storytold/texturecraft/blob/49d74b4ef81a6beb263d30ce4526777a29dc33cc/crates/render/tests/headless.rs#L671-L699)验下一帧无待回收的中转占用。 | 大高模几何后马上更新漏射可视化，各自都跨窗口；测回收后的中转占用与界面是否还能更新。8 MiB 是上游实现值，不作 Blender 默认。 |
| 烘焙取消在第一次计算前 | [取消回归](https://github.com/storytold/texturecraft/blob/49d74b4ef81a6beb263d30ce4526777a29dc33cc/crates/render/src/gpu_bake/gpu_baker.rs#L97-L127)连续三次建立场景再取消，等待已提交工作完成，不靠下一次烘焙来冲刷；分配值回到基线以内。适配器无分配报告时跳过。 | 用自家能取得的分配证据核对取消前后；没有遥测记未测，不能从一张成功导出图推导没有泄漏。 |
| 大件失败但视口残留上一次成功的高模 | [超限→恢复回归](https://github.com/storytold/texturecraft/blob/49d74b4ef81a6beb263d30ce4526777a29dc33cc/crates/render/tests/headless.rs#L701-L728)先用好件，超限件被拒后画面与纯背景相同，再载入好件能正常画出。 | 固定相机，依次测「好件 A→超限件 B→好件 C」。核对报错、B 没有沿用 A 的预览、C 能恢复；同时保护上次已发表的贴图。 |

这组三项是资源回收、取消和预览身份测试，不替代高低模命中图、法线或 AO 像素验收，也不证明 `.mcmat` 实机互导。

### TextureCraft：缓存预算不是显存上限

**源码候选，2026-12-08。** [#996](https://github.com/storytold/texturecraft/pull/996) 已关闭且未合并，v0.7.2 固定提交未包含该状态栏文件。候选的[状态显示](https://github.com/storytold/texturecraft/blob/42c71e7e4f7601d4964307f06d500b9d876b5a17/crates/ui-egui/src/toolbar/cache_status.rs#L15-L36)分别报告输入缓存、RAM 缓存和预算；[淘汰逻辑](https://github.com/storytold/texturecraft/blob/42c71e7e4f7601d4964307f06d500b9d876b5a17/crates/render/src/gpu_composite/gpu_compositor.rs#L451-L477)保留刚合成的纹理集。状态栏有上限时显示真实比例，不把数值压到 100%；Auto 显示容量，缺观测显示破折号。源码自带的 headless 测试以 1.5 GiB / 1 GiB 验 150%。

**移植成验收规则。** 分开记输入缓存账本、预算、设备内存来源、活动纹理集，以及输出是否完成。离线检查固定预算 150% 与 50%、Auto 有值与零、采不到值共五组：采不到不是零，超预算也不是 OOM 证据。恢复或返工须另核作业终态和像素。本轮仅源码和展示数值对照，未运行上游测试或 Blender。

### 三平面投射的硬边：先保住覆盖，再测锐度

**固定发布源码＋离线算术，2026-12-08。** TextureCraft [#746](https://github.com/storytold/texturecraft/pull/746) 关闭未合并，不代表修法缺席：v0.7.2 的 [CPU 路径](https://github.com/storytold/texturecraft/blob/49d74b4ef81a6beb263d30ce4526777a29dc33cc/crates/compose/src/pattern.rs#L381-L397)与 [WGSL 合成路径](https://github.com/storytold/texturecraft/blob/49d74b4ef81a6beb263d30ce4526777a29dc33cc/crates/render/src/shaders/composite.wgsl#L281-L291)均先把绝对法线除以最大分量，再做幂和归一化。此证据只覆盖所钉源文件，不证明两个后端实机一致。

**复验。** 三轴输入都设为 1，硬度 64：对角单位法线应仍读 1，其权重各 1/3；历史公式若直接求幂后把分母强抬到 (10^{-6})，离线合计约 (1.62×10^{-9})，会把覆盖误压成黑缝。再给三轴不同颜色，用归一化的 (1, 0.95, 0.9) 查主轴权重约为 (0.96274, 0.03613, 0.00114)；用轴向 (1, 0, 0) 查保持单轴。正式样片用平滑倒角做同光对照，先查常量粗糙度在对角处连续，再用三轴颜色定位转向；图片采样与程序遮罩分别验。未运行上游套件、GPU 或 Blender。

### 跨 UV 缝预览要验远端、通道和分辨率

**TextureCraft #1041｜未合并候选，2026-12-08。** [固定接缝通道](https://github.com/storytold/texturecraft/blob/d268c8a6974070009c1ba600e39698b3687ecf9e/crates/render/src/shaders/seam_crossing.wgsl#L24-L75)在合成后先收集供体，再写入扩边像素。ORM 的 AO 用供体的未乘烘焙值乘以目标像素的烘焙值；切线法线和 Coat Normal 保留岛边扩展，不能一律跨缝拷贝。[固定索引](https://github.com/storytold/texturecraft/blob/d268c8a6974070009c1ba600e39698b3687ecf9e/crates/render/src/gpu_composite/resident_crossings.rs#L51-L59)按供体及目标两端的分块索引。只改供体时，即使目标在远处 tile，也要更新。这条 GPU 预览路径未见于 v0.7.2 固定发行的对应文件；[候选说明](https://github.com/storytold/texturecraft/pull/1041)注明不改导出、烘焙或无界面渲染。

**验收｜离线数值。** 供体 AO 0.5、供体烘焙 0.75、目标烘焙 0.25：目标应得 0.125，直接拷贝供体已乘值会错成 0.375。设置不同来源与目标法线，拒绝法线跨缝误抄。只改供体块、只重画目标块、两端同时刷新，分别核对同一远端配对被选中一次。全分辨率再比全量；缩小预览单独验，块首采样替代真实供体时允许出现已定义的差异，不记为正式贴图一致。与已有双槽烘焙的扩边争抢检查不同，这里验的是同纹理集内的显示传播与通道配方。未运行上游 GPU 或 Blender。

### MaterialX：可移交的着色接口，不是可编辑笔迹工程

[MaterialX 1.39.4 规范：复合图接口](https://github.com/AcademySoftwareFoundation/MaterialX/blob/v1.39.4/documents/Specification/MaterialX.Specification.md#L1186-L1200)让图外数据通过具名接口进图，图内用 `interfacename` 绑定；引用多输出图须指明输出。在[贴图路径规则](https://github.com/AcademySoftwareFoundation/MaterialX/blob/v1.39.4/documents/Specification/MaterialX.Specification.md#L523-L554)中，`fileprefix` 只施于 `filename`，近层可以覆盖外层。因此接收时记录实际输出名、数据类型、解析后的资源位置与摘要；两个同为 `float` 的输出不能只凭类型判断是粗糙度还是磨损。

本项目用这套办法设计材质交换验收，作者侧配方仍单独保存层次、手工笔迹、撤销与素材来源。2026-12-09 离线路由探针通过明确输出与内层路径的正例，拒绝五例：省略多输出名称、接到同型错输出、丢失内层路径、把文件声明成普通字符串、同路径换成不同内容。仅按规范做对照，未运行 MaterialX SDK，也未验证 Blender 导入或笔迹可回编。

**Blender 5.3 的 USD 交接：要查实际选用了哪套着色网络。** 固定源码中，[USD 写入器](https://github.com/blender/blender/blob/02f0899d78e374b63e7181d9061e1f7ab03419cc/source/blender/io/usd/intern/usd_writer_material.cc#L1742-L1758)在启用选项且构建含 MaterialX 时能同时写 Preview Surface 和 MaterialX；[读入器](https://github.com/blender/blender/blob/02f0899d78e374b63e7181d9061e1f7ab03419cc/source/blender/io/usd/intern/usd_reader_material.cc#L450-L484)创建材质可先有名字，只有识别到 Preview Surface 且启用转换才建立对应节点，识别[明确检查着色器 ID](https://github.com/blender/blender/blob/02f0899d78e374b63e7181d9061e1f7ab03419cc/source/blender/io/usd/intern/usd_reader_material.cc#L287-L306)。所以同名材质出现、能显示，甚至有 Principled 节点，都不证明回读了 MaterialX。

最小测试用同名材质故意让 Preview Roughness 为 0.2、MaterialX 为 0.8。分别明示要验哪一路，收件端同时留实际路由与输入证据。2026-12-09 合成回执探针两正例通过，拒绝回落、碰巧同值但走错路、缺路由证据与读值不符四例。这里没有实机导入 USD，也未把 MaterialX 纳入现行 Blender 制作路线。

### .mcmat v3：把源码构建、发行包和真实执行分开记

[TextureCraft v0.7.2 固定路线图](https://github.com/storytold/texturecraft/blob/49d74b4ef81a6beb263d30ce4526777a29dc33cc/ROADMAP.md#L136-L142)记录一组真实上游 Linux 源码构建试验：TextureCraft 主线 `3c026860` 与 MaterialCraft CLI 0.4.1 `998d9d8f`，通过选择图发布 v3、供入网格辅助图并按接收纹理集尺寸重算；同叫 0.4.1 的 `f9174cb` 在更早的 `--graph-path` 工序失败。这个结果不能挪给当前 v0.7.2/v0.5.0 发行包。

跑[上游集成测试](https://github.com/storytold/texturecraft/blob/49d74b4ef81a6beb263d30ce4526777a29dc33cc/crates/engine/tests/it/materialcraft_link.rs#L370-L385)必须钉两侧实际二进制并提供 `MATERIALCRAFT_CLI`；缺变量会提前返回，测试汇总仍可显示通过。要求留实际发布、载入、输入与重算的回执。[可移植样例断言](https://github.com/storytold/texturecraft/blob/49d74b4ef81a6beb263d30ce4526777a29dc33cc/crates/engine/tests/it/materialcraft_link.rs#L458-L479)可用作最低标准：识别选定图而不是默认图，粗糙度约 0.2、金属度约 0.35，恢复的源包字节与导入包一致，重算到 128 像素。v3 是图与资源的 ZIP；[MaterialX 是可选烘焙输出](https://github.com/storytold/texturecraft/blob/49d74b4ef81a6beb263d30ce4526777a29dc33cc/ROADMAP.md#L140-L142)，不要把旧路线提案当成现行容器。这一轮核读源码和上游记录，未复跑发行包。

### 智能材质缩略图：包缓存与内部贴图缓存分开验

[TextureCraft #405](https://github.com/storytold/texturecraft/pull/405) 是未合并候选。[球体预览](https://github.com/storytold/texturecraft/blob/1e5fa4a9ca3750ff22bc663af9e59383eac0f053/crates/engine/src/orb_preview.rs#L195-L215)每次从 .tcmat 渲染前清空已解码图像，避免两个不同包里都叫 `tex.png` 的图互串；[外层缩略图缓存](https://github.com/storytold/texturecraft/blob/1e5fa4a9ca3750ff22bc663af9e59383eac0f053/crates/ui-egui/src/thumbs.rs#L95-L109)用时间戳和文件长度识别改动。这是两处独立缓存；候选不为 .mcmat 出图。

验收用三次：A 红、B 绿，包内图都叫 `tex.png`；然后恢复相同时间戳、保留相同字节数，用蓝色 A2 替换 A。2026-12-09 合成探针：用包内容身份和图内容身份得到红／绿／蓝；两层仅用旧式弱键得到红／红／红；仅隔离内部缓存、外层仍按时间和大小得到红／绿／红。最后一例是对元数据键的反例设计，不是已复现的 TextureCraft 缺陷。未运行上游测试或 Blender。
