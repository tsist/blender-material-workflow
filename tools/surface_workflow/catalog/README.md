# Surface Catalog · 工单 09 研发接口

> 本文保留研发时的接口与示例。独立发行版请先按[根目录说明](../../../README.zh-CN.md)构建。历史审计目录、试件和内部构建脚本依赖各自工作区。命令中的工程、回执与请求路径需替换为本次真实输入。

只在 Windows Blender 5.3.0 `02f0899d78e3`、Surface Workflow 0.2.0 验证。使用 B2 已签收的蓝漆握持试件。没有插件注册、偏好安装、发布事务或公共分派改动。见实跑交接。

## 本地路径与分发限制

**本批禁止外发或入正式库。** 两份母版许可未确认，明确限制为本地技术试验。六份试件和两张预览还含本机路径。见路径审计报告。

从项目根目录执行 `python -B tools/surface_workflow/catalog/path_audit.py --run full02`。检查其他可信的同结构批次时替换批次名。工具用 `discover` 选择宿主，在临时隔离目录启动后台离线 Blender，禁用工程脚本。只读打开样件，按原回执核对摘要，不保存工程。完整 JSON、`publish_allowed=false` 和退出码 2 一起表示检查结束且拒绝发布。异常、缺报告或未知结果同样禁止发布。此命令独立运行，不拦截其他命令。

| full02 样件 | 绝对路径的弱来源条数 | 其他命中 |
|---|---:|---|
| bundle-c / bundle-revise | 各 3，B1 网格 | 无 |
| native-c / native-revise | 各 8，B1 网格 3 条，原生母版 5 条 | S 放置记录的库目录、资产文件 |
| bundle-only / native-only | 各 5，对应修订工程中的材质、节点组、图像、两份 Text | 无 |
| bundle.png / native.png | 不适用 | 各一处 PNG `tEXt.File`，指向对应修订工程 |

六份工程均无链接库。追加时 Blender 会把来源写进 `ID.library_weak_reference`。断源可用、图像已打包、解包路径相对，仍可保留本机来源。5.3.0 中该指针只读，内部文件名和 ID 名可写。改写可能影响复用匹配，修改 S 放置记录也会破坏来源核对。现有试验没有验证保持身份的清理办法，工具不清空字段、不替换二进制。

检查覆盖 `bpy.utils.blend_paths(absolute=False, packed=True)`、数据块弱来源、材质字符串属性、作者 Text 与配方 JSON 中以本地路径开头的值，以及 PNG 纯文本块。弱来源与路径清单存在重复，不累加。报告保留数据块名和路径字符串的摘要，不列完整路径。未扫描任意自由文本中的内嵌路径、二进制负载及全部图片元数据。两份母版在上述范围未命中路径，仍没有分发许可。

## 复跑

在 PowerShell 7 的项目根目录执行。需要已验 B2 原始资料、已构建的父级 `surface-core.exe`、项目原有 Rust 缓存与 Python 3.13。构建仅使用本目录的独立 Cargo 包。重复运行请保留新的批次名。

```powershell
# 从仓库根目录执行
$m = Join-Path $PWD 'tools/surface_workflow/catalog'
& "$m/build.ps1"
$run = 'test-' + [guid]::NewGuid().ToString('N').Substring(0,10)
python -B "$m/trial.py" --run $run
if ($LASTEXITCODE) { throw 'trial failed, retain the new audit folder' }
python -B "$m/verify.py" --run $run
```

`trial.py` 只接受独占审计目录下的新一级目录。所有来源变动试验只在当次新建的测试目录内做。失败时保留当次文件。成功后 `passed.json` 保存输出及预期拒绝，`verify.py` 重新读物理文件、公共回执、实例身份、断源和渲染报告并核对 `readback.json`。回读已有实测批次使用 `python -B "$m/verify.py" --run full02`。

## 通用配方

