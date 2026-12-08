# 喷漆钢工作配方：先验可重绑，再验原生资产入库

证据：原生 Blender 双箱重放与独立贴图解码。Blender 5.3.0、blenderctl 0.64.0（4046c7a）、材质插件 0f39fcf0，隔离 Linux。这里验的是原始配方迁移和素材依赖，不是新材质的最终视觉评分。

## 输入

保留目标无关的 2.0 配方、明确声明的 Non-Color VALUE 遮罩、导出设置、每项出处及 SHA。移除旧工程对象和绝对路径；白模、工具、兼容补丁和预览不放进配方。明确选择接收工程的对象、槽号和命名 UV，辅助几何图重生。

## 执行

```bash
python3 bind.py ./new-bind --object ChestToolbox --uv UVMap --slot 0
blenderctl --jobs-dir "$isolated_jobs" material procedural-run "$receiver" \
  --expected-sha256 "$receiver_sha" --manifest ./new-bind/bound.json \
  --resources ./new-bind/resources.json --export ./new-bind/export.json
```

绑定生成到新目录。先对数值遮罩校验 SHA，再把配方的相对资源与 CLI 资源清单共同解析到新位置。把原始配方、改过的输入和接收工程分开；导出逐张解码，并核验贴图、辅助图与目标槽。

## 通过条件与实测

- 两个新路径分别接受 CarryToolbox 和 ChestToolbox；第三次从最终 ZIP 解压，在新路径重跑 Chest。仅换目标和资源绝对路径。三次各导出 9 张 256² PNG16，与各自 R39 基线逐字节一致；两类几何辅助图随各自目标重生。作者版和纯贴图工程通过该作业保存重开，源及遮罩 SHA 不变。
- 只改遮罩文件、保持清单旧 SHA，绑定器报错且未创建输出目录。
- Linux 的实际 `asset prepare` 试跑报 `UNSUPPORTED: Transactions currently require Windows`，未产生已标记的候选。该配方不算 Asset Browser 里的可拖入资产；没有改正式 Catalog、索引或发行许可。

![两种真实接收箱体，上为节点材质，下为纯贴图重建](images/private-recipe-replay.jpg)

## 放行

把「能从配方重建」与「目录内可直接取用」分开验。后者要在支持的 Linux 入口绑定稳定 Material ID 和已有 Catalog，记录许可出处、完整依赖、独立接收工程实际使用及预览。工作候选保留私有；不把新建的证据清单当作分发许可。

[SHA 与作业回执](evidence/private-recipe-replay.json) · [R39 的跨箱对照](recipe-rebind.md)

后续：[R44 原生材质提取与移位冷开](native-material-extract.md)。R43 配方可换形体重生辅助图；R44 标记件保留源箱辅助图，需分别验收。

## 上游对照：MaterialCraft 配方与 TextureCraft 绘制工程

证据：固定版本源码、测试断言，以及明确标注平台和样件的外部复跑。MaterialCraft v0.4.1（`65f7bfd`）、TextureCraft v0.6.1（`34a1961`）。项目未安装或运行两工具；以下用来设计自研行为，不移植源码、素材或运行依赖。两仓代码 MIT 或 Apache-2.0；素材单列许可。

### 先验读写端，再放行联动

