# 研究与 Wiki 阶段交接

研究目标：把 Substance Painter 式图层、遮罩及 PBR 输出拆成可实现、可测的能力；研究后自研，单仓维护文档、插件和后续素材库。本阶段完成资料对照、差距定位、试样和 Wiki。研究结果不是插件发布。

| 能力 | 已有证据 | 工程阶段的验收 |
| --- | --- | --- |
| 按层选择通道 | [MW-001](techniques/001-grip-roughness.md) 和 [双箱](labs/toolbox-native.md)：粗糙度隔离、零值与未选通道、保存冷开、贴图摘要 | 保留旧配方；新通道行为和工具回归在固定分支通过 |
| 程序遮罩＋局部修正 | [MW-002](techniques/002-local-mask.md)：两张加减图与程序分别保存、改参、生效、重建 | 开发 Blender 画笔界面和显式提交；编辑、擦除、撤回、错 UV、冷开及再导出逐项实测 |
| 掉漆、露钢、锈和水迹 | [MW-003](techniques/003-chip-and-rust.md)：双形体、两项消融、方向负例与 512² 重建 | 单独控制接触、划痕、灰尘、锈蚀与水迹；冻结目标镜头的视觉标尺和真实重力约定 |
| Linux 和贴图交付 | [MW-006](techniques/006-linux-procedural.md)、[MW-010](techniques/010-relocate-bake.md)：隔离 CLI、摘要、重定位冷开已验证 | 上游 CLI 兼容候选、并发和资源边界；不把原型当生产安装 |
| 辅助遮罩分辨率 | [MW-012](techniques/012-match-mesh-map-resolution.md)：固定 2K 最终导出，双箱比较两档辅助图 | 按目标镜头选择尺寸；独立测试抗锯齿、位深与 UV 边距的交互，不由默认值自动升级全部资源 |
| 辅助遮罩位深 | [MW-013](techniques/013-verify-helper-mask-depth.md)：双箱同参数重烘、逐通道位深与数值复验 | 保留 8 位默认；以目标镜头和下游结果决定是否启用逐图升级 |
| 辅助图与投射 AO | [MW-004](techniques/004-mesh-map-roles.md)、[MW-007](techniques/007-uv-preflight.md)、[MW-011](techniques/011-ao-routing.md)：整件与目标槽分流、程序 Cavity 原生通过、投射接收体测试已定义 | 验证 Linux 投射入口；同一接收面保留命中证据；不能把 Cavity 或白值冒充投射 AO |
| 智能材质和素材库 | [来源与取舍](sources/comparison.md) 已分代码许可与素材许可；试样级输出可复跑 | 每件验收来源、再分发许可、贴图和 UV 依赖；达到独立复验和视觉标准再入库 |

## 首版研究交接：2026-12-09

首版 Wiki 以可复跑的 Linux 隔离验证为交付。正式扩展开发和发布不随本交接启动。以下是同一冻结工具箱的原生证据；不是静态合成预览，实验入口也不是上游默认命令。

| 关卡 | 原生证据 | 结论 |
| --- | --- | --- |
| 加减遮罩 → 撤销、重做 → 冷开和重烘 | Blender 5.3.0 在 32 个目标面上分别投射 A、E，目标图各改 52 像素，槽 0 对照及另一图不变，撤销和重做的全图像素逐位相同。三个独立进程冷开并以 Cycles 烘焙；A 改变 143 个粗糙度像素。额外的一笔独立写 E，影响 72 个原程序遮罩大于 0.1 且 A 未命中的粗糙度像素。见证点 (212,192)：0.285767 → 0.285767 → 0.378011。底色、金属度和原程序遮罩摘要全程相同。 | 原生笔迹和数据链通过。额外的 E 笔用来核对程序遮罩，不计入两次三维笔迹的撤销验收。 |
| 同源普通 Material Append 两次 | 关闭复用，在新工程两次实际追加，A/B 不共享嵌套组和图像。只改 A 的 rimPressure 图四点和夹具见证组参数，B 三张图、A 其余图与源文件不变。移走阶段源库和外部编辑 PNG 后冷开；错来源 SHA、共享组和共享 Image 三个负例均拒收。 | 独立编辑与移位读取通过。见证组参数不是现有材质的视觉参数。 |
| Linux 独立复跑 | 冻结 Blender 5.3 构建、来源 SHA，分别在新目录从源运行画笔及 Append；再次核对终态、文件摘要、完整像素及独立冷开。 | 两套隔离候选均可复跑，不改变原件与安装。 |

