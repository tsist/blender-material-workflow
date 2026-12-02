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
