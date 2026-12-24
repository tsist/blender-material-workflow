# Linux 静态多物体标准贴图交换

适配的是独立的新输出工作流程，不是 Windows 受管作业的授权或替代锁。先保护作者工程和可信白模；两份文件需独立保存、局部文件系统直达、可明确固定原始 SHA-256。此流程不改作者或白模，也不覆盖已有输出。

## 适用范围与输入

- 当前接口限于无修改器、静态单场景、单位米、内置 OCIO、独立局部 Mesh/Empty、全覆盖的 1–4 个已分配 DATA 材质槽，指定真实命名 UV。贴图限 64/128/256/512 像素的正方形，具体实测样例见下文。UV、网格、父级、世界矩阵、集合须在作者与对应白模一致；不接受随意重拓扑。
- 材质必须是当前两套实际工具共同支持的直接、静态、原生 Principled 和打包 PNG 图像；不凭空推断复杂图层或未知通道。本版不支持部分槽交付、独立高度层、4K 整件、动画、复杂修改器、外链或受管发布。
- 建立私有的新输出目录，指定已经核验的 Linux Blender 5.3 和此版本构建的 Linux `surface-exchange` ELF。所有输入均以明确且经核实的文件摘要固定。

## 导出

将请求保存为 JSON，填入实际路径和摘要（下例只说明字段）。

```json
{"file":"<作者工程绝对路径>","expected_sha256":"<实际摘要>","white":"<白模绝对路径>","white_sha256":"<实际摘要>","resolution":128,"targets":[{"object":"<物体1>","slot":0,"uv":"<真实UV名>"},{"object":"<物体2>","slot":0,"uv":"<真实UV名>"}]}
```

```bash
./blenderctl surface-local assembly-export-new --request "$request" --expected-sha256 "$request_sha" --blender "$blender" --exchange-core "$exchange" --output "$new_zip"
```

应返回 `coverage=all_mesh_faces`、源/白模未改和新 ZIP 的 SHA-256。请验证实际 ZIP 完整性：白模副本、原版 `surface.assembly.v1` 清单、真实按槽烘焙形成的标准 PNG16、层级记录，以及单独的 `slotNNN.zip`。最后一类是已有单槽工具抽取的原生材质图和原始PNG字节，作为原始可编辑资料和追溯依据；它与标准图扁平化交付是两份不同的数据。

## 独立接收

把完整 ZIP 移到新目录。另保留可信 ZIP 摘要，按真实接收路径创建新请求：

```json
{"schema":"surface.local-assembly.v1","package":{"path":"<收到ZIP的绝对路径>","sha256":"<导出时可信摘要>"}}
```

```bash
./blenderctl surface-local assembly-receive-new --request "$receive_request" --expected-sha256 "$receive_request_sha" --blender "$blender" --output "$new_blend"
```

核对 `independent_reopen=true`、`coverage.domain=all_mesh_faces`、图像包及目标槽。标准接收器不需要作者工程、原始 PNG 或单槽原生库才能重建，因为标准图已经包含本次支持的物性；如需继续编辑原生分层，请从保留的原始资料回到作者流程。接收方核对可信声明与实际白模一致，不冒充作者身份或用户认可。

## 实际已验证范围

在 Ubuntu 24.04 的固定 Blender 5.3.0 build 02f0899d78e3 上，用真实两个有共同父级、各自子集合的物体和三个已用材质槽，完成原标准导出、Linux Rust 编码/解码、新 ZIP 搬移、作者侧文件移开、独立重建与再次打开。每槽四张原图合计12张逐字节保留，另有12张标准PNG16。两个物体世界位置和原 UV/几何/层级一致；同机位 Cycles 两张实图的 RGB 平均绝对误差约 0.00000716（归一化）。错误摘要、篡改内图、路径穿越、已有输出覆盖实际被拒绝。

[具体实测及附件](https://github.com/tsist/blender-material-workflow/actions/runs/51496995653)。这只是绑定该候选的受限静态新输出 Linux 验证，不代表任何未测项目、多槽极限、Windows 受管权限、外部引擎、正式素材或发布通过。
