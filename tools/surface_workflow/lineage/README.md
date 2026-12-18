# Surface B2 · 母版与本地修正

仅供研发联调。Rust 是配方和笔迹的唯一合并实现。Python 负责读取受信来源与固定 B1 材质的实际数据。公共 `surface` 命令尚未接入此模块。

## 调用

在上层 Rust 包添加路径依赖后可调 `surface_lineage::execute(&request)`，返回 `Result<serde_json::Value, String>`。本模块自带独立的 `lineage-probe`，stdin 输入一个 UTF-8 JSON 对象，stdout 输出一个结果。协议错误返回 Err，测试入口退出 2。业务拒绝返回 `{"state":"blocked","can_apply":false,"issues":[…]}` 且无候选，测试入口仍退出 0。只在 `state=="ready"` 时读取对应结果。运行例见 [examples.py](tests/examples.py) 和 交接。

所有请求的 `schema` 固定为 `surface.lineage.v1`。`op` 如下。

| 操作 | 输入与语义 |
|---|---|
| `snapshot` | `definition` 为通用定义，返回 `snapshot={definition,sha256}`。传递输出原值。摘要基于 Rust 规范化后的有类型结构，文件字节另验 |
| `bind` | `instance_id,material,mask,binding,raster,payload?`，两站各给 `{base:snapshot,mode?}`。默认 `independent`，仅 `linked` 能升级。两站由实例和安装位区分，整材质留出遮罩接口。调用者确认安装位空闲 |
| `inspect` | 给完整 `record`，只读重算摘要、扩展层顺序和栅格。须另与预先冻结的摘要、工程和实值对照 |
| `apply` | `record,expected_sha256,edits?,upgrades?`。先按序编辑本地，再以两套基线分别合并。只要一处冲突，整个请求不提供候选 |
| `fork` | `record,expected_sha256,instance_id,material_mode?,mask_mode?`。新身份必须不同。两种关联均默认解除，保留历史快照与本地内容。换目标需再做 `rebind` |

`snapshot` 以外的成功结果含 `record`、`record_sha256`、`parent_sha256`、`changed`、`effective` 及升级相关的 `changes`。`effective.material` 已按插入位展开私有层，`effective.mask` 为本地遮罩定义，`effective.paint.coverage_hex` 是可直接应用的遮罩实值。`changed=false` 无需写回。`changes` 仅供解释，不能代替应用结果。Rust 无文件访问和全局状态。调用方负责绑定真实头版本、校验跨进程身份、去重请求和原子签收。

## 定义与作者记录

- 定义含 `kind=material|mask`、稳定 `id`、递增整数 `revision`、`name`、`items` 字典和含所有键的有序 `order`。稳定键仅允许 1 至 160 字节的 ASCII 字母数字及 `_.-`，显示名可为中文。每项是一个合并单元，含 `kind,semantic,unit,value`，可给 `name,depends`。依赖必须存在且排在当前项之前。`ratio` 限 0–1，`mm/m` 为非负数，`bool` 为布尔。其他单位的非空 JSON 整体作为不透明值，建议将可单独改的字段拆成不同 ID。
- 遮罩 `inputs` 是必填口字典，每口含 `kind,semantic,unit`。`binding` 含 `target,mapping_sha256,mask_site,inputs`。绑定口再给 `id`，锚点须在整材质中存在并早于 `mask_site`。该安装位必须为 `mask_port`，语义等于遮罩定义 ID，单位为 `ratio`。接触和覆盖等外部目标信号由几何适配层核实。
- `record.material` 和 `record.mask` 各自保存 `mode,base,local,pins`。`base` 是用过的完整旧母版快照。`local` 含当前有效字段与顺序。`pins` 以字段 ID 记录覆盖来源，即使值等于母版也保留。`record.payload` 可按稳定 ID 保存其他模块的不透明数据，通过升级与复制原样随行。它不参与图推断，不会被执行或解析为路径。`record.layers` 保存有序的私有层，`record.events` 保存笔序。
- `raster` 给 `width,height,source_sha256,base_hex`，后者是原始单通道 u8 的十六进制串，左下角为原点，逐行由下到上。`source_sha256` 是来源文件摘要，Rust 不读取该文件。单边最多 4096，面积最多 4,194,304。`lineage-probe` 单次请求最多 32 MiB。宿主本轮只核 64²。
- `add` 和 `erase` 各有独立平面。对同平面同像素，后落笔给出的实值生效。`P` 为原值乘可选的 `coverage_scale`，`U,E` 为增减笔平面，三者均归一化。输出为 `round(255 × max(P,U) × (1−E))`。公开强度在原生着色器上后乘，不回写作者栅格。测试只用全接触、无禁区，真实几何衰减、保护域和重投由对应模块提供。
- `edits` 支持如下输入。多个私有层应用前一私有层的 ID 链式指定位置，同一个插入点出现两个直接后继时拒绝。`verified` 值为几何适配方提供的每项对应证据 SHA-256。覆盖 `raster`、全部增减笔 `stroke.<id>`、`layer.<id>` 和 `payload.<id>`，缺项列出 `REBIND_REQUIRED`。这里只核齐全与摘要格式，调用方负责证明目标映射和内容对应。未提供重投算法。