- **这一对发行版不能直接交换 `.mcmat`。** [写入端](https://github.com/storytold/materialcraft/blob/65f7bfd3e5f40d695d03162285879f0f8079ff6c/crates/formats/src/material/archive.rs#L9-L16) 写 v2；[接收端版本上限](https://github.com/storytold/texturecraft/blob/34a196190fe2daa2f43017a0f32b254cca4836f2/crates/formats/src/mcmat.rs#L15-L22) 是 v1，而且[读取时硬拒绝高版本](https://github.com/storytold/texturecraft/blob/34a196190fe2daa2f43017a0f32b254cca4836f2/crates/formats/src/mcmat.rs#L76-L91)。产品文档里的联动是设计意图，不能推翻发布版代码。[上游缺陷 #473](https://github.com/storytold/texturecraft/issues/473)也记录了这项失败。
- [外部 macOS 固定版本复跑](https://github.com/devsolux/storytold/blob/068d722e4ad992f9fd076c4a1990470ce95a14e6/docs/verification.md#L78-L109)在合成立方体上实测：导入 `.mcmat` 失败，`.mcraft` 也失败；把 MaterialCraft 导出的单张 16 位高度 PNG 当图像导入 TextureCraft，保存重开后内嵌字节一致。这是普通贴图交接，不是可改参配方、全套通道或 Linux 实测。不要改 manifest 版本号冒充转换。
- 自研接收门槛：固定生产端与消费端两套版本，以实际生成的包验「已烘焙图可显示」「改参可重算」「换形体重新绑定网格信号」三项；高版本和缺资源作负例，只验现有接收状态不被改写。失败走显式贴图交接，单独保留源图、颜色空间、位深和通道映射。

### 源码阅读路线

| 学习对象 | 读什么 | 转成自己的验收 |
| --- | --- | --- |
| MaterialCraft：配方包与独立贴图 | [烹制与打包](https://github.com/storytold/materialcraft/blob/65f7bfd3e5f40d695d03162285879f0f8079ff6c/crates/engine/src/material_cmds.rs#L57-L115)：源图、参数、预设、输入图标识与烘焙输出并存；该交换包颜色图为 8 位 sRGB、数据图为 16 位线性。 | 图与参数可编辑、导出的贴图可独立使用、读端兼容分别验。正式导出按用途选位深，不沿用该包的默认值。 |
| MaterialCraft：依赖缓存 | [图像指纹与节点变量键](https://github.com/storytold/materialcraft/blob/65f7bfd3e5f40d695d03162285879f0f8079ff6c/crates/eval/src/cache_key.rs)及[只重算参数的读取者](https://github.com/storytold/materialcraft/blob/65f7bfd3e5f40d695d03162285879f0f8079ff6c/crates/eval/src/tests.rs#L251-L284)。 | 固定输入和参数先热跑；只改磨损参数，相关输出变化，未读该参数的支路继续命中。再只换同尺寸网格图，确认不能误用前一箱缓存。 |
| TextureCraft：笔划与撤销 | [提交／取消／脏块重合成](https://github.com/storytold/texturecraft/blob/34a196190fe2daa2f43017a0f32b254cca4836f2/crates/engine/src/painting.rs#L440-L488)、[遮罩擦除像素与旧快照断言](https://github.com/storytold/texturecraft/blob/34a196190fe2daa2f43017a0f32b254cca4836f2/crates/paint/src/commit.rs#L368-L376)。 | 空笔和 Esc 不动数据；正常笔划撤销与重做走同一进程，独立比较改前、改后和重做像素；Quick Mask 单测。 |
| TextureCraft：工程持久化 | [图层通道与遮罩分开存储](https://github.com/storytold/texturecraft/blob/34a196190fe2daa2f43017a0f32b254cca4836f2/crates/formats/src/project_file/mod.rs#L222-L249)、[工程往返测试](https://github.com/storytold/texturecraft/blob/34a196190fe2daa2f43017a0f32b254cca4836f2/crates/formats/src/project_file/tests.rs#L46-L82)。 | 正式保存后搬目录冷开，分别比对局部修正图和最终合成。冷开不要求撤销历史延续，不把最终预览一致当成编辑数据仍在。 |

先做现有双工具箱的 Roughness-only 验收：局部笔迹与程序遮罩分离，改程序参数后手绘不丢，底色与金属度逐像素不变。以上只核源码与上游测试断言，未执行测试；实际 Blender 原生画笔仍须在受管入口上独立验收。

### 开发源码对照：v3 包保存源图，接收项目另保存烘焙结果

此节是固定源码证据，不改变上面的发行版反例。MaterialCraft 的 [115af54 发布协议](https://github.com/storytold/materialcraft/blob/115af549bfa47c405272a70c868e1e2f6b90f57a/docs/control-protocol.md#L354-L373) 把版本标记、`source.sbs` 和图需要的源资源装进 v3 包。TextureCraft 的 [77d374a 接收协议](https://github.com/storytold/texturecraft/blob/77d374a0555d6ca8b790ba3f6ac0d6a9e17c35eb/docs/control-protocol.md#L905-L929) 在接收工程里同时保存原始包和煮出的通道图。两边各钉不同的 craft-mcmat 提交（[写端 8945bdb](https://github.com/storytold/craft-libs/blob/8945bdb09b36245a1d442438ce8876377ef430d0/crates/mcmat/src/lib.rs#L10-L12)、[读端 8fa4db6](https://github.com/storytold/craft-libs/blob/8fa4db64a9bb943520259ea95331a303ba788f21/crates/mcmat/src/lib.rs#L10-L12)）；都声明 v3，按版本精确匹配。版本号相同不是应用联动通过。

[接收 worker](https://github.com/storytold/texturecraft/blob/77d374a0555d6ca8b790ba3f6ac0d6a9e17c35eb/crates/engine/src/link_cmds/link_job.rs#L245-L339) 通过 `info` 识别图的命名输入，按接收贴图集尺寸调用配套 CLI，并解码输出后再交给项目。对自研库的启发：区分可编辑源配方、目标网格的辅助图绑定、可脱离生成器读取的已烘焙结果。三项各自记录，互不冒充。

若后续有获准的固定二进制，使用一份 256² 试样做三组：固定 AO 改 wear；固定 wear 换 AO；移位冷开且不提供生成器，比缓存贴图的像素。恢复匹配 CLI 后再重算，另用 v2 作拒绝控制，确认原有填充未变。记录参数、绑定、输出通道、宽高和独立回读摘要。本轮未构建或运行两款工具。

### 2026-12-07 发行版证据：v3 协议一致，互操作待实跑

| 写端 → 读端 | 已核实 | 未核实 |
| --- | --- | --- |
| MaterialCraft v0.4.1 → TextureCraft v0.6.1 | 写 v2、读端只认 v1；保留上文的固定版本失败记录。 | 不是对新版本的判断。 |
| [MaterialCraft v0.5.0](https://github.com/storytold/materialcraft/releases/tag/v0.5.0) → [TextureCraft v0.7.1](https://github.com/storytold/texturecraft/releases/tag/v0.7.1) | 两份正式标签协议均声明 v3。[写端](https://github.com/storytold/materialcraft/blob/c913d46dd0d04061be13b885212dc366e6a89123/docs/control-protocol.md#L459-L479)输出 `material.json`、`source.sbs` 与引用资源。[读端](https://github.com/storytold/texturecraft/blob/f245cab2aa6789dc4fa0f0dc7d236ef9b1b68261/docs/control-protocol.md#L931-L954)描述配套 CLI 重算，工程内同时留原始包和通道图，缺 CLI 时仍可读取已烘焙结果。 | 两端依赖的 craft-libs 分别为 `b8c2995`、`8fa4db6`；未运行实际导入、改参、重算、冷开或二进制签名校验。 |

- TextureCraft v0.7.1 的[合并祖先](https://github.com/storytold/texturecraft/compare/e0273f9d4266e6fade92571cea2207be99706eb3...f245cab2aa6789dc4fa0f0dc7d236ef9b1b68261)包含 #320，且[标签回归测试](https://github.com/storytold/texturecraft/blob/f245cab2aa6789dc4fa0f0dc7d236ef9b1b68261/crates/engine/tests/it/undo_mask_then_stroke.rs)涵盖撤销／重做之后的画笔目标；只读源码，未跑测试。仍按[本项目局部修正验收](../techniques/002-local-mask.md)区分原笔迹属主、热预览与重算。
- [v0.7.1 的遮罩导出](https://github.com/storytold/texturecraft/blob/f245cab2aa6789dc4fa0f0dc7d236ef9b1b68261/docs/control-protocol.md#L57-L63)规定灰度 PNG 16 位、首行为图像顶部、UV 未覆盖处为黑、多图块逐块输出；剪贴板为 8 位。用非对称测试点查方向，并用覆盖图把有效区的黑色与未覆盖黑色分开；这张图是求值结果，不证明笔迹源或最终贴图被正确保存。
- 最小联动复测：用同一源包 SHA 和相同尺寸的两张曲率图，只让 Roughness 消耗输入，把两份填充的绑定与输出分别记录。先移开配套 CLI 冷开，验原始包和缓存像素；再用匹配 CLI 重算一份，另一份与非目标通道应保持原状。拒收旧 v2、输入缺失或保存与重算冲突时，分别核对原填充是否仍在，不把协议声明写成互操作通过。

### 接收验收：报告顺序不能决定标准通道

证据级别：TextureCraft v0.7.1 固定源码＋独立规则复现；没有运行两款应用。使用 256×256 的原创合成报告，唯一正确 Roughness 标记为 205，干扰项为 51（仅为测试标记，不是实际贴图取值）。

- [接收 worker，L307–348](https://github.com/storytold/texturecraft/blob/f245cab2aa6789dc4fa0f0dc7d236ef9b1b68261/crates/engine/src/link_cmds/link_job.rs#L307-L348)倒序消费输出报告。同一通道最后列出的条目胜出；有正式 `baseColor` 时忽略 `diffuse`。单图维度只拦零值或大于请求尺寸的情况；只要有可用通道，就没有要求 Roughness 必须出现。这是读端规则，不代表写端已实测能生成重复输出。
- 回放时令现有读端规则只选择输出（调用顺序：倒序 → 用途映射 → 每通道取首个 → 校验尺寸）。另行核对本样件指定的两项正式通道、期望尺寸与标记，不用「返回有图」作为验收。

| 合成报告输入 | 源规则回放 | 本样件验收 |
| --- | --- | --- |
| 唯一正式 Base Color＋Roughness 205 | 205 | 通过 |
| Roughness 205、51 | 51 | 拒收：重复 |
| Roughness 51、205 | 205 | 拒收：重复；碰巧选对也不算过 |
| 正式 Base Color＋额外 diffuse，Roughness 205 | 正式 Base Color、205 | 通过 |
| 只有正式 Base Color | 缺 Roughness | 拒收：缺项 |
| Roughness 128×128，其余为 256×256 | 仍选 Roughness | 拒收：本次合同要求 256×256 |
| Roughness 512×512 | 尺寸拒收 | 拒收 |

**用于自研**：固定每个预期通道的输出标识、实际尺寸、色彩空间和文件散列。输出报告中同一正式通道出现两次时，要求明确映射或拒收；有意使用不同分辨率时在工单里逐通道声明，不能拿请求的统一尺寸代替验收数据。下一步实跑用两路恒量 Roughness（0.2、0.8），先核写端怎样报告，再核读端哪张被绑定和冷开后实际像素。

#### 写端核对：两个目标可选到相反的粗糙度

MaterialCraft v0.5.0 [按图的节点顺序列出输出](https://github.com/storytold/materialcraft/blob/c913d46dd0d04061be13b885212dc366e6a89123/crates/eval/src/graph_output.rs#L14-L17)，[只检查导出文件名冲突](https://github.com/storytold/materialcraft/blob/c913d46dd0d04061be13b885212dc366e6a89123/crates/engine/src/material_bake.rs#L232-L266)，而非同用途冲突。两个已连接的 Roughness 输出只要标识不同、生成的文件名也不同，就会分别进入 `maps` 报告。相同源图用 MaterialX 导出时，着色器连接取第一个相同输入，其余标识列入 `unmapped`；TextureCraft 读 `maps` 时取最后一个。一个报告里有两张图，并不表示两个目标实际接的是同一张。

在独立的四组合成规则回放中，按 `matte=0.8 → polished=0.2` 的顺序，MaterialX 选 0.8，TextureCraft 选 0.2；调换顺序，两边分别变成 0.2、0.8。两个文件名只差大小写时写端拒绝；断开第二路时两端都只选 0.8。用 16 位线性整数量化时，0.8 与 0.2 的对照标记分别为 52428、13107；这些是算出的标记，不是从应用生成的 PNG 解码所得。

下游验收把「写出了哪几张图」和「具体连到哪张」分开核对。用于交付的配方只公开一个标准 Roughness；要保留抛光和哑光两种效果，就放到参数或预设里。实际复跑时从同一份图导出两种格式，核对 `maps` 的标识与顺序、`material.mtlx` 的粗糙度连接与 `unmapped`，最后检查 TextureCraft 真正绑定的文件。此处只查固定源码和回放决定规则，未运行第三方工具或检验 `.mcmat` 存取后的节点次序。

#### 重算只收到部分通道时，可能留下上一版贴图

**证据：TextureCraft v0.7.1 固定源码与五组独立规则回放；应用未执行。** [接收 worker](https://github.com/storytold/texturecraft/blob/f245cab2aa6789dc4fa0f0dc7d236ef9b1b68261/crates/engine/src/link_cmds/link_job.rs#L307-L355)可接受少于预期但非空的结果。[装回图层](https://github.com/storytold/texturecraft/blob/f245cab2aa6789dc4fa0f0dc7d236ef9b1b68261/crates/engine/src/link_cmds.rs#L663-L702)会写新参数，[映射函数](https://github.com/storytold/texturecraft/blob/f245cab2aa6789dc4fa0f0dc7d236ef9b1b68261/crates/engine/src/link_cmds.rs#L738-L766)只在找到目标输出时更新格口，随后用本轮输出替换输出表。缺项不会先清空原格口。清理按引用判断，旧图仍被同层格口或其他层引用时会保留。[引用遍历](https://github.com/storytold/texturecraft/blob/f245cab2aa6789dc4fa0f0dc7d236ef9b1b68261/crates/engine/src/material_lib.rs#L48-L70)也检查格口。

回放用粗糙度标记 51/82/160/195/205 代替真实像素。A/B 初始共用标记 51 的旧图；只重算 A。映射反例中，A 的 Roughness 格口显式读 Metallic，旧值 82，仅测试绑定，不建议把金属度用于粗糙度。

| 本轮输入 | A 的最终 Roughness 格口 | 未参与重算的 B |
| --- | --- | --- |
| 两个要求输出均到达，Roughness 为 205 | 205，新图；旧图 51 因 B 的引用保留 | 51 |
| 只有 Base Color | 51，仍绑定旧图，尽管参数已变、输出表里已无 Roughness | 51 |
| A 映射到 Metallic；收到名为 Roughness 的 205，却没有 Metallic | 82；新输出表看起来有 Roughness，但实际格口没有换 | 51 |
| 同一映射，补齐 Metallic 160 | 160，旧 82 没有引用后可清理 | 51 |
| 在第二行基础上再成功重算，Roughness 为 195 | 195，恢复为本轮绑定 | 51 |

**自研验收：** 先按图层实例、纹理集、逻辑通道、映射目标和重算代次核对实际绑定。一个输出同名不代表格口实际在读它。只读历史图的合法情况（例如明确钉住的手工贴图或 B 的旧版本）另作记录；A 的本轮生成通道不允许无意混用。输出通道缺失时保留 A 上一份完整的参数、绑定和贴图；等全套核验后再同步替换，并用保存、冷开、点击实际格口再验一次。这一放行规则是项目建议，不是描述 TextureCraft 已有的自检。

#### 后台重算：作业完成不等于能写入图层

**证据：TextureCraft v0.7.1 固定源码、上游断言和 14 组合成决策回放；未运行 TextureCraft 或 Blender。** [桌面调度](https://github.com/storytold/texturecraft/blob/f245cab2aa6789dc4fa0f0dc7d236ef9b1b68261/crates/ui-egui/src/lib.rs#L855-L945)在启动时记下工程、网格、图层、输出尺寸、参数及声明用到的网格辅助图。收取结果时，笔划仍在画就先等；工程或网格换了、图层不存在则丢弃；参数、尺寸或使用的辅助图变了就丢掉旧输出，再按当前状态重算。桌面入口同一时间只放行一个导入或重算。上下文失效与进程被取消分属两层：[任务释放时举取消标志](https://github.com/storytold/texturecraft/blob/f245cab2aa6789dc4fa0f0dc7d236ef9b1b68261/crates/ui-egui/src/lib.rs#L280-L295)，[非 Windows 的 worker](https://github.com/storytold/texturecraft/blob/f245cab2aa6789dc4fa0f0dc7d236ef9b1b68261/crates/engine/src/link_cmds/link_job.rs#L159-L194)检查它并结束子进程。

[辅助图判定](https://github.com/storytold/texturecraft/blob/f245cab2aa6789dc4fa0f0dc7d236ef9b1b68261/crates/ui-egui/src/link_bake_input.rs#L12-L52)比的是本次输入缓冲的身份和分辨率。AO 换成同样尺寸的新图也会使旧结果失效；修改这张配方未声明消费的 Curvature 不会。不要用「宽高相同」判断输入未变。

| 合成回放条件 | 回放决定 |
| --- | --- |
| 快照匹配、未使用的 Curvature 变动、历史往返后被检查字段完全相同 | 3 例可接收；最后一例仅表明该比较没有独立的历史代次字段 |
| 参数、同尺寸 AO 内容所属缓冲、AO 从无到有、AO 从有到无、输出尺寸变动 | 5 例重算；另 1 例旧任务失败且参数已变，也按当前值重算 |
| 换工程、换网格、删除图层 | 3 例丢弃 |
| 画笔未收笔；条件未变但 worker 失败 | 分别延后、报错 |

**用于自研：把重算验收拆成「能接收」和「谁能写入」。** 完整输出仍需上一节的通道验收。最终写入前，再比逻辑实例、源配方摘要、所用辅助图的内容摘要、输出设置、请求代次和撤销／重做代次。独立规则再测 4 例：完全匹配可写；同名换源、历史往返越代、旧请求后到都不得写。可以重新采用相同输入的缓存结果，但只由当前代次发起写入。这里是自研验收策略，不是已复现的上游历史缺陷。

**最小复测：** 固定 256² 工具箱、仅让 Roughness 读取 AO。挡住第一次重算的写入，用同尺寸的第二张 AO 发起新请求，再放行旧结果。检查实际格口不回退，另一实例不变；用未引用的 Curvature 作不应触发重算的对照。另起一轮在 worker 仍运行时撤销，保留明确的撤销与重做边界，最后冷开读当前绑定。这些操作要在受管入口存在后实跑。

## Linux template-save：零外链不等于能导出配方

**结论。** `fix/linux53-material-template-save` 上的 `material template-save` 是常量材质的候选出口，不能拿来导出现在的工具箱局部遮罩。它与移交一份可编辑材质、导入到第二个项目是三件事。

**固定源码，2026-12-08。** CLI 分支固定在 [`f9f8f6de4c4e`](https://github.com/tsist/blenderctl/commit/f9f8f6de4c4e22fd521c74caa8dc39e4ff841d49)，CLI 0.63.1；相较当日主线分歧为独有 2 个提交、落后 15 个，不是 0.64.0 的新能力。Linux 下[宿主预检](https://github.com/tsist/blenderctl/blob/f9f8f6de4c4e22fd521c74caa8dc39e4ff841d49/tools/blenderctl/runner.py#L203-L218)拒绝非空 `resources` 和资源预算；[工作进程](https://github.com/tsist/blenderctl/blob/f9f8f6de4c4e22fd521c74caa8dc39e4ff841d49/tools/blenderctl/material_workflow.py#L170-L195)另拒绝 `source=FILE` 的普通图像，即使已 packed。已有 [smoke fixture](https://github.com/tsist/blenderctl/blob/f9f8f6de4c4e22fd521c74caa8dc39e4ff841d49/tests/linux_template_save/fixture.py#L5-L13) 只有数值型底色、粗糙度、金属度，`resources=[]`，不含图像遮罩；测试定义不等于本次执行。

| 工程 | 已有 Blender 冷开见证 | 按固定源码分类，未执行该 CLI 分支 |
|---|---|---|
| 上游常量测试立方体 | 上游测试源码：不创建贴图和外链 | 无此门槛冲突；实际效果仍需跑 |
| 工具箱双材质工作分支 | `68ca2bdbc70e4c1b88a69979ac291c09`：9 张 `FILE` 图像全部 packed，零外链 | 空清单也过不了工作进程的 `FILE` 检查 |
| 纯贴图重建 | `b85bc837197b41329878acaf5794c7c9`：3 张 packed、9 张外链，12 张 `FILE` | 完整清单先被宿主拒绝；清单留空仍有 `FILE` 拦截 |

对照命令，读取现有真实 `project-snapshot.json`，不改 `.blend`：

```bash
jq '{dependency_counts:.dependencies.counts, file_images:
  ([.datablocks[]|select(.type=="Image" and .resource_settings.source=="FILE")]|length),
  packed_file_images:([.datablocks[]|select(.type=="Image" and
  .resource_settings.source=="FILE" and (.packed_content|length>0))]|length)}' \
  "$JOB/project-snapshot.json"
```

即使常量版通过，源码[产出的也是模板加绑定](https://github.com/tsist/blenderctl/blob/f9f8f6de4c4e22fd521c74caa8dc39e4ff841d49/tools/blenderctl/material_workflow.py#L196-L225)，验证是内存中的配方 round-trip。正式接收仍得在第二个工程实际建回材质、验证遮罩可编辑和冷开。如果需要复用现在的纹理化配方，继续保留原生工程与受管配方/输入；不要删遮罩、拆 packed 或交空清单来让候选命令显示成功。

### 智能材质：预设名称不是可复现的材质状态

**证据：正式标签源码与 8 组独立规则回放，2026-12-08。** MaterialCraft v0.5.0 的 [`file.exportMaterial`](https://github.com/storytold/materialcraft/blob/c913d46dd0d04061be13b885212dc366e6a89123/crates/engine/src/material_cmds.rs#L42-L60)拒绝把调用时的 `size/values/inputs/preset` 塞进配方发布调用。从当前图包写出源快照，变体参数另走烹制/贴图导出；这不妨碍图本身保存默认值或预设。[发布前检查](https://github.com/storytold/materialcraft/blob/c913d46dd0d04061be13b885212dc366e6a89123/crates/engine/src/material_bake.rs#L66-L88)以最小尺寸、默认选项检查至少一个输出连通并可算，不证明任意预设或最终指定尺寸已经跑过。

TextureCraft v0.7.1 [首次接收](https://github.com/storytold/texturecraft/blob/f245cab2aa6789dc4fa0f0dc7d236ef9b1b68261/crates/engine/src/link_cmds.rs#L440-L469)从空参数覆盖开始。应用已有图层的 [`material.link.preset`](https://github.com/storytold/texturecraft/blob/f245cab2aa6789dc4fa0f0dc7d236ef9b1b68261/crates/engine/src/link_cmds.rs#L183-L214)只提交预设里且当前图层认识的键；[重算请求](https://github.com/storytold/texturecraft/blob/f245cab2aa6789dc4fa0f0dc7d236ef9b1b68261/crates/engine/src/link_cmds.rs#L619-L638)把这些键叠到当前值。未写入预设的参数沿用旧值。两次点击同一个名字，取决于此前怎么改过。

| 原创规则样例（百分制参数） | 施加稀疏 `Clean={wear:10}` | 施加完整 `Clean={coat:35,wear:10}` |
| --- | --- | --- |
| 图默认 `coat=35, wear=20` | 35 / 10 | 35 / 10 |
| 用过 Dusty：88 / 80 | **88 / 10** | 35 / 10 |
| 手工把涂层改成 12、磨损改成 50 | 按规则为 12 / 10 | 35 / 10 |

**自研放行。** 把只改一部分的预设标作「叠加」，适合保留现有做旧；把可复现的智能材质样例标作「完整变体」，冻结所有参与生成的参数 ID、类型与解析后的值。接收回执另存源配方 SHA、目标/网格图身份、分辨率和各通道实际输出。先在两个不同历史的图层上使用同名变体，然后逐键比对解析值，并对照重算、冷开和实际贴图；不得只比预设名或只看预览。已交付的预设迁移遇到未知键时独立报告，处理之前不授予「完整变体」身份。

```js
const base={coat:35,wear:20}, dusty={coat:88,wear:80}, clean={wear:10};
const apply=(current, patch)=>({
  ...current, ...Object.fromEntries(Object.entries(patch).filter(([k])=>Object.hasOwn(base,k)))
});
const full={...base,...clean};
const cases=[
  [base,{},35,20],[base,clean,35,10],[dusty,clean,88,10],
  [base,full,35,10],[dusty,full,35,10],[{coat:12,wear:50},full,35,10],
  [apply(dusty,clean),clean,88,10],[base,{...clean,removed:99},35,10]
];
for(const [current, patch, coat, wear] of cases){
  const result=apply(current,patch);
  if(result.coat!==coat||result.wear!==wear||Object.hasOwn(result,"removed"))throw Error("state mismatch");
}
```

回放仅测试参数合并规则，不代表实际运行 MaterialCraft、TextureCraft 或 Blender，也不证明同参数在任意网格上会生成相同像素。

## 改名失败要对磁盘做恢复验收

TextureCraft v0.7.2 的[持久化](https://github.com/storytold/texturecraft/pull/1013)在[改名函数](https://github.com/storytold/texturecraft/blob/49d74b4ef81a6beb263d30ce4526777a29dc33cc/crates/engine/src/brush_preset_cmds/user_brushes.rs#L97-L124)同时保留主错误与恢复／清理错误；[上层索引](https://github.com/storytold/texturecraft/blob/49d74b4ef81a6beb263d30ce4526777a29dc33cc/crates/engine/src/brush_preset_cmds.rs#L226-L252)等写盘成功后才更新。这里是用户笔刷预设文件，不是画笔笔迹或智能材质的原生 Append。

用合成预设在 Linux 独立目录回放这个写入顺序，注入 I/O 错误，真实读取文件名和 SHA。两次新目录回放输出逐字节相同；未运行 TextureCraft 或 Blender。

| 注入位置 | 应读到的磁盘状态 | 验收 |
| --- | --- | --- |
| 无（普通改名、只改大小写各一组） | 只有新名、新 SHA | 更新索引 |
| 只改大小写：新内容写失败，恢复名成功 | 只有原名、原 SHA | 失败；原件完好 |
| 只改大小写：写失败且恢复名也失败 | 新拼写下仍是原 SHA；旧索引路径找不到 | 同时报两个错误，从磁盘定位原版本 |
| 普通改名：旧文件退役失败，新文件清理成功 | 只有旧名、原 SHA | 失败；不切换版本 |
| 普通改名：退役与清理都失败 | 两份文件分别保留原、新 SHA；内存索引仍指原名 | 同时报两个错误，不把新文件自动认成已发布 |

智能材质库采用同一验收思路：失败回执写清主错误、善后错误与剩余候选；以实际路径、已冻结版本及 SHA 做独立读回，确认恢复后再刷新索引。不能用单个原子写文件动作或一个 `success=false` 推断整批回滚。
