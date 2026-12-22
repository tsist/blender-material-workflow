# Surface Workflow 0.9.0

[英文首页](README.md) · [技能入口](skills/blender-material-authoring/SKILL.md) · [实证范围](docs/VERIFICATION.md) · [工艺 Wiki](docs/wiki/README.md)

这是以 Agent 与命令行为主的新版 Blender 材质工具。Rust 处理图层和数据，Blender 保存可编辑的原生节点与制作记录。已拆分的图层和 PBR 通道可以批量接入。也可以用程序化方式做无 UV 表面，或在合适的 UV 上混合两条路线。

## 从源码开始

使用 Windows x64、PowerShell 7、Python 3.12 或 3.13、支持 2024 版语言的 Rust MSVC 工具链、Visual Studio C++ 生成工具及 Windows SDK。实测 Rust 1.100.1。Blender 使用 5.3.0 构建 `02f0899d78e3`，EEVEE 需要可用的图形环境。

下载[完整源码](https://github.com/tsist/blender-material-workflow/archive/refs/tags/surface-v0.9.0.zip)并解压到独立目录，在根目录执行以下命令。首次编译由 Cargo 按锁文件获取依赖，已有缓存时可加 `-Offline`。

```powershell
$env:SURFACE_BLENDER = 'C:\Blender53\blender.exe'  # 改成实际绝对路径
./build.ps1 -Test
./blenderctl.ps1 discover --product surface --actions --limit 100
./blenderctl.ps1 surface describe
```

从[十图接入示例](tools/surface_workflow/README.md#从头跑一次)开始，或直接查[普通配方](tools/surface_workflow/recipes/README.md)、[程序与贴图混合](tools/surface_workflow/procedural/README.md)、[遮罩笔迹](tools/surface_workflow/strokes/README.md)和[成对审看](tools/surface_workflow/inspection/PAIR.md)。使用原件的副本和独立作业目录。验收前必须实际看图。

## 插件与技能

- 安装扩展可在侧栏取用材质、调节和导出，保留 `surface_audit` 命令。完整制作从本仓库运行。
- [技能包](skills/README.md)只安装新版材质技能，附[UV 双向交接卡](skills/blender-material-authoring/references/uv-handoff.md)。UV 展开、重排与修复交给专项流程。标准交换使用同一份定稿白模，当前限不透明、1001 单图块、每槽 64–2048 方图。
- 这是独立的 `surface_workflow` 版本线。需要旧工程时保留[旧版本](https://github.com/tsist/blender-material-workflow/tree/e33aea80c414f10c4270411995445d612dd472dd)及其作业记录。新旧请求和作业号不通用。请勿用本仓库的精简入口覆盖完整工作区。

现阶段已验证静态技术样件。小画幅 EEVEE 的细粒过滤仍有差异。游戏引擎中的压缩、缩图、性能及 3A 美术品质需要单独实测。

## 用一个合成样例试跑

完成上面的构建并准备好 NumPy 后，在仓库根目录运行 `./scripts/example_tile.ps1`。脚本在全新目录生成 512 × 256 丝纹试样，走单周期接图、双引擎重建、调参导出和新工程重开。它打印出内容包和审看目录，不改用户偏好。

在 Blender 偏好设置中选择“从磁盘安装”，选 `surface_workflow-0.9.0.zip` 并启用。3D 视图按 N → Surface → 内置材质库，选择脚本打印的 pack 目录并刷新。可以只追加，也可以在物体模式选中网格，应用到活动槽。需要独立改款时取消复用同版材质。倍率 1 恢复原信号，0 清零。面板导出生成新的完整贴图目录。

公开包包含工具、技能和合成样例方法。六款业务材质、参考图和工作场景仅保留在制作端。长期内容包可放在 Blender 用户目录下的 `datafiles/surface_workflow/builtin_library`。CLI 隔离进程使用 `$env:SURFACE_BUILTIN_LIBRARY` 指向含 `index.json` 的本地可信目录。详情见[内置库](tools/surface_workflow/tiling/README.md)、[六例反证](skills/blender-material-authoring/references/material-evidence.md)与[面板改款和 Arnold 接收](skills/blender-material-authoring/references/finish-and-receive.md)。

`discover` 显示产品版 0.9.0。`surface describe` 中的 native 版本 0.8.0 对应沿用的 Rust 核心，CLI 信封 1.0.0 是通信格式版本。

## 在 Linux x86_64 安装 Blender 5.3 扩展

用 `python3 scripts/build_release.py --output dist` 构建，在 Blender 中从磁盘安装生成的插件 ZIP。
打开 **Surface → 内置材质库**，选择可信内容包的本地绝对路径。中文和空格都可以。
追加材质时，插件把源文件复制到私有临时目录，核对清单中的摘要，再从这份副本取用，
不会改写源库。每个源文件上限 2 GiB，临时盘要有对应空间。重复取用可以保留工程中的修改。

运行 `python3 -B scripts/linux_extension/test_catalog.py -v`，再运行
`python3 -B scripts/linux_extension/smoke.py --blender /绝对路径/blender`，
可在不接触正式工程的情况下复验：安装插件、通过材质库实际应用和复用材质、
保存工程、让源库不可用、另开 Blender 重新检查节点和内嵌贴图。
这一项不代表 Windows 离线作业、Rust 材质制作、渲染、投射烘焙或跨软件交换已适配。

Linux 下的清单和缩略图也只读取已核对的普通文件副本：每个最多 8 MiB，每次刷新最多缓存 128 张缩略图、合计不超过 64 MiB。

另见[Linux 原生工具与新建材质手册](scripts/linux_native/README.md)：锁定依赖的 Rust 构建、
新建独立材质，以及仅处理数据的平铺改款请求。Windows 正式作业与已有工程上的
投射烘焙、完成导出、取回等批处理入口并未因此启用。
