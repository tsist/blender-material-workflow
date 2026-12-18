# 握持区换件重绑 · 独立研发模块

> 本文保留研发时的接口与示例。独立发行版请先按[根目录说明](../../../README.zh-CN.md)构建。历史审计目录、试件和内部构建脚本依赖各自工作区。命令中的工程、回执与请求路径需替换为本次真实输入。

早期实物试验使用 Surface Workflow 0.2.0 的候选，见交接。当前换件入口由 [transfer](../transfer/README.md) 调用，依赖当前 `studio`、`grip`、`lineage` 和已构建的 `surface-core.exe`。本模块的 Rust 进程只接收数据，独立构建。

## 复跑

在项目根目录运行。构建仅使用项目已装的 Windows MSVC 工具链及已锁定的本地包，首次将已有 registry 复制到 `native/target/cargo-home`。不要并发构建本包。

```powershell
$mod = 'C:/SurfaceDemo/tools/surface_workflow/rebind'
pwsh -NoProfile -File "$mod/build.ps1"
if ($LASTEXITCODE) { throw 'rebind build failed' }
Get-FileHash -LiteralPath "$mod/native/target/release/surface-rebind.exe"
```

运行时 `rebind.REBIND` 固定指向本模块的 `native/target/release/surface-rebind.exe`。计划中的 `engine_sha256` 必须与实际程序一致。重新编译后若摘要改变，请核验原始输入，另建新计划与请求，再用新请求号运行。原有 B3 的 `proof.py` 和 `fixture.py` 保留为历史试验脚本，仍引用旧构建目录，当前复验使用 `transfer/proof.py`。

## 给调度层的接入点

只在工厂后台、离线、禁自动执行、受控路径的独立进程使用 `host.py`。一个阶段用一个全新目录。调用端固定源和目标 SHA、身份、修订、映射和引擎摘要，负责权限、路径校验、唯一写者、失败隔离和最后签收。不能把任意 .blend 或外来 JSON 里的自报摘要当作可执行授权。函数不注册插件、不开窗口。受信模块搜索路径根为 `C:/SurfaceDemo/tools`。

1. 首次制作要在实际落笔时保留记录。见 [fixture.setup](fixture.py)。`host.contract(obj,slot,spec)` 的规范 JSON 记录在对象 `surface_grip_contract`，明确有效槽、UV、锚和字段。用 `host.write_log(obj,studio._extract(obj,slot,spec),events,provenance)` 记录已落实在属性上的笔序，存为独立私有 Text 引用和摘要。每笔含唯一 id、op 为 add/erase、faces 为 {face,values:[v0,v1,v2]} 列表。语义是按序替换对应平面的三角面角浮点三元组，底值 0。重叠时各平面内后写生效，两个平面按 grip 的规则合成。只有栅格而无日志时不能逆推笔序。
2. 公共入口 `surface run --request ... --request-id ...` 生成并复开 v2 候选后，另起 Blender 打开它，调用 `host.snapshot(root, {"object":name,"slot":slot,"receipt":data["receipt"]})`。用真实图、作者记录、几何和打包图重算并核对。冻结 `snapshot.json` 及其对应的工程、七张原始 R8 图。用本次冻结结果构造计划。见 plan.json。
3. 另起 Blender 打开接收件。传入计划中的 `target`，使用明确的空有效槽、真实接触区、禁区和本件覆盖信号，以及全空的独立加减笔属性。新件的契约须已由现场检查确认。用 `host.preflight(root,plan)` 只读检查，返回 ready 或带原因、原档及待重绑表的 blocked。调用 `host.transfer(root,plan)` 时会重新核对。未证对应只写 pending.json，不保存接收件、不造执行请求。工具、文件或摘要失效可能直接抛异常，保留源快照，放弃该进程全部临时结果。
4. `transfer` 成功只代表 staged。它生成 `prepared.blend`、`compose.request.json` 和 `staged.json`。静态网格属性与原生材质分两步写。在私有 jobs 目录对 compose.request.json 执行公共 `surface run`，然后按 `staged["next_edit"]` 的 edits 和 upgrades 调用 [revision](./__init__.py) 组装下一份请求，再执行 `surface run`。每次读实际 receipt 并核对状态和候选摘要。中间的 compose 仅恢复继承基准，尚未固定零值，禁止发布或当成交付。
5. 核对恢复请求的 `request_id`、`job_id` 及完整回执摘要，保留本次事务返回的 `receipt_sha256`。在独立进程对最终候选调用 `host.snapshot`。该函数返回刚写入的快照摘要，驱动通过本次子进程的标准输出取得唯一的 `SURFACE_REBIND_SNAPSHOT` 行，用该摘要读取快照。调用 `validate_final(donor, staged, fresh, restore_receipt_sha256=receipt_sha256, fresh_sha256=worker_sha256)`。两个预期摘要必须分别来自恢复事务和冷开进程，不能从送验快照推算。函数核对回执、冷开快照、目标身份、权重及磁盘上的候选工程，返回的 verified 结果包含工程路径和三个摘要。只有该候选可以进入外层观察、签收，后续使用前仍需验工程摘要。

