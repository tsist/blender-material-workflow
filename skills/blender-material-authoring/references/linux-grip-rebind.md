# 在新的 Linux 工程中把握持材质换到另一件网格

适合：原件使用可识别的原生 Surface 握持材质，已经有面角笔划、保护区域和固定修正；新件的几何和 UV 变化有逐面对应关系。**这不是通用的跨 UV 彩色贴图烘焙。** 旧 Windows 的文件共享锁、运行中作业、收据不能搬到 Linux 继续。

只处理受信的本地静态网格文件。单个输入工程不超过 128 MiB；每个目标至多 8,192 个顶点、4,096 个面，通道图不超过 512×512；只收明确的一一对应或原三角面按重心完整分成三片的映射。要求原握持绑定、真实记录、UV、面角、变换和每个固定值实际匹配。不是任意角色、节点组、动画、未知图表或从文件名猜对应。

## 建立、查看与中断后继续

1. 先确定供体和接收件的对象名与材质槽。先运行只读准备：用 `surface.grip-local-prepare.v1` 明确两个原工程、各自摘要、对象与槽、目标已登记的 grip 配置、由制作方给出的面角对应关系（含摘要）和新材质名称。使用 `grip-rebind-prepare` 另存一个新的 JSON；不保存两个源工程、不输出模型、不自动猜面角。它会用实际作者与目标模型读出三项缺失的身份信息，再用原生程序检查图表。返回的 `expected_sha256` 与新 JSON 可直接给下一条命令。若已有可信原生记录，也可以准备 `surface.grip-local-transfer.v1` 请求，写明两个不同的工程、原始摘要、目标 grip 配置、明确的世界/UV 变换和逐面角映射、图表摘要以及新材质名。
2. 在你自己可写的私有目录里选一个**尚不存在**的作业目录。用同一源码版的真实 `surface-core`、`surface-rebind` 和固定 Blender。其路径和摘要由你认可的安装提供，绝不从模型文件里执行命令：

```sh
./blenderctl surface-local grip-rebind-prepare --request "$PREP" --expected-sha256 "$PREP_SHA" --output "$REQUEST" --blender "$BLENDER" --blender-sha256 "$BLENDER_SHA" --core "$CORE" --core-sha256 "$CORE_SHA" --rebind "$REBIND" --rebind-sha256 "$REBIND_SHA"
# 将 prepare 实际返回的 expected_sha256 用作 REQUEST_SHA。
./blenderctl surface-local grip-rebind-new --job "$JOB" --request "$REQUEST" --expected-sha256 "$REQUEST_SHA" --blender "$BLENDER" --blender-sha256 "$BLENDER_SHA" --core "$CORE" --core-sha256 "$CORE_SHA" --rebind "$REBIND" --rebind-sha256 "$REBIND_SHA"
./blenderctl surface-local grip-rebind-status --job "$JOB"
./blenderctl surface-local grip-rebind-recover --job "$JOB" --expected-state "$LAST_VERIFIED_STATE"
```

3. 状态查询只列已经完整写好的步骤。执行中可以看进度，但同一时间只能有一个进程写这份作业。可以指定 `--stop-after`；如果 Blender 被打断，先查上次完整状态，再用该状态返回的摘要继续。已写了一半的步骤会移开保留，不覆盖原件、不混入最终结果。
4. 只有最后一个步骤实际重新打开了工程，才会返回最终候选与其摘要。取新工程检查材质与保护区；它并未自动获得艺术验收或入库。原工程一直不改；作业登记后用自己的只读快照，不能用此功能挪用另一份作业或换包继续。

公开样件从原件的 12 个三角面换到新件的 36 个；原图 64×64，目标 96×64。实际写出 4 张非空中间图后强行中断，原先已完成的 27 个文件未变，恢复后的 7 张真实通道与不中断的基准逐字节相同。这里的通道为接触、保护区、覆盖、基础权重、最终权重和加／减笔划，不要把它们叫作法线或 AO。[实际命令与中断复测](https://github.com/tsist/blender-material-workflow/actions/runs/51500086568)。
