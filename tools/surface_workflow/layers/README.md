# Surface Layers · 工单 01

本目录是可单独测试的 Rust 库与 Blender 5.3.0 宿主模块。没有插件注册、保存工程或分派公共命令的副作用。运行 `python -B tools/surface_workflow/layers/tests/run.py RUNID` 可按已有锁文件离线构建并跑隔离测试。RUNID 须为尚未使用的字母数字串。实际输入、示例命令、输出与边界见交接记录。

## 数据边界

[最小请求](minimal.json) 可直接传给 `surface_layers::execute(&request)`。请求是 UTF-8 对象，解析前须拒绝重复 JSON 键。独立测试程序从标准输入读取一个至多 1 MiB 的请求，用 `from_bytes` 反序列化为同一组严格类型，返回 `{"ok":true,"data":...}` 或以退出码 1 返回 `{"ok":false,"error":"..."}`。库函数直接返回 `Result<Value,String>`，成功值即 data。

- `op` 固定为 `layers.prepare`。`paths` 把逻辑图 ID 映射到已经授权、冻结的本机绝对 PNG 路径。调用者负责准入目录、阻止目录联接越界、冻结前授权、实际几何与对象槽检查。
- `recipe.schema` 为 `surface.layers.v1`。定义含 `id`、正整数 `revision`、显式 `uv`、套准标识 `registration`、`layers`、`images`、`unbound`。ID 和套准标识用 1–48 个 ASCII 字母数字、下划线、点或连字符，首字符为字母数字。插口的格式为 `稳定前缀.通道`，唯一，不随层序变化。
- 每张图声明 `id, role, bits, size_px, uv, registration, sha256, bindings`。其中 `sha256` 为预先核准的原文件小写摘要，`bindings` 是 `{port,component}` 数组，与各层的图像源逐项对账。可选 `landmarks` 使用左下原点、整数 x/y 及未经转换的完整 PNG 分量码值数组 codes。不同尺寸须有同一 UV 和已确认的套准关系。没有定位点时仅核声明和文件摘要。未知方向或单位应放到 unbound，不能靠文件名、统计或相同尺寸推断。未经确认的几何配准、被同时篡改的摘要和声明不能靠本模块自证。
- `unbound` 每项含 `file`（叶文件名）、`label`、非空缺项数组 `missing`、`allow_material_height:false`。不读取其文件，不将它作为图层输入。缺已声明图、插口、分量或约定均报错。若调用者把一项从所有声明里删去，程序无法自行恢复外部需求。
- 结果 `data.recipe` 为 `surface.layers.compiled.v1`，含排序规范化的 `spec`、有序 `steps`、每路 `consumers`、终端 `outputs`、`sampling` 和跨语言校验值。原始定义不直接传给宿主。规范化会按 ID 排序图像、按端口排序绑定、按通道排序同层输入，仅层列表决定覆盖顺序。`data.paths` 不进入编辑记录。`data.files` 保存文件摘要，`data.evidence` 含解码摘要、角点码值和定位点检查范围。校验值防止意外改写，不能替代可信计划、签收或授权。

## 图层和采样

每层为 `{id,kind,enabled,strength,inputs}`。每个输入为 `{port,channel,source}`。改变开关或重排时编辑原始请求，重新准备，在独立候选生成新材质。禁用层保留绑定，权重归零。下层未被写到的通道直接沿用。

| 层类型 | 约定 |
|---|---|
| base | 固定首层，启用且强度 1。必需 base_color、roughness、metallic。后续覆盖的每个物性通道均须在此给出初值 |
| over | 写一个或多个物性。覆盖率来自 coverage，或由 1 − exposure 得到。省略二者表示整层覆盖。实际权重为覆盖率乘强度 |
| roughness | 仅 roughness 与 coverage，强度可公开调整，包含 0 |
| final_weight | 仅 roughness 与 coverage。后者须为灰度 PNG 的 R，强度固定为 1，无二次强度或反转。粗糙度等于下层值乘 (1 − W) 加目标值乘 W |

