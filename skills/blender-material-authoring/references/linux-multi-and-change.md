# Linux：一次给多个对象上材质，或核对两版贴图

先确认使用的是包含相应命令的源码版和 Blender 5.3，再看 `./blenderctl surface-batch --help` 或 `./blenderctl surface-local revision-maps-check --help`。技能包不自带原生二进制文件。始终使用新输出；艺术效果、正式工程和用户验收另算。

## 多个对象共用一批

同一个已打包的静态工程内，有几个不同网格要分别使用普通程序层材质时，选择 `surface-batch`。每个对象只能占一次，目标是第 0 个未赋材质的槽，且每份新材质都要有不同的名称。声明范围是 2 至 8 个对象；目前真实检查的是两个。不要用它覆盖已有材质或处理外图、握持区、关联库和动画工程。

1. 为本批新建一个权限为 0700 的空目录。准备 `surface.compose-batch.v1` 请求，写明源工程路径和摘要、按顺序列清对象、槽和普通程序层做法；源工程和请求都放在作业目录之外。
2. 用 `surface-batch --jobs … --core … --blender … plan 请求文件 请求摘要` 检查全部目标；固定同一套二进制、源码和输入后，才用 `advance 当前状态摘要 --max-steps 1` 做第一件。
3. `status` 区分正在做的对象、已经核过的中间工程和唯一的最终工程。需要分次执行时，可用 `prepare-next` 记录下一步；用 `resume 当前状态摘要 --max-steps 数量` 从已经核实的工程接着做。底层写盘本身损坏或输入被改动时不能在旧文件上强行续跑。
4. 只有每个对象都完成、最终副本重新打开并核对材质与节点后，才取 `final.candidate`。它仍不是用户的艺术验收或正式入库。[实际两个对象及暂停恢复](https://github.com/tsist/blender-material-workflow/actions/runs/51496354607)。

## 两版贴图：哪些像素变了，禁改区有没有被碰

使用 `surface-local revision-maps-check`。输入为同一白模、两个不同的作者工程、各自导出的 `surface.assembly.v1` 清单和实际贴图。另备 `surface.revision-maps.v1` 请求，列清允许变化的对象、槽及通道，以及可选的 8/16 位灰度保护图。任一非零保护值都不得被改动；坐标原点在左下。可检查 64–2048 像素的有界标准交换图，不是 4K 校验。

命令需要 `--request`、`--expected-sha256`、`--blender`、`--core`、`--output`。所有源图应保留；输出是先前不存在的 JSON 报告。实际比较像素、保护区和未声明变化的文件，另开 Blender 核对白模和两版作者工程的网格、UV 和目标面槽。不用这个报告证明贴图一定由这个节点图烘焙，也不用它判断画面好不好看。[实际两版及独立图像和 Blender 检查](https://github.com/tsist/blender-material-workflow/actions/runs/51497741430)。
