# 喷漆钢工作配方：先验可重绑，再验原生资产入库

证据：原生 Blender 双箱重放与独立贴图解码。Blender 5.3.0、blenderctl 0.64.0（4046c7a）、材质插件 0f39fcf0，隔离 Linux。这里验的是原始配方迁移和素材依赖，不是新材质的最终视觉评分。

## 输入

保留目标无关的 2.0 配方、明确声明的 Non-Color VALUE 遮罩、导出设置、每项出处及 SHA。移除旧工程对象和绝对路径；白模、工具、兼容补丁和预览不放进配方。明确选择接收工程的对象、槽号和命名 UV，辅助几何图重生。

## 执行

```bash
python3 bind.py ./new-bind --object ChestToolbox --uv UVMap --slot 0
blenderctl --jobs-dir "$isolated_jobs" material procedural-run "$receiver" \
  --expected-sha256 "$receiver_sha" --manifest ./new-bind/bound.json \
  --resources ./new-bind/resources.json --export ./new-bind/export.json
```

绑定生成到新目录。先对数值遮罩校验 SHA，再把配方的相对资源与 CLI 资源清单共同解析到新位置。把原始配方、改过的输入和接收工程分开；导出逐张解码，并核验贴图、辅助图与目标槽。

## 通过条件与实测

- 两个新路径分别接受 CarryToolbox 和 ChestToolbox；第三次从最终 ZIP 解压，在新路径重跑 Chest。仅换目标和资源绝对路径。三次各导出 9 张 256² PNG16，与各自 R39 基线逐字节一致；两类几何辅助图随各自目标重生。作者版和纯贴图工程通过该作业保存重开，源及遮罩 SHA 不变。
- 只改遮罩文件、保持清单旧 SHA，绑定器报错且未创建输出目录。
- Linux 的实际 `asset prepare` 试跑报 `UNSUPPORTED: Transactions currently require Windows`，未产生已标记的候选。该配方不算 Asset Browser 里的可拖入资产；没有改正式 Catalog、索引或发行许可。

![两种真实接收箱体，上为节点材质，下为纯贴图重建](images/private-recipe-replay.jpg)

## 放行

把「能从配方重建」与「目录内可直接取用」分开验。后者要在支持的 Linux 入口绑定稳定 Material ID 和已有 Catalog，记录许可出处、完整依赖、独立接收工程实际使用及预览。工作候选保留私有；不把新建的证据清单当作分发许可。

[SHA 与作业回执](evidence/private-recipe-replay.json) · [R39 的跨箱对照](recipe-rebind.md)

后续：[R44 原生材质提取与移位冷开](native-material-extract.md)。R43 配方可换形体重生辅助图；R44 标记件保留源箱辅助图，需分别验收。

## 上游对照：MaterialCraft 配方与 TextureCraft 绘制工程

证据：固定版本源码、测试断言，以及明确标注平台和样件的外部复跑。MaterialCraft v0.4.1（`65f7bfd`）、TextureCraft v0.6.1（`34a1961`）。项目未安装或运行两工具；以下用来设计自研行为，不移植源码、素材或运行依赖。两仓代码 MIT 或 Apache-2.0；素材单列许可。

### 先验读写端，再放行联动

- **这一对发行版不能直接交换 `.mcmat`。** [写入端](https://github.com/storytold/materialcraft/blob/65f7bfd3e5f40d695d03162285879f0f8079ff6c/crates/formats/src/material/archive.rs#L9-L16) 写 v2；[接收端版本上限](https://github.com/storytold/texturecraft/blob/34a196190fe2daa2f43017a0f32b254cca4836f2/crates/formats/src/mcmat.rs#L15-L22) 是 v1，而且[读取时硬拒绝高版本](https://github.com/storytold/texturecraft/blob/34a196190fe2daa2f43017a0f32b254cca4836f2/crates/formats/src/mcmat.rs#L76-L91)。产品文档里的联动是设计意图，不能推翻发布版代码。[上游缺陷 #473](https://github.com/storytold/texturecraft/issues/473)也记录了这项失败。
- [外部 macOS 固定版本复跑](https://github.com/devsolux/storytold/blob/068d722e4ad992f9fd076c4a1990470ce95a14e6/docs/verification.md#L78-L109)在合成立方体上实测：导入 `.mcmat` 失败，`.mcraft` 也失败；把 MaterialCraft 导出的单张 16 位高度 PNG 当图像导入 TextureCraft，保存重开后内嵌字节一致。这是普通贴图交接，不是可改参配方、全套通道或 Linux 实测。不要改 manifest 版本号冒充转换。
- 自研接收门槛：固定生产端与消费端两套版本，以实际生成的包验「已烘焙图可显示」「改参可重算」「换形体重新绑定网格信号」三项；高版本和缺资源作负例，只验现有接收状态不被改写。失败走显式贴图交接，单独保留源图、颜色空间、位深和通道映射。

### 源码阅读路线

| 学习对象 | 读什么 | 转成自己的验收 |
| --- | --- | --- |
| MaterialCraft：配方包与独立贴图 | [烹制与打包](https://github.com/storytold/materialcraft/blob/65f7bfd3e5f40d695d03162285879f0f8079ff6c/crates/engine/src/material_cmds.rs#L57-L115)：源图、参数、预设、输入图标识与烘焙输出并存；该交换包颜色图为 8 位 sRGB、数据图为 16 位线性。 | 图与参数可编辑、导出的贴图可独立使用、读端兼容分别验。正式导出按用途选位深，不沿用该包的默认值。 |
| MaterialCraft：依赖缓存 | [图像指纹与节点变量键](https://github.com/storytold/materialcraft/blob/65f7bfd3e5f40d695d03162285879f0f8079ff6c/crates/eval/src/cache_key.rs)及[只重算参数的读取者](https://github.com/storytold/materialcraft/blob/65f7bfd3e5f40d695d03162285879f0f8079ff6c/crates/eval/src/tests.rs#L251-L284)。 | 固定输入和参数先热跑；只改磨损参数，相关输出变化，未读该参数的支路继续命中。再只换同尺寸网格图，确认不能误用前一箱缓存。 |
| TextureCraft：笔划与撤销 | [提交／取消／脏块重合成](https://github.com/storytold/texturecraft/blob/34a196190fe2daa2f43017a0f32b254cca4836f2/crates/engine/src/painting.rs#L440-L488)、[遮罩擦除像素与旧快照断言](https://github.com/storytold/texturecraft/blob/34a196190fe2daa2f43017a0f32b254cca4836f2/crates/paint/src/commit.rs#L368-L376)。 | 空笔和 Esc 不动数据；正常笔划撤销与重做走同一进程，独立比较改前、改后和重做像素；Quick Mask 单测。 |
| TextureCraft：工程持久化 | [图层通道与遮罩分开存储](https://github.com/storytold/texturecraft/blob/34a196190fe2daa2f43017a0f32b254cca4836f2/crates/formats/src/project_file/mod.rs#L222-L249)、[工程往返测试](https://github.com/storytold/texturecraft/blob/34a196190fe2daa2f43017a0f32b254cca4836f2/crates/formats/src/project_file/tests.rs#L46-L82)。 | 正式保存后搬目录冷开，分别比对局部修正图和最终合成。冷开不要求撤销历史延续，不把最终预览一致当成编辑数据仍在。 |

先做现有双工具箱的 Roughness-only 验收：局部笔迹与程序遮罩分离，改程序参数后手绘不丢，底色与金属度逐像素不变。以上只核源码与上游测试断言，未执行测试；实际 Blender 原生画笔仍须在受管入口上独立验收。
