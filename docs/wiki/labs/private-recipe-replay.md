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

证据级别：发布标签的源码与协议文档；未运行两款工具。MaterialCraft v0.4.1（`65f7bfd`），TextureCraft v0.6.1（`34a1961`）。两者代码均为 MIT 或 Apache-2.0，素材许可按各自 ATTRIBUTION 核对。此对照不增加 Blender 插件的运行依赖。

- [写入端](https://github.com/storytold/materialcraft/blob/65f7bfd3e5f40d695d03162285879f0f8079ff6c/crates/engine/src/material_cmds.rs#L57-L115)将已烘焙贴图、SBS 源图、类型化参数、预设及输入图标识写入 `.mcmat`。这个交换包的颜色图是 8 位 sRGB PNG，数据图是 16 位线性 PNG；独立贴图导出有自己的设置。它不是 Adobe SBSAR，不能假设任意 SBS 保真。
- [接收端](https://github.com/storytold/texturecraft/blob/34a196190fe2daa2f43017a0f32b254cca4836f2/docs/control-protocol.md#L323-L346)用已烘焙贴图建立填充层；桌面联动按当前纹理集分辨率把同名网格贴图和可调参数另交独立 CLI 重算。把「已有贴图能显示」「改参可重算」「换形体后用新网格信号」作三个验收项。浏览器中的参数只读，不能当联动通过。[功能说明](https://github.com/storytold/texturecraft/blob/34a196190fe2daa2f43017a0f32b254cca4836f2/docs/features.md#L69-L76)
- 未来做独立对照时，先测把手粗糙度一笔补、一笔擦、撤销和重做、改程序参数、另存移位冷开；逐像素验底色和金属度不变。另测同一配方在两种箱体上的 AO／曲率重绑，缺图或错 ID 作为反例。用对应发行版的命令清单，不把开发分支才核实的 `mask.export` 算进 v0.6.1，也不把外部工具通过算作 Blender 原生画笔通过。
