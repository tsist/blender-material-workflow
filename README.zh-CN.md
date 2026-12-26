# Surface Workflow 0.10.0

[英文首页](README.md) · [技能入口](skills/blender-material-authoring/SKILL.md) · [实证范围](docs/VERIFICATION.md) · [工艺 Wiki](docs/wiki/README.md)

这是以 Agent 与命令行为主的新版 Blender 材质工具。Rust 处理图层和数据，Blender 保存可编辑的原生节点与制作记录。已拆分的图层和 PBR 通道可以批量接入。也可以用程序化方式做无 UV 表面，或在合适的 UV 上混合两条路线。

## 从源码开始

使用 Windows x64、PowerShell 7、Python 3.12 或 3.13、支持 2024 版语言的 Rust MSVC 工具链、Visual Studio C++ 生成工具及 Windows SDK。实测 Rust 1.100.1。Blender 使用 5.3.0 构建 `02f0899d78e3`，EEVEE 需要可用的图形环境。

下载[完整源码](https://github.com/tsist/blender-material-workflow/archive/refs/tags/surface-v0.10.0.zip)并解压到独立目录，在根目录执行以下命令。首次编译由 Cargo 按锁文件获取依赖，已有缓存时可加 `-Offline`。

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

## 试着去掉跨缝圆章

![放大检查选区。橙色标出每个周期内将一起变化的圆章，左右两边属于同一件。](docs/images/enamel-selection.png)

在 Blender 中从磁盘安装并启用 `surface_workflow-0.10.0.zip`。点选在插件内完成，检查和生成需要上面构建好的同版源码。用设置过 `SURFACE_BLENDER` 的同一 PowerShell 窗口运行下列命令。

```powershell
python -B scripts/example_author.py
& $env:SURFACE_BLENDER
```

1. 打开脚本打印的原版 `author.blend`。三维视图按 N，进入 **Surface → 当前创作材质**。按名称选 **Orange disk**，或用“在图上点选”点击左右任一半圆。按 R 可切换到 3×3 看拼接。
2. 取消“显示此层”。选择独立工作目录和本仓库的可信后台 `blenderctl.ps1`。点“高亮并检查范围”，再“放大检查选区”，核对两边的橙色高亮。
3. 点“按此范围生成独立候选”。另开新文件，原来被圆章遮住的乳白色波纹应当连续。要复原，在新文件中按名称选中圆章，勾选显示并再次生成。沿用同一工作目录，可用“找回最新”取回路径。

运行 `python -B scripts/example_author.py --exercise` 可在新目录中自动测试隐藏和复原。每版都有完整贴图、清单和 `USAGE.md` 接线说明。所有重复周期同步改变，需有可识别分层和原始底材。普通成品保留原有调节功能。详见[分件改款](skills/blender-material-authoring/references/tile-author.md)。

## 生成丝纹材质并试用内置库

完成上面的构建并准备好 NumPy 后，在仓库根目录运行 `./scripts/example_tile.ps1`。脚本在全新目录生成 512 × 256 丝纹试样，走单周期接图、双引擎重建、调参导出和新工程重开。它打印出内容包和审看目录，不改用户偏好。

在 Blender 偏好设置中选择“从磁盘安装”，选 `surface_workflow-0.10.0.zip` 并启用。3D 视图按 N → Surface → 内置材质库，选择脚本打印的 pack 目录并刷新。可以只追加，也可以在物体模式选中网格，应用到活动槽。需要独立改款时取消复用同版材质。倍率 1 恢复原信号，0 清零。面板导出生成新的完整贴图目录。

公开包包含工具、技能和合成样例方法。六款业务材质、参考图和工作场景仅保留在制作端。长期内容包可放在 Blender 用户目录下的 `datafiles/surface_workflow/builtin_library`。CLI 隔离进程使用 `$env:SURFACE_BUILTIN_LIBRARY` 指向含 `index.json` 的本地可信目录。详情见[内置库](tools/surface_workflow/tiling/README.md)、[六例反证](skills/blender-material-authoring/references/material-evidence.md)与[面板改款和 Arnold 接收](skills/blender-material-authoring/references/finish-and-receive.md)。

`discover` 显示产品版 0.10.0。`surface describe` 中的 native 版本 0.8.0 对应沿用的 Rust 核心，CLI 信封 1.0.0 是通信格式版本。