端到端调用示范见 [proof.py](proof.py)。工作流采用独立新分支，未做跨两个请求的公共原子事务。正式接入时需把两个子请求放在同一父计划的冻结和签收范围内，再把本模块代码和二进制摘要加入 engine 约束。

在项目根目录运行 `python -B tools/surface_workflow/rebind/check_final.py`，可只读复验原 proof04。旧批次尚无进程返回的快照摘要，测试固定已复核的历史快照和回执摘要。反例只改内存，覆盖旧件回执混入、快照几何改变、两份摘要均自洽但实际工程指错三种情况。

## 对应证据

`native/src/lib.rs` 暴露 `execute(serde_json::Value)`。独立可执行文件 stdin 收一个 UTF-8 对象，限制 32 MiB，stdout 只认 state=ready。传参见 [project](./__init__.py)。输入使用 grip 已提取的世界毫米点、三角索引、实际面和具名 UV 面角。对应依据是由换件制作步骤显式给出的全域 `pairs:[{from,to,corners}]`，以及已认可的正行列式三维仿射矩阵 `world_mm` 和二维仿射矩阵 `uv`。每个 from/to 都是各自工程内、各自有效槽上的实际多边面 ID。目标三个角分别用 0/1/2 指向原面有序角，3 表示三角形重心。可逐面一对一或完整重心三分。逐角验世界坐标（0.0001 mm）、UV（2e-7）、手性、完整扇形和共享顶点关系。以原日志重演并与真实旧字段精确比较，再将每笔转到新表面。两件允许同名 UV、不同面号或不同分辨率。不使用旧像素索引生成新修正。

握持计算由原版 Rust grip 在目标几何上重算。旧、新局部摘要提交给 grip.prior/rebind 复查。lineage 的 rebind 在内存验证身份和证据，返回的旧 raster 不参加落盘。最终 v2 重新生成绑定与栅格，校验两侧母版、局部固定及来源。目标用自己的实例和完整角点笔序。独立日志由对象持有，仅追加材质不会携带它。

## 已知边界

- 当前是单块、静态私有三角网格、常量底层加一个握持层，五个角色的具名属性、同一保护锚身份和稳定区域语义。仅传递按面角记录的两类修正。源与目标保持接触和保护标志一致，覆盖场可变。非仿射换型、重切 UV 岛、任意多对多重拓扑、自由笔刷和未登记原生改图、缺失日志、共享几何、未知消费者、私有额外图层等需单独处理。
- `studio` 的部分下划线函数作为只读接口使用，依赖 0.2.0 的布局。v2 三参数接口不允许在内置 family 中存笔序或重绑历史，另用对象上的私有 Text 保留。8 MiB JSON 读取上限还约束了开发版快照。覆盖图和孔位映射超预算须显式处理。未验证生产级大网格、多块、所有引擎、法线切线或无插件交互笔刷。
- [render.py](render.py) 是没有 Surface 导入的 Cycles 试验进程。通道观察在内存临时改接输出，不保存场景。真实外观见 finish.png，RGB 数据见 fields.png，交叠区的点采样见 spot.png。以实际测得的覆盖点为准。