1. `catalog.accepted(release02, head_sha256)` 按外部固定的签收指针校验工作版、请求、审看、写入和回执摘要。当前只接收 cabinet / compose。调用前另跑 `surface inspect` 核实际内容。
2. `catalog.pack(new_dir, version)` 从蓝漆握持参数提取定义，忽略诊断用采样点，默认两侧均独立。丢失其他字段会因回算不一致而拒绝。目录仅含 `manifest.json` 和 `recipe.json`。返回值是清单摘要，必须另存到受信目录。请勿从待验证文件本身取得期望摘要。
3. `catalog.resolve(folder, expected_sha256, target)` 返回可送给 v2 的 `edit`。只接受上述固定文件和本地技术用途。Rust 负责清单、来源、用途、参数和绑定检查及构造操作，Python 读取常规文件、检查路径和重复键。运行时使用审计目录的 `target/release/surface-catalog.exe`。配方不依赖 B2 原路径或网络，但要在安装包中启用仍须接入运行时和许可流程。
4. `resolve.compose_request(...)` 或下列命令输出完整 JSON，只读。目标绑定样例来自试件，换件须重新指定对象、单用户网格的空 DATA 槽、UV、10 个属性、投射源和邻件。实际几何由现有 `surface plan/run` 校验及重算。缺项不自动寻找替代。纯 `surface run` 只保存 v2 原生数据，额外来源记录需经过下文的 stamp。

```powershell
$f = Join-Path $PWD 'runtime/audit/material-b3-catalog-20261217/full02'
$s = Get-Content -Raw "$f/source.json" | ConvertFrom-Json
python -B "$m/resolve.py" --bundle "$f/bundle" --expected-sha256 $s.package_sha256 --target "$f/logs/bundle-a.target.json" --file "$f/clean.blend" --expected-project-sha256 $s.fixture.candidate.sha256 --branch bundle-a
```

输出已与 A 的实际请求 比较。主入口可把请求写入新的作业目录，再调用 `blenderctl.ps1 --jobs-dir <new> surface run --request <json> --request-id <fresh>`。

## 本机特殊材质

`Trial.prepare` 为测试副本创建全新离线偏好文件，库内只有一份无分类的原生 Material 资产。这里只验证 native 路径。不要用现有注册库运行此脚本。

- 读取 `asset find-assets --profile <trial>/profile --name "B3 isolated materials" --type Material --native --blend MAT_BlueGrip_v001.blend`。传给 `catalog.placement(lookup,root,profile,master_sha256,datablock)`。逐次核对库、版本内容和原生数据块，直接转交原始 placement。
- 参见 `Trial.route("native")`。已有来源时先运行后台 `check`，确认全场唯一 S 与第一次的实际内容一致。再走 `asset use-asset`，核对位置、独立重开、目标和文件。使用 `bridge.release` 读取已放置的 S，保留资产工具写入的唯一标记及假用户，恢复原本空的 DATA 槽，返回从 S 的两份受检原生记录重建的 `compose` 参数和工作副本。只接受源图可重建的本试件。未验证任意图像、嵌套组或其他资产。
- 两路共享 `Trial.compose → Trial.stamp`。真实 `surface run` 生成独立组、Image、两份 Text、新实例和私有相对路径。stamp 仅在新候选中附加 `surface_catalog_instance_v1`，记录定义、源摘要、槽、实例、制作及取用回执摘要。S 使用 `surface_catalog_master_v1` 和原有资产来源。私有材质不带原生资产身份。以 stamp 后的冷验为准，不得将中间放置回执当作最终工程回执。
- `host.py` 是一次性隔离工人，仅用于审计目录。`Trial.host` 传入完整上下文，拒绝修改当前窗口。断源续编沿用 `surface revise`，对已确认归属于被替换版本的零用户组和两份 Text 及组内唯一旧图，仅在新工作副本中清理。未知依赖阻断。无插件手改留存并拒绝自动覆盖。
- `trial.py` 是这条固定路线的集成试验。正式接入时要由父级持有登记、幂等和源校验，禁止将 `host.py` 的内部工人任务视为公开的自由脚本接口。暂未给旧版 CLI、生产技能、GUI 或正式库增加命令。
