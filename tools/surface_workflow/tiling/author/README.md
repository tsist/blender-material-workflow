# 平铺材质分件改款

面向 Windows 本地 Blender 5.3。保留原有 Surface 入口。调用前检查 `blenderctl.ps1 discover --product surface --actions --limit 100` 和 `blenderctl.ps1 surface describe`。创建、改款需已构建的本机核心（`tile_author = 1`）。在配置好 Rust MSVC、Python 和 PowerShell 7 的仓库根目录用 `./build.ps1 -Test` 按锁文件构建并运行原生测试。依赖已缓存时可用 `./build.ps1 -Test -Offline` 完全离线构建。宿主依赖已有 Blender Python、NumPy 与项目运行时，不在扩展 ZIP 内分发原生核心。请设置 SURFACE_BLENDER 后从同一环境启动 Blender，或使用仓库默认的 Blender 路径。

[制作者操作示例与限制](../../../../skills/blender-material-authoring/references/tile-author.md) · [原生接收示例](../../../../skills/blender-material-authoring/references/finish-and-receive.md)

## 数据职责

1. `contract.py` 是侧栏和后台共用的纯数据定义。作者记录 `surface.tile.author.v1` 在材质引用的 Text 内。Text 通过 ID 属性指向内嵌 PNG。图像按原字节 SHA-256 去重，路径为占位引用，不可用于指定程序或回写外部文件。记录只认已注册实例。网格坐标按 PNG 左上原点向右、向下计，UV 按左下原点向右、向上计。
2. `runtime.py` 按工作根、工程 ID 与分支保存最新修订，`engine.py` 固定源码、宿主与原生核心身份。锁保护同分支的比较与写入，目录原子改名后提交版本记录。计划只锁定一次操作，不能代替工程。一次导入多个过往版本时，给历史试验显式指定独立分支。工作根丢失后不能推断其他机器的最新版本。手调过的源副本须显式传递其原生倍率。
3. `host.py` 在隔离进程打包和重新载入。只支持单材质、单预览网格、无链接的创作副本。额外场景设置和自制预览几何不随改款搬运。若要保留用户场景，应另存并将完成的独立材质追加回目标资产。
4. `masks.py` 先扣除逐通道上覆区域，再按 `wet.py` 给出的累计支撑半径分别扩张。原生 `native/src/tile_author.rs` 逐行比较 PNG 原码值、校验硬边遮罩并按层序合成。普通底色在 sRGB 和线性间转换，原始数据图维持线性。湿润模型只重算有界的局部外观，真值需另行标定。它不求三维流动或全局水量。
5. 生成后检查未乘倍率的原图。若继承倍率，则和旧工程按相同倍率导出的完整图额外比较。当前值整套导出为 `surface.finish.maps.v1`，同时提供与该清单相符的 `USAGE.md` 接线说明，可以交给 `tile-finish`。单项差异包只供内部检查，不提供整套说明。成品不带 Text、内嵌底材或作者预览球。

## 请求与响应

全局参数在命令组前。请求文件为本地 JSON，摘要使用小写 SHA-256。当前版本不在用户窗口内重建。

```powershell
& ./blenderctl.ps1 --compact --jobs-dir $jobs --timeout 1800 surface tile-author --request $file --expected-sha256 $hash
```

所有请求均包含 `schema="surface.tile.author.v1"` 与以下 `op`。下表为额外字段。

| 操作 | 必需 | 可选 | 读取结果 |
| --- | --- | --- | --- |
| create | spec | 无 | author、author_sha256、revision、manifest、manifest_sha256 |
| inspect | source | 无 | editable、record、gains、controls。普通成品给出不可编辑原因 |
| plan | source、revision、edit | branch、inherit、expect | preview、allowed、channels、plan、plan_sha256 |
| build | plan | 无 | 新作者文件、全图、检查、父修订、完整包与计划摘要 |

`source` 与构建请求中的 `plan` 是 `{path,sha256}`。同一操作只改一层。普通制作中，目标层的显示状态用 `{id,enabled}`，色调用 `{id,gain:[R,G,B]}`。基准图不反复乘。可选的 `expect` 按通道给出最小变动量及 PNG 样点。省略时保护区仍严格检查，目标内容是否正确需另外验。空保护区、单像素假变化、错误版本、未知字段和不一致的配方会失败。成功也不自动代表美术签收。

## 适用边界

- 普通矩形的两轴各 64–8192 像素，总量不超过 33,554,432 像素。湿膜最多 8,388,608 像素。每张图最大 160 MiB，去重后输入最多 2 GiB。1–128 层，网格最多 4096 个单元。遮罩只接收包含 0 和 255 两种值的 L8 PNG。
- 已烘入图像的旋转只做来源记录。网格定位支持整数像素的两轴周期平移，未提供自由镜像、自动相位估计、画图分层或任意对象的唯一实例投射。湿润输入要求 RGB 底色、灰度金属度与粗糙度、灰度 16 位高度。开关联动组使用两套完整对应图，不能任意重排。
- UI 直接读已有工程和图像。改款执行仅使用制作者手动选择的本地后台。当前会话选择不会由打开的工程指定。每次计划单独写请求，同一工作目录共用版本信息。安装扩展、写正式库与对外发布各自独立。
- 离线使用只需成品包。候选库测试通过 `tile-retrieve` 的成对可选字段 `candidate_root` 和 `index_sha256` 指定独立物理副本。找不到时禁止回退。默认请求仍使用原库。

维护测试见 [作者合同与事务](../../tests/test_tile_author.py)、[湿膜与物理标定](../../tests/test_tile_wet.py)、[候选库隔离](../../tests/test_tile_retrieval.py) 及 [命令行](../../../blenderctl/tests/test_surface_cli.py)。
