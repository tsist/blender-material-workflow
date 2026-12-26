# Blender Surface 材质技能 0.10.0

本包适配 Surface 0.10.0，提供 [blender-material-authoring](blender-material-authoring/SKILL.md) 和[版本清单](manifest.json)。可将 `blender-material-authoring` 整个目录复制到宿主的技能目录。已有同名技能时先比较改动，保留本地版本。公共 CLI、制作方法论、UV 与资产管理技能由各自仓库维护。

运行示例需要配套的 Surface 仓库及其运行环境。请在仓库根目录使用 PowerShell 7，按[公共入口](blender-material-authoring/references/public-cli.md)检查 Blender 路径和动作。技能可单独安装，命令仍从仓库根执行。图像尺寸检查脚本另需支持 Pillow 的 Python。

建议先读[UV 双向交接卡](blender-material-authoring/references/uv-handoff.md)，再选[普通接图](blender-material-authoring/references/cli-projection-and-handoff.md)或[程序化与混合表面](blender-material-authoring/references/procedural-pbr.md)。模板中的 `C:/SurfaceDemo/`、摘要占位符、示例对象、槽位、UV、面属性和机位都要按实际工程改填。包内不含示例工程、贴图或外部服务账号。

独立平铺材质请从[案例与反证](blender-material-authoring/references/material-evidence.md)开始。配套源码仓库内的 `scripts/example_tile.ps1` 可以生成本地试用包。[改款与外部接收](blender-material-authoring/references/finish-and-receive.md)附原始与改款清单、只读校验、Arnold 接线和取用步骤。`tile_fields.py` 需要 NumPy。`tile_variant.py` 和 `tile_fields.py` 均需在配套仓库根目录运行。`check_finish.py` 使用 Python 标准库。

实证范围为 Windows Blender 5.3.0 和静帧材质。目标游戏引擎的切线约定、纹理压缩、缩小采样、性能和动态闪烁需在实际项目复核。

只改一块砖、一层覆盖物或一组相联信号时，先读[分件改款](blender-material-authoring/references/tile-author.md)。在已构建的配套源码根目录运行 `python -B scripts/example_author.py --exercise`，可从零生成跨缝圆章，检查隐藏与复原。技能包自身不含后台或样例工程。