**产品验证待办：实时视口。** 原生内存像素、离线烘焙和冷重开均不等于热视口刷新。保留一个固定机位、不中途刷新/切换模式的显示测试：实际落笔后记录同一帧缓冲里的更新区域及保持区，撤销和重做逐帧对照。上游 [Single Image 视口问题](https://projects.blender.org/blender/blender/issues/150957)及其[修复](https://projects.blender.org/blender/blender/commit/1001addf4705c26dad310576b312dd06f3037fa8)说明屏幕和缓冲可不同步；该历史问题不是本工具箱已复现的故障。现有受管 headless 入口没有现场显示见证，交接记为未验。

### 材质接收：查到动作名，还要查发行包里的实现

2026-12-08，在 Linux Python 3.12.16 核对 blenderctl 1.0.0 固定源码 `c4c9ed143dc51c1503b6af74ff9e98a6e6c95c17`。GitHub 源码归档与提交树的 **1,136 个文件路径、Git blob 摘要及模式完全一致**。旧 [资产管理技能](https://github.com/tsist/blenderctl/blob/c4c9ed143dc51c1503b6af74ff9e98a6e6c95c17/skills/blender-asset-manager/SKILL.md#第五步新工程真拖入与冷重开验收) 写有 `asset find-assets --type Material` 与 `asset use-asset`；[注册表](https://github.com/tsist/blenderctl/blob/c4c9ed143dc51c1503b6af74ff9e98a6e6c95c17/tools/blenderctl/registry.json#L12-L23) 也列出了动作，但它指向的 `tools/asset_collection_place/find.py` 和 `cli.py` 均不在固定源码树。

- **核心解析器**：`python3 -B tools/blenderctl/cli.py asset --help` 只列 `preview / plan / prepare / index`；直接请求 `find-assets / use-asset / place-collection` 均报 `INVALID_REQUEST`、返回码 2。
- **真正的注册分派**：固定树内 `tools/blenderctl` 为当前目录，运行 `python3 -B -c 'import sys; from launcher import main; raise SystemExit(main(sys.argv[1:]))' "$BLENDER" 5.3.0 asset use-asset --help`；`BLENDER` 用当前已核验的 5.3.0 二进制绝对路径。资产查找、放置、复用与升级的这六条注册动作都在入口检查返回 `NOT_FOUND`、返回码 3。未启动 Blender，也没有写工程。不要把直接执行没有 CLI 入口的 `launcher.py` 所得空输出和返回码 0 当成通过。
- **正式发行包也缺文件**：[v1.0.0 源码 ZIP](https://github.com/tsist/blenderctl/releases/tag/v1.0.0) 下载回读，SHA-256 为 `570a0399a1284d26ad908d83a36e170883309dfb1415a67de18bece379cdf962`，1,136 个条目 CRC 无错。该 ZIP 同样没有这两个入口文件；解压后逐项执行上述分派，六条均返回 `NOT_FOUND`（rc 3）。单纯升级到该发行版不能解锁此项。
- **发布校验不等于功能可用**：v1.0.0 标签提交为 `225d8f602f1d750332abb7ff6e2671d4631207f1`，和上方主线快照是两个版本。下载包内 [官方验证器](https://github.com/tsist/blenderctl/blob/225d8f602f1d750332abb7ff6e2671d4631207f1/scripts/verify_release.py#L43-L88) 与标签 blob 一致。Linux 跑 `python3 -B scripts/verify_release.py` 为通过（436 个运行时文件、1,136 个发行文件）；再运行 `python3 -B scripts/build_release.py --output "$NEW_DIR"`，生成的源码 ZIP 与官网下载件逐字节一致。用同一个 launcher 验 `asset libraries --help` 返回 0，六条缺件动作返回 3。发布门卫覆盖清单、哈希、语法与技能链接，不核对注册动作的实现是否随包。接收方给这两项分别留回执：① ZIP 与发布校验；② 交付所需动作从解压包真实分派。帮助能显示仅证明能到入口，还需另跑最小材质接收件。
- **下次测试**：先在固定发行的文件树核齐入口，再看帮助和平台支持；动作确实能调度后，才用两份带冻结来源 SHA 的同名材质测试接收、单份编辑及移走源库后的冷开。集合转本地属于另一路，不能代替独立 Material Append。这是原型之前的入口核查；隔离候选的后续实测见本页开头。

### 接收方先按用途签收，不用一个「通过」代替五项

下列步骤适用于已导出的静态 PBR 贴图重建包；独立 Linux 整链复跑时按这个顺序存回执。第一项失败先找发布方；第二至四项失败退回候选；第五项没有原生证据就只签「贴图重建」，不签「智能材质可编辑复用」。

| 步骤 | 应留证据 | 哪种假通过会被挡住 |
| --- | --- | --- |
| 1. 认准交付版本 | [发布时的冻结清单](labs/native-material-extract.md#接收方保留发布时的清单别按收到的贴图重算哈希)和收到的文件 SHA-256 逐项一致；工单、终态及实际候选 SHA 对得上 | 用换过的粗糙度图重算清单；主控没提交却有可打开文件 |
| 2. 读完整贴图 | [实际解码](labs/material-package-preflight.md#冷开块-crc-和解码退出码都通过仍要验图像完整)，逐图核对尺寸、格式、色彩含义和数据完整性 | PNG 块 CRC 正确、工具退出 0，却少一行像素 |
| 3. 验整包搬移 | [移开解包源后冷开](labs/native-material-extract.md#移交材质包相对路径和清单合格还要确认贴图真在包内)，实际资源路径都落在接收目录；清单中的辅助图另验 | 相对路径和 SHA 一致，软链接却仍借用作者目录 |
| 4. 验着色用途和覆盖 | 核 [图像到插口的连接](labs/native-material-extract.md#接收验收把图像一路对到实际插口)、[对象材质槽与实际面](labs/native-material-extract.md#接收验收材质槽与具体面分开核对)，再做同机位、换光对照 | 图齐全、节点线数不变，却接错 Roughness；同样数量的面实际换了一块 |
| 5. 验可编辑复用 | 从独立库普通 Append 至干净接收工程，在两份材料实例中只改一份；移开源库后冷开，核对实改项和未改项 | 提取件能打开、同工程换绑成功，就被误报为接收工程可独立编辑 |

[Linux 已做的恢复复跑](labs/linux-supervisor-acceptance.md#受保护入口恢复复跑)只覆盖单材质提取和文件冷开。前三步已有原生或真实文件反例；第四步的对象槽位和具体面已在 Linux 候选独立读回，内嵌像素和完整换光对照仍分别验；截至 2026-12-09，第五步的独立编辑与搬移冷开，已在隔离原型中用同一冻结源库连续普通 Append 两次验证通过，见本页交接表。默认发行 CLI 的生产入口、两份不同冻结来源的同名冲突，仍需单独验收。五步签收按各自证据记录。

## 画笔提交的最小规格

1. 画笔写独立、可撤销的加图和减图；它们绑定材质 ID、图层 ID、目标 UV 身份、尺寸和 Non-Color。
2. 编辑数据和已提交数据分开放。提交时校验来源、旧版本和新像素摘要；保存快照。普通受管贴图和节点签名保持原核验。
3. 更新程序权重后，以两笔和一个未画区域做正例；错 UV、未提交、更改普通贴图、撤销及丢依赖做反例。冷开后复验 RGB 和贴图重建。
4. 初版验证单 UV 图。共享图集、UDIM、跨纹理集引用以及实时重算性能在独立实验后再定。


### 松笔后立即保存：收工作业不等于已写入

TextureCraft v0.7.1 的[保存入口](https://github.com/storytold/texturecraft/blob/f245cab2aa6789dc4fa0f0dc7d236ef9b1b68261/crates/ui-egui/src/manual_save.rs#L23-L49)在后台笔迹未完成时挂起保存；[回传分派](https://github.com/storytold/texturecraft/blob/f245cab2aa6789dc4fa0f0dc7d236ef9b1b68261/crates/ui-egui/src/paint_release.rs#L310-L358)先核对工程和笔迹身份，成功后才启动挂起的保存。[引擎收尾](https://github.com/storytold/texturecraft/blob/f245cab2aa6789dc4fa0f0dc7d236ef9b1b68261/crates/engine/src/painting/released_paint.rs#L56-L78)区分两种情况：空读回撤掉空笔迹，不覆盖中间已完成的修改；有内容的旧读回在文档版本变动后取消。这是固定发行源码的行为，不是本插件已有的命令。

工具箱原生验证时，分别记 `stroke_id`、工程身份、起笔版本、实际提交版本和落盘摘要。让保存请求在松笔读回尚未完成时进入，再从正式文件冷开：有内容的新笔迹须先提交才允许保存；空笔迹不能抹去中间已完成的烘焙；旧工程、旧笔迹、有内容但基线过期及读回失败时，不得将这次排队保存视作成功。无需追求特定时延；用作业状态或受管的测试屏障锁定顺序，避免靠睡眠猜中时机。

```javascript
// Synthetic receipt, not a Blender or TextureCraft execution.
function publish(doc,job){
  if(doc.project!==job.project || doc.stroke!==job.stroke) return {doc,save:null};
  if(job.result==="failed" || (job.result==="changed" && job.baseRevision!==doc.revision))
    return {doc,save:null};
  const next=job.result==="changed"
    ? {...doc,revision:doc.revision+1,rough:job.rough} : {...doc};
  return {doc:next,save:job.save?{project:next.project,revision:next.revision,rough:next.rough,ao:next.ao}:null};
}
const base={project:"A",stroke:8,revision:14,rough:"old",ao:"stable"};
const job={project:"A",stroke:8,baseRevision:14,result:"changed",rough:"new",save:true};
function want(condition){ if(!condition) throw Error("unexpected receipt"); }
let r=publish(base,job);
want(r.save?.revision===15 && r.save.rough==="new" && r.save.ao==="stable");
const baked={...base,revision:15,ao:"new-bake"};
r=publish(baked,{...job,result:"empty"});
want(r.save?.revision===15 && r.save.rough==="old" && r.save.ao==="new-bake");
for(const [doc,j] of [[baked,job],[{...base,project:"B"},job],
                       [{...base,stroke:9},job],[base,{...job,result:"failed"}]]){
  r=publish(doc,j);
  want(r.save===null && r.doc===doc);
}
console.log("PASS 2 save branches / 4 rejected stale or failed completions");
```

用 `node` 跑此合成回执：两条正常保存分支通过，四条过期或失败回传均不产生成功回执。原生画笔与冷开已在页首的隔离原型通过；本节的「松笔后台读回与手动保存竞态」仍只有合成回执。

该阶段不继续堆重复链接。下次 Wiki 更新由新版本改变行为、可重复的原生正反例、或修复真实交接故障触发。未证实的预设、许可不明内容、以及外部引擎画质排名不入库。

### 画笔复制与复用的两道门

- **内容门：**保留既有像素、尺寸、色彩空间和受管结构检查；提交要核对新旧摘要，独立验证保存/打包及移位冷开。
- **写入范围门：**独立复制与显式共享分开。前者验证只改变副本；后者记录消费层并核对更新范围。给两份初始字节完全相同的遮罩各做一笔，再跑重算、保存、冷开和导出。[MW-002 探针和正反例](techniques/002-local-mask.md#复制后验收写入范围)。跨纹理集、图集与 UDIM 不扩大到首版验收。

## 历史研究记录

以下保留各轮的测试范围和当时状态；当前结论以页首 2026-12-09 交接为准。[PR #2](https://github.com/tsist/blender-material-workflow/pull/2) 已在 Wiki 分支替换 12 张旧 JPEG，迁移后的图库共 41 张 PNG，17 张工艺卡与 3 个索引在[四组 CI](https://github.com/tsist/blender-material-workflow/actions/runs/48264867119)通过。PR 未合并，未发布。

### R30｜追加研究交接：开工前先读这四条

本轮通过已有实验、对照图和复跑命令的交接核验，不添加重复条目。Wiki 维持 15 张工艺卡、三个自动索引。首版的已验证交付仍是 Blender 工程和纯贴图重建；以下证据分开验收。

| 决策 | 现有证据 | 正式开发的判据 |
| --- | --- | --- |
| 程序和手工分开，通道显式列白名单 | [双箱原生](labs/toolbox-native.md)、[流痕通道对照](labs/weathering-native.md#r24单向沉积层必须显式限制写入通道)、[写入归属探针](techniques/002-local-mask.md#复制后验收写入范围) | 从一支画笔开始：加笔、减笔、留白；共享与独立各一组；验撤销、重算、冷开、再导出，非目标层/通道不变 |
| 按成片尺度判断辅助图和扩边，不能默认越高越好 | [同缝实烘](labs/uv-padding-native.md)、[掠射机位](labs/uv-padding-cycles-visual.md)、[切线基](labs/tangent-normal-uv-basis.md) | 定目标镜头，做一对同机位近景和整物距离，再核溢色和缝；实测切线法线，不将粗糙度结论通用于其他贴图 |
| AO 白色不代表射线命中，且遮挡物身份独立 | [投射合同](labs/texture-contract.md) | 同样件同时留局部命中图、接缝像素和几何分件对照；合并、拆件、移除分开验 |
| 流痕先在几何上走，再分别写 UV 岛；写入与缩图分验 | [世界方向、共边换岛、邻岛串色](labs/weathering-native.md) | 真工具箱至少一处可见跨缝试样，保留图集写入归属、邻岛、目标图峰值和宽度；离线试件不代替 Blender 或 GPU 的验收 |

**后续顺序：**先做可独立写入、撤销并能冷开的单 UV 画笔加减；再补上 Linux 正式 CLI 的隔离运行、并发和遮罩保护；然后定工具箱的画质标尺和入库证据。UDIM、跨纹理集、OpenPBR/Maya、目标 GPU 的 mip 和生产库放在各自有明确交付场景时处理，不算首版成果。生产代码和交付默认值在本阶段不改。

## R31｜补齐 glTF 通道打包交接

[MW-016](techniques/016-validate-gltf-orm.md) 增加交付副本的 ORM 验收：先逐通道回读 PNG，再核对 glTF 中的材质引用、UV 与乘数，最后才看下游画面。主机样片覆盖交换 G/B、Glossiness 误接、错误 gamma 三类负例，保留可复跑脚本和读回图。此项不扩大首版范围；主贴图、插件实现和正式开发顺序不变。

## R37｜局部修正先区分配方容量与写入范围

[锁扣粗糙度对照](labs/latch-roughness-pair.md)：第九层即便关闭不透明度也会被当前八层合同拒绝；八层研究副本中，同一预制遮罩只改变指定 Roughness，且实烘范围不跨面。不能将此替代原生画笔或当作完整 R35 无损加层。下一步仍验证真实画笔加减与冷开；手工修正应有独立保存和显式提交。

## R38｜两形体先锁取景宽，再验掠射光

[深箱同宽特写](labs/chest-same-span-closeup.md) 与便携箱匹配 0.122626461 BU。深箱四对原生近景、十张 2K 贴图同旧版 SHA；柔光下箱角水迹更清楚。贴图重建的整体误差很低，掠射锁扣倒角仍有 9 个超过 20/255 的局部像素；验收时保留特写和峰值坐标，不只看全图均值。原生画笔、插件发布、独立搬迁和通用智能材质复用未在本项验收。

## R39｜配方可搬，不等于局部图可盲用

[跨箱绑定与迁移冷开](labs/recipe-rebind.md)：复用同一份规范化 2.0 配方，只重绑目标和资源路径；按目标几何重生 edge/cavity。把另一个退化 UV 设为编辑／渲染默认，深箱的九张贴图仍与对照逐一相同。两份迁移工程分别回读；作者图内嵌，重建图落在新目录。作者另存成功、槽实际被面使用、贴图可重建是三道不同的检查。当轮未验原生画笔与实际占用的非零槽；非零槽后续已由 [R41 槽 1 实测](labs/selected-slot-bake.md)补证。

## R40｜烘焙中断后从原输入新开作业

[Linux worker 硬中断](labs/linux-hard-interrupt.md)：只中断试验 Blender worker 组，supervisor 写出失败回执。即使首张图完整，也没有完整报告或重建件。新作业从相同输入跑通九个通道和重建冷开，首张图 SHA 与中断前相同。此结论用于交付筛选与重试，不代替同目标排他或发布事务回滚。

## R41｜按槽导出要检查跨槽扩边

[真实占用槽 1 的回读](labs/selected-slot-bake.md)：32 个目标面、590 个对照面，槽 0 材质未变。零扩边时，目标内部 10,552 个纹素与全件完全一致，对照内部写入 0；边线仍有亚纹素覆盖。只把 Extend 从 0 调到 4 px 后，对照内部出现 92 个被写纹素。面／材质保护与图集像素隔离是两道放行门。

[槽 1 实际 Roughness 的离线 Mip 对照](labs/roughness-mip-footprint.md)：Mip 3 越界的 1,265 个纹素中心中，357 个采样块伸出同槽 4 px；零扩边／原生 Extend 4 的 P95 误差为 0.2767／0.0562。目标引擎实机和同槽异岛尚未验证。

[R43 私有配方重放](labs/private-recipe-replay.md)：接收模型和工具留在包外；两只箱加一次 ZIP 解压重放，共 27 张 PNG16 与对应基线字节一致。Linux 的原生资产标记未通过。

## Wiki 图库发布预检：不缩放地迁移旧 JPEG

**实测，2026-12-08。** 固定 [Wiki PR #2 的检查样本](https://github.com/tsist/blender-material-workflow/tree/215bdce5df685d9977b788905e4b6433216f1988/docs/wiki/labs/images)并逐张对回 Git blob SHA。原图库 39 张：27 张 PNG 无需改，12 张 JPEG 被当前 [发布门卫](https://github.com/tsist/blender-material-workflow/blob/215bdce5df685d9977b788905e4b6433216f1988/scripts/check_release.py)作为不允许的二进制拒绝。门卫只接受指定目录内无附加块、8 位 RGB/RGBA 的 PNG，两边均不超过 1920 px、每个文件不超过 512 KiB。不能只改扩展名，也不应缩放截图或放宽扫描规则。

**做法。** 用 Pillow 将已解码的 JPEG RGB 像素原样写到无元数据的 PNG，核对每像素和尺寸。10 张直接通过。两张必须切为上下两幅，每一幅保留原宽度和像素；按原顺序拼回，逐像素相等：

| 原图 | 单张 PNG 为何失败 | 可通过的分段（像素矩形的 Y 范围，字节数） |
| --- | --- | --- |
| `chest-native-closeups.jpg` | 1024 × 2160，高度超限 | 0–1080：250,098；1080–2160：91,644 |
| `seam-dust-shot-scale.jpg` | 1554 × 1076，转换后 552,243 字节 | 0–538：279,035；538–1076：273,017 |

```python
from pathlib import Path
from PIL import Image, ImageChops
from check_release import validate_wiki_png

def migrate(src, target_dir, split=False):
    img = Image.open(src)
    assert not any(img.info.get(k) for k in ('exif', 'icc_profile', 'xmp'))
    rgb = img.convert('RGB')
    w, h = rgb.size
    rows = [(0, h//2), (h//2, h)] if split else [(0,h)]
    rebuilt = Image.new('RGB', rgb.size)
    for i, (y0, y1) in enumerate(rows, 1):
        tail = f'-part-{i}' if split else ''
        dst = Path(target_dir) / f'{Path(src).stem}{tail}.png'
        rgb.crop((0, y0, w, y1)).save(dst, format='PNG', optimize=True, pnginfo=None)
        assert validate_wiki_png(dst)
        rebuilt.paste(Image.open(dst), (0, y0))
    assert ImageChops.difference(rgb, rebuilt).getbbox() is None
```

**候选验收。** 在临时 Wiki 树里更新 11 页的真实图片链接，41 张 PNG 通过原门卫；固定的 `check_wiki.py` 也通过 17 张工艺卡和三个自动索引。非图片附件只按路径检查，未重验内容或执行脚本。该结论只覆盖原 JPEG 的同一解码器 RGB 像素，不把 JPEG 恢复成原始渲染。线上尚未替换图库；PR #2 的当前可合并状态和 Actions 回执需另验，图库候选通过不代表 PR 绿色。

### Wiki PR 接入主线：保留两套 PNG 校验

**2026-12-08 实测。** [PR #2](https://github.com/tsist/blender-material-workflow/pull/2) 尚不可合并。以 [共同基线](https://github.com/tsist/blender-material-workflow/blob/9d560ee71fa9ece6dab007f2159541823eb9c093/scripts/check_release.py)、[当前主线](https://github.com/tsist/blender-material-workflow/blob/41e5130083d7d4ff960e245697a8f8b2c542c5ec/scripts/check_release.py)和 [Wiki 分支固定提交](https://github.com/tsist/blender-material-workflow/blob/f1c97fd8b625ecfee80f5d6c837ae2b6b7d3ad89/scripts/check_release.py)做两侧改动清单比较。主线变动 48 个路径、Wiki 变动 161 个路径，唯一相交的是 `scripts/check_release.py`。按 Git blob 核实这三个版本，在隔离目录执行 `git merge-file -p -L main -L common -L wiki main.py base.py wiki.py`，返回 1 并复现一个冲突块：两边都在符号链接检查后增加 PNG 特例。

**合并候选规则。** 从 Wiki 版保留符号链接拒收和立即退出，再保留主线对 `_ui_kit/icons/*.png` 的文件头检查，最后接原 Wiki 证据图校验；其他路径照旧按文本/源文件门卫处理。不要选整侧覆盖，也不要放开通用 PNG。主线图标只按原有合同验签名，Wiki 图仍按原有合同验大小、允许块和 CRC；这不是新增图像解码验收。

| 隔离 Python 3 测试 | 结果 |
| --- | --- |
| 合规图标、合规 Wiki PNG、两者一起 | 3 项通过 |
| 错签名图标；Wiki 图带文本块、Wiki 图坏 CRC | 3 项拒收 |
| 无关路径二进制 PNG；图标软链接、Wiki 图软链接 | 3 项拒收 |

候选脚本 SHA-256：`b65797d23b863d36ea2c6f2801a4065792d67a134e374d38fb3616c980c7e109`。复现候选只需将主线新增的 4 行完整插入 Wiki 版的 `if is_wiki_image(path, relative):` 之前，其余字节保留。这个小样没有修改线上发布脚本、无需合并或发布。真实图库的 12 张旧 JPEG 仍需按上一节迁移；并行校验了两种规则并不等于整仓构建或 PR 已绿色。

### 整仓候选：发布检查、测试和三份 ZIP 已跑通

**Linux / Python 3.12.16，2026-12-08。** 本地用共同基线 `9d560ee7`、主线 `41e51300`、[Wiki 头 `223c83d4`](https://github.com/tsist/blender-material-workflow/tree/223c83d4ea0c2689157837d88a18fce5f55f0ef4)的完整归档模拟三方合并。按三份远端 Git 树验完 107／128／265 个文件的路径、Git blob SHA 和可执行位。唯一内容冲突仍是上一节的发布脚本。接入两套校验后，整仓首次扫描明确拦下 **12** 张旧 JPEG；更正早期预检写成的 11 张。原 PNG 是 27 张，11 是修改图片链接的 Markdown 页数。图库在两次固定的 Wiki 提交间没有变化。

在隔离候选中，12 张 JPEG 转成 14 张无附加元数据的 PNG，逐张按源 JPEG 的解码结果回拼，RGB 像素完全一致；`two-shape-relight.jpg` 转出 513,868 字节，无需拆分。另外 27 张 PNG 原样留存。替换 11 页的 12 个原图链接后，源归档内共 41 张 Wiki 证据图。原 JPEG 仍保存在未改的固定源归档和线上 Git 历史；没有在线替换。

| 检查 | 本地实测 |
| --- | --- |
| `python scripts/check_release.py` | 整仓 288 文件，无错误 |
| `python scripts/check_skills.py` | 4 个技能、79 条本地链接，无错误 |
| `python scripts/check_wiki.py` | 17 张工艺卡、3 个索引通过 |
| `python -m unittest discover -s tests -p 'test_*.py' -v` | 28 项通过 |
| `python scripts/build_release.py --output dist`，再加 `--verify` | 3 份 ZIP 通过再构建校验；源 ZIP 逐条 CRC 回读通过 |
| 与同机从主线独立构建的 ZIP 比较 | 插件 ZIP、技能 ZIP 均逐字节相同；仅源码包纳入文档和图库 |

| 本次本地 ZIP | SHA-256 |
| --- | --- |
| `material-workflow-0.9.2.zip` | `c51cec59f61f28ca1657fbd4a87e7faac737a3643db17f5a7d277cb290530743` |
| `blender-skills-0.6.0.zip` | `51dbb8fcba39e325c39bd7e56c16af45a695140e1ed150a9ebc871d714301472` |
| `material-workflow-0.9.2-source.zip` | `7876564ebfa15c3b8575d94e0fb94bd6a72c6742069b2ff2158a4fc4b9b30cfa` |

复跑时换新目录，从上述三个固定提交重建，按前两节保留两种 PNG 规则并转换图库，再跑表里的顺序。摘要对应这次固定候选，不是线上 Release；本页写入后源码包会随文档改变。未推送修复脚本或图库、未触发 GitHub Actions、未合并 PR，也未增加 Blender 原生材质验收。

## 独立接收：记录实际导入方式，验证依赖不共用

**源码合同｜Blender 5.3，2026-12-08。** [导入类型定义](https://github.com/blender/blender/blob/02f0899d78e374b63e7181d9061e1f7ab03419cc/source/blender/makesdna/DNA_asset_types.h#L44-L55)区分普通 Append、可复用已有图像数据的 Append (Reuse Data) 和仍为只读链接的 Pack。[Asset Browser 的实际分流](https://github.com/blender/blender/blob/02f0899d78e374b63e7181d9061e1f7ab03419cc/source/blender/editors/asset/intern/asset_import.cc#L38-L49)在禁止打包时把 Pack 转为 Reuse；没有明确方式时也走 Reuse。不能只记请求选项或把移走源库后能打开当成已独立。

**执行。** 从两个冻结来源把同名材质普通 Append 至新的接收工程。回执写实际导入方式、两份来源键（库版本和 SHA）、Material/Image/Node Group 的归属、改前后像素与组参数。分别改 A 的指定像素和需要独立编辑的节点组参数；B 与两份原库保持不变。移走原库后冷开，再核对 A 的改动、B 的不变项和依赖路径。用同来源 Reuse 对照可能共享图像，用 Pack 对照可冷开但只读的材质；不用复制名称判断数据归属。

**反例｜合成检查，非 Blender 运行。** 两次同结果：1 正例通过，6 反例分别被拦：共享 Image、共享节点组、实际走 Reuse、只读 Pack、来源错绑、编辑未落地。七例均设为模拟冷开成功。两个不同来源的同名 Append 与移库冷开仍未实测。同一冻结来源的原生结果见页首交接表。

### 同名 UV 要验面角，而不是只验 UV 名

**证据：固定源码＋离线探针，2026-12-08。** [项目烘焙检查](https://github.com/tsist/blender-material-workflow/blob/41e5130083d7d4ff960e245697a8f8b2c542c5ec/procedural_bake.py#L264-L322)验证目标材质槽的 UV 覆盖与重叠，返回层名和统计；[纯贴图重建](https://github.com/tsist/blender-material-workflow/blob/41e5130083d7d4ff960e245697a8f8b2c542c5ec/procedural_bake.py#L858-L865)按记录的 UV 名建采样节点。这两步不证明接收网格的面角坐标仍与烘焙时相同。

**复验。** 对同一拓扑的接收副本，在网格身份、材质面集合和贴图文件 SHA 之外，记录当次烘焙网格阶段、UV 层名、面 ID＋角序及有序坐标；冷开后读回。保持贴图和遮罩不动，选有明显灰度差的几处，以固定面和重心坐标检查采样。两面、4×4 灰度的离线测试中，面 100/222 的正确值为 4000/34000；仅交换两岛、镜像 U、平移 U 后分别为 34000/4000、13000/31000、7000/37000。四组均无重叠、在单瓦片内且两面面积相同。独立 Append 的同拓扑验收拒收三项；换新形体则另验重算与投射，不以旧坐标相等为目标。未运行 Blender 原生接收或渲染。

### 共享 CLI #14 的 Linux 验收范围

2026-12-08 查到[共享 CLI #14](https://github.com/tsist/blenderctl/pull/14)，仍是未合并候选。其[受管入口白名单](https://github.com/tsist/blenderctl/blob/bcd86408375506e3eca181940392bd6cfbe0a076/tools/blenderctl/runner.py#L259-L260)只含 `scene.inspect`、`video.inspect`、`video.run`；同一文件虽然有 `material.procedural-run`、`material.procedural-export`、`asset.prepare`、`project.verify` 的通用分支，这四条并未接到这套 Linux 保护。其[参数检查](https://github.com/tsist/blenderctl/blob/bcd86408375506e3eca181940392bd6cfbe0a076/tools/blenderctl/runner.py#L321-L339)也明确拒绝外部资源等参数。PR 自报的 Linux 保存与独立重开是 VSE 证据，不抵材质接收和画笔验收。

下个材质候选要先核对命令确实进入 Linux 保护分支，再在隔离副本验证源 SHA、锁冲突、外链贴图处理、目标另存和冷开。此轮在固定源码实际比对了七条命令的白名单成员资格，未运行这个 PR，也未变更生产入口。
