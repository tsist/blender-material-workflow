# Surface 公共入口

从配套仓库根目录运行 PowerShell 7。首次使用按仓库说明准备 Python 和 Rust MSVC，执行 `./build.ps1` 构建原生程序，再调用材质命令。目标宿主为 Windows Blender 5.3.0（构建 `02f0899d78e3`）。使用仓库默认 `runtime` 目录中的 Blender，或在当前会话通过环境变量 `SURFACE_BLENDER` 指向实际的 `blender.exe`。技能目录可以独立存放。

```powershell
# 使用自备宿主时，先按实际安装位置改填并取消下一行注释
# $env:SURFACE_BLENDER = 'C:/SurfaceDemo/Blender/blender.exe'
$ctl = './blenderctl.ps1'
& $ctl discover --product surface --actions --limit 100
& $ctl surface describe
& $ctl surface inspect --help
```

Surface 同步执行。全局选项放在 `surface` 之前。按动作帮助准备输入。先确认工作副本来源，再将实际摘要与独立保存的可信值比对。以下示例使用副本和独立作业目录，请替换路径、对象和材质槽。

```powershell
$jobs = 'C:/SurfaceDemo/jobs'
$file = (Resolve-Path -LiteralPath 'C:/SurfaceDemo/sample/white.blend').Path
$key = (Get-FileHash -LiteralPath $file -Algorithm SHA256).Hash.ToLowerInvariant()
$object = 'Body'
$slot = 0
& $ctl --jobs-dir $jobs --timeout 600 surface inspect $file --expected-sha256 $key --object $object --slot $slot
```

- `inspect` 校验工程摘要。`tile-author`、`tile-bake`、`tile-finish`、`tile-direction`、`tile-retrieve` 和以下请求型命令均使用请求文件的原始字节摘要。`recipe`、`procedural`、`strokes`、`assembly-export`、`assembly-receive`、`inspection`、`revision-check`  适用同一规则。请求内部另填工程、图像或清单摘要。使用 UTF-8 JSON、绝对路径和 64 位小写 SHA-256。修改文件后重新核对。
- 普通批次由 `recipe` 生成请求，再用同一作业目录、请求及请求号执行 `batch-plan` 和 `batch`。中断后先用 `batch-status` 查登记状态，核实原进程已结束再按提示恢复。单件与换件分别使用各自的状态和恢复动作。详见[制作与返修](cli-projection-and-handoff.md)。
- 核对输出身份、独立重开回执和[审看实图](acceptance-and-delivery.md)。`portable` 和 `portable-check` 只处理本机验证用的材质副本。技能包的分发与制作资产的使用许可分别核对。
