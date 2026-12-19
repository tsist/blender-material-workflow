# Surface Workflow 0.8.0

[英文首页](README.md) · [技能入口](skills/blender-material-authoring/SKILL.md) · [实证范围](docs/VERIFICATION.md) · [工艺 Wiki](docs/wiki/README.md)

这是以 Agent 与命令行为主的新版 Blender 材质工具。Rust 处理图层和数据，Blender 保存可编辑的原生节点与制作记录。已拆分的图层和 PBR 通道可以批量接入。也可以用程序化方式做无 UV 表面，或在合适的 UV 上混合两条路线。

Linux x86_64：[编译原生工具，生成分层材质并冷重开核验](scripts/linux_native/README.md)。

## 从源码开始

使用 Windows x64、PowerShell 7、Python 3.12 或 3.13、支持 2024 版语言的 Rust MSVC 工具链、Visual Studio C++ 生成工具及 Windows SDK。实测 Rust 1.100.1。Blender 使用 5.3.0 构建 `02f0899d78e3`，EEVEE 需要可用的图形环境。

下载[完整源码](https://github.com/tsist/blender-material-workflow/archive/refs/tags/surface-v0.8.0.zip)并解压到独立目录，在根目录执行以下命令。首次编译由 Cargo 按锁文件获取依赖，已有缓存时可加 `-Offline`。

```powershell
$env:SURFACE_BLENDER = 'C:\Blender53\blender.exe'  # 改成实际绝对路径
./build.ps1 -Test
./blenderctl.ps1 discover --product surface --actions --limit 100
./blenderctl.ps1 surface describe
```

从[十图接入示例](tools/surface_workflow/README.md#从头跑一次)开始，或直接查[普通配方](tools/surface_workflow/recipes/README.md)、[程序与贴图混合](tools/surface_workflow/procedural/README.md)、[遮罩笔迹](tools/surface_workflow/strokes/README.md)和[成对审看](tools/surface_workflow/inspection/PAIR.md)。使用原件的副本和独立作业目录。验收前必须实际看图。

## 插件与技能

- 发行页提供只读扩展 ZIP，供 Blender 注册 `surface_audit`。完整制作在本仓库运行，无需安装扩展或改动个人偏好。独立入口只覆盖 Surface。
- [技能包](skills/README.md)只安装新版材质技能，附[UV 双向交接卡](skills/blender-material-authoring/references/uv-handoff.md)。UV 展开、重排与修复交给专项流程。标准交换使用同一份定稿白模，当前限不透明、1001 单图块、每槽 64–2048 方图。
- 这是独立的 `surface_workflow` 版本线。需要旧工程时保留[旧版本](https://github.com/tsist/blender-material-workflow/tree/e33aea80c414f10c4270411995445d612dd472dd)及其作业记录。新旧请求和作业号不通用。请勿用本仓库的精简入口覆盖完整工作区。

现阶段已验证静态技术样件。小画幅 EEVEE 的细粒过滤仍有差异。游戏引擎中的压缩、缩图、性能及 3A 美术品质需要单独实测。