`source.kind` 为 `constant` 时提供 value，基础色和绒光染色用工作线性 RGB 三元数组，其余标量与各分量都在 [0,1]。`checker` 用显式 UV 下的内置棋盘格 Fac 在同型 low 和 high 间选择，scale 在 [0.001,10000]。`image` 提供 image ID 与 component。基础色和绒光染色为 sRGB RGB，切线法线为 Non-Color RGB，二者均接收 8 位或 16 位 PNG。切线法线的蓝通道分别须大于 128 或 32768。标量为 Non-Color 的 R、G 或 B，8 位或 16 位。灰度和灰度加 Alpha 只读 R，RGBA 使用 CHANNEL_PACKED，不读 Alpha。单图块 1001，延展，不推断垂直翻转。最多 32 层、64 图，每张非交错普通 PNG 不超过 4096×4096、64 MiB，累计不超过 80×1024² 像素。最终权重可为原生灰度或 RGB 等值编码。

### 可选的透明、透射、涂层与绒光

在 `surface.request.v2` 的 `edit.layers.recipe` 中沿用 `surface.layers.v1`。下列物性可写入 `base` 和 `over`。图像源沿用同一具名 UV、套准、摘要和双向绑定，数据图均为 `Non-Color`。未声明的通道不生成插口，沿用 Principled BSDF 的默认值。

| channel | Blender 5.3 Principled BSDF 插口 | 输入约定 |
|---|---|---|
| `alpha` | Alpha | 0–1 不透明度。单独的灰度图读 R，不取 PNG 的 A 分量，不作为图层覆盖率 |
| `transmission` | Transmission Weight | 0–1 透射权重 |
| `ior` | IOR | 仅接受显式编码的图像标量，逐层还原到 1–4 后再混合 |
| `coat_weight` | Coat Weight | 0–1 涂层权重 |
| `coat_roughness` | Coat Roughness | 0–1 涂层粗糙度 |
| `sheen_weight` | Sheen Weight | 0–1 绒光权重，默认 0 |
| `sheen_roughness` | Sheen Roughness | 0–1 绒光粗糙度，默认 0.5 |
| `sheen_tint` | Sheen Tint | 工作线性 RGB 三元组，分量 0–1，默认白色。图像使用 sRGB 的 RGB |

[丝绒配方](sheen.json)可直接用作 `compose` 的 `edit.layers`。绒光三项各自独立，可单独写入底层。覆盖层要修改哪一路，先在底层给出该路初值。各路可用常量、棋盘格或 8/16 位 PNG，染色图的 RGB 解码到线性后按覆盖率混合。权重、粗糙度和遮罩使用 Non-Color 的 R、G 或 B 分量。绒光和控制它的遮罩可用无色彩标签的 PNG，按明确声明读取。拒绝冲突的 sRGB、伽马、色度标记以及 ICC 和 HDR 色彩描述。禁用层仍保留输入。返修沿用普通 `over` 层的 [strength、enabled、replace_image](../studio/README.md)。

IOR 输入示例，图像声明中相应的绑定为 `{"port":"base.ior","component":"R"}`。

```json
{"port":"base.ior","channel":"ior","source":{"kind":"image","image":"ior","component":"R","encoding":"ior_x3_plus_1"}}
```

只在 IOR 图像源上指定 `encoding`，唯一受支持的值为 `ior_x3_plus_1`。例如码值 10922 的 16 位 R 分量得到 `10922 / 65535 × 3 + 1 ≈ 1.499977`。乘法和加法均关闭钳制。可在 `observed.ior["base.ior"]` 读取实际运算、系数和钳制状态，在 `traces` 检查从分量到着色器的连线。不透明绒光材质使用[按槽交换](../exchange/ASSEMBLY.md)。

### 采样与法线

`recipe.sampling.filter` 表示普通图的默认值 `linear`。宿主对普通图使用 `Linear`，对 `final_weight` 层的 `coverage` 专用图使用 `Closest`。每个图 ID 对应一种采样方式，同一 ID 混用时在写入宿主数据前拒绝。相同字节可用独立 ID 分别声明并绑定。逐图的实测值和要求见 `observed.textures[图ID].filter` 与 `expected_filter`。