```json
[
  {"op":"pin","site":"mask","id":"strength","value":0,"origin":"user"},
  {"op":"release","site":"mask","id":"strength"},
  {"op":"order","site":"mask","order":["coverage_scale","strength"]},
  {"op":"stroke","event":{"id":"p1","op":"add","points":[{"x":12,"y":25,"value":240}]}},
  {"op":"stroke","event":{"id":"p2","op":"erase","points":[{"x":52,"y":34,"value":255}]}},
  {"op":"stroke","event":{"id":"p3","op":"undo","target":"p2"}},
  {"op":"stroke","event":{"id":"p4","op":"redo","target":"p2"}},
  {"op":"layer","layer":{"id":"local.touchup","after":"paint","item":{"kind":"layer","semantic":"base_color_patch","unit":"opaque","depends":["paint"],"value":{"rect":[14,23,26,36],"linear_rgb":[0.8,0.18,0.025]}}}}
]
```

此数组演示纯数据操作。固定 B1 宿主不支持改变层次顺序。完整换绑操作为 `{"op":"rebind","binding":新绑定,"verified":逐项摘要字典}`。有撤销重做时指定栈顶笔 ID，撤销后续画使旧重做栈失效，原事件仍可读。`event.payload` 留给笔刷和几何证据。

## 冲突与来源

`upgrades` 按 `material` 或 `mask` 选择，每项含 `from_sha256` 和 `to`。前者为该站旧快照摘要，后者为已核实的新快照。独立站不应放入此表。只改变显示名不改身份。旧母版、本地与新母版以 ID 配对，数量值比较允许 0 与 0.0 等价，布尔值与数字有别。只改上游且本地未固定时传播。只改本地或同义同值时保留本地值与覆盖意图。未知语义迁移、单位变化、删除仍在使用的接口、循环或次序失效均阻断。不同 ID 不按名字认领。

仅 `FIELD_CONFLICT` 可在后续明确选择后，向同一站的升级请求追加 `resolutions={字段ID:{take:"local"或"incoming",conflict_sha256:原冲突令牌}}`。使用同一旧记录重新预演。选择 incoming 会移除此项固定意图。令牌绑定站点、字段、旧新快照及本地值，仍需由外层绑定项目分支和请求。其余冲突必须修正输入或另提供显式迁移。

`candidate_bytes(execute, definition)` 返回工作候选 bytes 和独立回执。由可信调用端先冻结回执及文件定位。`resolve_candidate(execute, [bytes, ...], expected)` 按种类、稳定 ID 和修订号找唯一来源，并同时核文件字节和定义摘要。写入前再从原路径读取并复查。不能把待验证文件内的自报摘要当可信回执。封装只处理结构化 JSON，不发布、注册、取远程资源或信任内含路径。

## Blender 接入

只在工厂后台候选进程内导入 `surface_workflow.lineage.adapter`。`execute` 是由上层传入、每次接受一个 JSON 字典并返回字典的受信函数。以下均为内存操作，调用层另存新候选后必须独立冷开验证。

1. `source_receipt(execute,obj,slot)` 冻结材质身份、版本、真实图、已打包图、解码像素和角点等。`verify_source(execute,obj,slot,expected)` 比对。`install(execute,source,target,slot,name,bind_request,expected_source=receipt)` 在空槽上由首版已验底材创建私有件。若已有与绑定输入相符的首版独立件，调用 `attach(execute,obj,slot,bind_request)`。这两个入口只接受描述现状的初始基线。
2. `current=inspect(execute,obj,slot)` 返回 Rust inspect 结果及 `native,unresolved,rgba_sha256`。`native` 是已知主图的检查结果。检测到指定粗糙度支路曲线时，仅以只读视图检查其余结构，`unresolved` 另列实际直连路由、原生差异与曲线控制点，不能作为已同步放行。
3. 用 `lineage.apply_request(current,edits=…,upgrades=…)` 造请求，再调 `adapter.apply(execute,obj,slot,request)`。原生强度有差异时单独发送 `pin`，`origin="observed_native"`，同时传 `adopt=已确认的实值`。有未解决曲线时，仅支持该单值接纳和不相交的高度参数修改。业务冲突无候选。宿主条件不符抛异常。任何异常必须放弃该进程内未保存的整个副本。
4. `clone(execute,source,target,slot,name,instance_id,binding,verified,expected_source=receipt)` 用于已经带关联记录的独立件。先核来源，再复制全部已知可写依赖。禁止对这类材质直接走首版 `host.clone_independent`、`set_strength` 或 `patch_mask`，它们不会维护新记录。`mat["surface_lineage"]` 指向私有非执行 Text，`surface_lineage_sha256` 校验原文，`surface_lineage_color_base` 指向补漆前的原图。实际 gM 和 pC 仍在原生节点中。

固定宿主的契约由 [adapter.py](adapter.py) 的 `_profile` 和 [样例定义](tests/examples.py) 给出。可改抛光强度、覆盖比例、漆面高度毫米值和私有笔迹，可追加一个矩形补漆层。每次最多改 4096 个遮罩像素。支持 B1 自包含打包图、单槽且私有的网格以及已核实的等 UV 换绑。未知节点、断线、外部像素或元数据偏差均保留原件并拒绝重建。裸材质追加产生的弱来源记录需在面向外部交付时另查隐私。
