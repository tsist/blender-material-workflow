# Surface 原生材质适配层

> 本文保留研发时的接口与示例。独立发行版请先按[根目录说明](../../../README.zh-CN.md)构建。历史审计目录、试件和内部构建脚本依赖各自工作区。命令中的工程、回执与请求路径需替换为本次真实输入。

适用环境为 Windows Blender 5.3.0，构建 `02f0899d78e3`。模块只在隔离的 Blender 进程中操作内存。通过宿主已配置的 `tools` 路径导入 `surface_workflow.host`。以下为集成层内部 API，未增加其他命令入口。

## 首轮操作

```python
from surface_workflow import host

material = host.build_material("喷漆钢", intake, paths, "item-a", 0.0)
report = host.inspect_material(material)
if report["issues"]:
    raise ValueError(report["issues"])
work = host.clone_independent(material, "喷漆钢 · 副本", "item-b")
host.set_strength(work, 0.5)
host.patch_mask(work, [{"x": 3, "y": 2, "value": 0.75}])
```

调用方在工作副本中完成授权检查、输入字节冻结、预算、对象与有效槽、UV、单位、实例唯一性和真实用户链检查。新材质须由调用方指派给目标，或在试件中保留假用户。宿主 API 不保存文件。调用失败时丢弃该进程内的候选状态，不继续写出。只有整体复验后才可提交。

| API | 行为与约束 |
|---|---|
| `build_material(name, intake, paths, instance_id, strength)` | 按首轮十图清单构造独立材质并校验十四路。输入路径字典由图像 ID 指向绝对路径。实际使用的图全部内嵌，分配唯一的相对释放路径。 |
| `inspect_material(mat)` | 只读，返回可序列化的字典。检查稳定节点键和实际端口连接，列出已通的路由、图像及问题。用结构摘要对照上次生成基线。存在任何问题都应停止自动写入。 |
| `strength_socket(mat)` | 返回顶层分层组的公开浮点输入，允许在试件内模拟无插件手改。 |
| `set_strength(mat, strength)` | 写入 0 到 1 的强度，包括零。如果检测到公开值已被原生手改，调用方应先明确接纳该值，再执行其它修改。此函数同步记录并在值改变时推进版本。 |
| `clone_independent(mat, name, instance_id)` | 仅接受已验证的本版材质。顶层材质和每层嵌套节点组、图像和 Text 都独立。保留同一实例内部的引用关系。新件不继承顶层资产身份、放置标记或额外自定义属性。原件保持原样。 |
| `patch_mask(mat, points)` | 仅给隔离副本调用。一次 1 至 4096 个不重复像素，`x,y` 为从左下开始的零基整数坐标，`value` 为 0 到 1，按最近 8 位码值量化，半码向上。修改 gM 的 RGB，保留 Alpha，显式打包并记前后像及摘要。使用 Blender 随附的 NumPy 批量收发像素，首次实测 2.3.4。 |

## 当前图形与通道

支持 `design/examples/intake.json` 所列十个固定 ID 及其路由。单 UV、1001、线性插值与延展、同尺寸非交错 PNG。单边上限 8192 只是拒绝超限输入的保护值，仍要先核整批内存。pC、sC 为 sRGB，其他图为 Non-Color。图像 Alpha 与 RGB 独立。pH 为 16 位，其余均为 8 位。颜色、ORM 与法线需 RGB 或 RGBA；单值图可用灰度、灰度与 Alpha、RGB 或 RGBA，取红分量。未明确含义的深度图不参与构图。

顶层 `stack` 输出 Base Color、Roughness、Metallic、Normal、AO 和 Grip Weight。AO 单独保留供观察，没有乘入基础色。漆与钢各自解码 +Y 切线法线，漆层高度以 0.5 为中点、单位差 0.0004 米叠加一次。按露钢覆盖率混合着色法线后归一。此轮未实现退化法线诊断、镜像岛或异切线基转换。抛光组按 `clamp(Strength × gM.R, 0, 1)` 将下层粗糙度混向 gR.R。仅以已提供的覆盖图为准，接触区、上游保护区、几何衰减和独立加减笔仍待实现。

## 原生读回与边界

- `mat["surface_edit"]` 直接引用非执行 JSON Text，`mat["surface_mask"]` 直接引用接入抛光组的 gM。图像的 `surface_image` 与节点的 `surface_key` 用于定位。显示名称与布局不参与结构摘要。
- `instance_id`、`revision`、`strength`、`recorded_strength`、`strength_changed` 分别表示实例、局部修订、真实输入值、记录值和未接纳的手改。浮点值按 Blender 读回精度记录。合法强度手改会单列为变更。断线、驱动或动画、结构偏差、内嵌数据不完整、未打包的脏像素均应检查 `issues`。
- `routes` 由已保存的 RNA 链接路径判定。各路插口与语义设置还需结合 `issues`、`structure_sha256` 和独立采样一起判断。结构摘要覆盖本版节点类型、稳定身份、连线、关键运算属性、图像解释和未连接的有效输入默认值，不含公开强度。它不用于任意 Blender 图的等价性认证。
- `images[id]` 提供 `packed`、`size`、`colorspace`、`bits` 和内嵌 PNG 的 `sha256`。`pixels_sha256` 汇总各图内嵌字节摘要，用于同一次交接的稳定比较。不同编码即使解码相同也可能得到不同值。应另核修改点及邻域的真实解码像素。
- 原生追加可能把相对路径展开为本机绝对路径。独立化会重新分配各图的相对路径。交付仍需独立检查内嵌和外部依赖。普通原生复制会共享可写资源，不能替代独立化。
- 遇到陌生图形变化，本轮保留现场并拒绝相关自动写入。局部冲突合并、关联升级、历史撤销和跨模型重投不在本 API 范围。

## 离线复验

测试目录为 `C:/SurfaceDemo/runtime/audit/material-b-host-20261217`。从该目录用项目指定 Blender 可执行文件，分别在新后台进程运行以下参数。把 `host_new` 统一换成未占用标识。测试只生成合成件。

```text
--background --factory-startup --disable-autoexec --offline-mode --python-exit-code 1 --python ./test_surface.py -- make host_new
--background --factory-startup --disable-autoexec --offline-mode --python-exit-code 1 --python ./test_surface.py -- bring host_new
--background --factory-startup --disable-autoexec --offline-mode --python-exit-code 1 --python ./test_surface.py -- cold host_new
--background --factory-startup --disable-autoexec --offline-mode --python-exit-code 1 --python ./test_signals.py -- host_new
```

前三步带四种 gM 编码测试追加、独立化、公开值手改、零值、边角像素、冷开、第三件与拒绝用例。最后一步不导入本插件，单独追加材质，临时用自发光读出五路分层信号，检查三档强度下的 16 位 Cycles 输出。仅验证固定平面和测试采样值。