最近邻在单次着色采样时采用最近纹素中心的值，避免相邻非零纹素通过线性插值渗入零值区。纹素格线与实际网格面界可能错开，重叠 UV 也可能命中同一纹素。需要限制几何范围时使用下文的面属性。抗锯齿和像素滤波会平均来自不同面的采样，不能单凭最终边缘像素的中间值判定保护面被改写。

法线和高度只接图像。存在法线时显式声明 `normal: {space:"tangent",green:"+Y",basis_uv:"实际采样 UV",triangulation:"observed"}`，蓝分量码值须大于 128。每层用原生法向贴图节点解码，再在同一空间覆盖并归一化。存在高度时同层须有法线，全栈仅一次 `height: {zero:0.5,metres_per_unit:0.0004,mode:"bump_once"}`，此处为试件数值，中点可取 [0,1]，米制比例可取 [1e-8,1]。宿主调用方验证一单位一米、切线与实际三角化。AO 为独立组输出，不乘入基础色。顶层组另输出每个非底层的 `W:层ID`。

## 宿主调用

`from surface_workflow import layers` 后调用 `layers.build_material(name, data["recipe"], data["paths"], instance_id)`。返回未指派的新材质。调用者应绑定到私有槽，或在诊断工程保留假用户。失败时丢弃隔离进程中的候选。图像、非执行 JSON Text 和原生组均由新材质实际引用。局部身份键为 `surface_layers_state`、`surface_layers_edit`、`sl_key`、`sl_image`，不触发首轮 host 的 `surface_edit` 读取。

要按网格面限制一层最终权重，可在构建时传入两个不同的属性名。

```python
gate = {"layer": "grip", "contact": "B0.contact", "guard": "B0.guard"}
mat = layers.build_material(name, data["recipe"], data["paths"], instance_id, face_gate=gate)
assert layers.inspect_material(mat)["face_gate"] == gate
```

调用方先核对每个目标网格确有这两个 FACE 属性，类型为 BOOLEAN 或 FLOAT，值只含 0 和 1，并检查渲染时的网格仍保留这些属性。此处只校验声明并生成节点。着色器通过原生属性节点读取几何值，粗糙度混合和 `W:grip` 同时使用 `W × (contact > 0.5) × (1 − (guard > 0.5))`。省略 `face_gate` 时沿用单图权重。`clone_independent` 保留面属性设置。`current_spec` 仅返回配方，手工重建还需另传原检查结果里的 `face_gate`。

`inspect_material(mat)` 只读返回 `issues, routes, traces, images, observed, controls, recorded_controls, changes, face_gate` 等。traces 含每条实际路径两端的稳定节点键和 RNA 插口标识，observed 核对实际 UV、过滤、切线、凹凸、程序尺度和门控。结构、图像、驱动、共享或元数据异常时停止自动续写。旧件最终权重仍使用线性过滤、节点内置纹理映射被改动、材质背面剔除设置有变化时均保留原件并拒绝自动复制。存在原生公开值变化时先检查 changes，逐次只接纳唯一可证改动。

- `strength_socket(mat, layer_id)` 暴露原生浮点插口。`adopt_current(mat, layer_id, report["changes"][layer_id])` 接纳当前值，不能四舍五入后传入。`set_strength(mat, layer_id, value)` 在没有待接纳改动的私有件上写值。
- `current_spec(mat)` 取含已接纳控制值的原始定义。重排等请求须另配冻结路径。`clone_independent(mat, name, instance_id)` 只对完整且无偏差的已知图有效，从受管配方和内嵌图重建独立组、Text 和 Image，分配独立相对释放路径，保留控制值与编辑历史。布局、显示名称、外部自定义属性和资产标记不随重建复制。任意原生自由图合并、三方升级、直接覆盖原件均不属于该接口。
- `with_final_weight` 是普通 Python 纯函数，返回加上最终权重层的新原始请求。用法和可直接试接的 8/16 位 PNG 见交接记录。
