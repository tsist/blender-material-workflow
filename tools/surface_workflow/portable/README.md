# Surface Portable · 本地材质副本

> 本文保留研发时的接口与示例。独立发行版请先按[根目录说明](../../../README.zh-CN.md)构建。历史审计目录、试件和内部构建脚本依赖各自工作区。命令中的工程、回执与请求路径需替换为本次真实输入。

仅限本机技术验证，许可未确认，禁止发布、分发和入正式库。已接入项目公共 CLI。使用项目随附的 Windows Blender 5.3.0 `02f0899d78e3`、已构建的 `surface-core.exe` 与本模块的预览编码器。调用方须持有可信的外部摘要。

## 接口

项目调度器可用 `from surface_workflow.portable.cli import execute`。用 `execute(action, params, *, blender, jobs_dir, timeout=180)` 同步调用。宿主绝对路径来自 `discover`，限本工程对应版本。超时按子进程计算。使用独立的本地绝对作业目录。请求不接受程序路径、脚本、输出位置、发布或许可参数。调用前读取已有的 B3 签收及取用证据，取得固定的工程、配方或原生母本、取用记录和可选单材质文件摘要。

| 动作 | 输入 |
|---|---|
| `portable` | `file` 是已修订的完整工作副本，`expected_sha256` 是外部固定的文件摘要。必填 `object`、`uv`、`route`（`bundle` 或 `native`）、`definition_sha256` 和 `trace_sha256`。可选 `slot` 只接受整数 0。可成对附上 `solo` 与 `solo_sha256`，要求单材质文件的五条弱来源均指向该工作副本，图和作者数据一致 |
| `portable-check` | `manifest` 是接收目录内清单的绝对路径，`expected_sha256` 是由交付回执独立提供的清单摘要。可附加 `source_sha256`、`object`、`uv`、`route`、`definition_sha256`、`trace_sha256` 作为外部约束。无需原工程、原资产库或单材质文件 |

`definition_sha256` 对应已核实的通用清单或原生母本。对受信取用回执内的完整实例记录 `trace` 调用 `surface_workflow.jobs.digest(trace)` 得到 `trace_sha256`，包含来源、修订父实例、目标、放置和写入回执。必须从交付物之外获取摘要。模块不签名，不向外部目录查询权限。固定输入文件与摘要的可信性属于调用方，不能从未知候选自算摘要后声称其来源已认证。

成功时只取 `data.manifest` 所在的三文件目录。里面有 `material.blend`、`preview.png`、`manifest.json`。保存 `data.manifest_sha256` 供独立复验。作业回执、日志、全路径和中间图留在本机。若 `ok=false` 或缺少独立冷开证据，禁止取用。任何状态都不提供分发许可。

从项目根目录在 PowerShell 7 运行，以下变量由调用方给出本地绝对路径。

```powershell
$module = Join-Path $PWD 'tools/surface_workflow/portable'
# 首次构建或 Rust 编码器变动后才需要。只读项目缓存，独立 target，离线冻结依赖。
& "$module/build.ps1"
& ./blenderctl.ps1 --jobs-dir $jobs surface portable --params $request
& ./blenderctl.ps1 --jobs-dir $jobs surface portable-check --params $check
```

## 范围和接收方式

- 接收 B3 的 `workshop.blue-grip` 和 `workshop.case-blue` 初版定义，要求 v2 已修订私有 DATA 单槽、基材常量、512² 握持权重、双独立模式、可重放的固定值。既有颜色图、多槽、任意节点、非该类来源和未确认的手改会被拒绝。没有自动导入兼容层。
- 使用专用 UV 工具事先准备坐标。这里只读取指定层、面域、投射、邻件与作者记录，验证网格和各层摘要。接收时必须用原绑定兼容的现有几何。材质没有携带网格。仅追加材质无法使另一件不同网格满足作者记录，跨件应另走受验重绑。
- 在空白宿主用 Rust 复算版式、图层和独立绑定，逐一重放固定值，重新分配实例和族标识。只将原生材质与其依赖写入材质库文件。独立副本的 `surface_portable_local_v1` 保存上游记录与禁止分发结论，不伪装成原生资产或已发布目录成员。原工作文件和放置标记保持只读。
- Blender 直接打开此文件会提示 `Library file, loading empty scene`。材质保留假用户。在兼容工程用「文件 → 追加 → Material」选清单中的 `audit.summary.name` 并在原目标槽取用。原生节点、打包权重与作者 Text 可在无扩展环境读取。
- 本模块的 `append_material` 对新追加的私有图像分配独立路径，并核对打包路径。此步骤仅适用于本模块受管追加。手动追加不会执行该步骤。Blender 追加时会产生弱来源，可能残留本机路径。接收工程和修改版都不在原三文件清单保护范围。
- v2 `revise` 写入新材质时将原副本的限制与来源保存为作者记录中的 `local_origin`。检查、预演和独立冷开回执均可查看。新实例身份独立，禁止分发的约束继续生效。该检查不构成对其他导出或发布入口的全局拦截。
- 两种动作均以分立宿主检查文件。检查覆盖固定格式的块类型、明显路径和缓冲区尾部、Blender 弱来源、链接、受管 ID 的属性、节点文本、两份 JSON Text、权重及预览 PNG。只有绑定的 `//layers/<32位小写十六进制>/source.png` 可作图像相对路径。预览按 RGB8 重新编码，独立校验解码像素。检查不构成对任意二进制、隐写、未知编码或不可信 Blender 文件的安全认证。
- `portable` 在原工程的隔离进程内分别渲染原材质及新材质，要求像素一致。接收端 `portable-check` 不加载原几何，不重新渲染，使用固定清单核对图像、材料和编辑状态。

实测输入、可直接执行的命令与局限见本轮交接。
