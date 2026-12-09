# 分开保存程序遮罩与手工加减

<!-- wiki-index: {"id":"MW-002","title":"分开保存程序遮罩与手工加减","stage":"mask","material":"通用","effect":"遮罩修正","channel":"Mask","symptom":"重算覆盖手工笔迹","evidence":"single","applies":"Material PR 3；Blender 5.3.0"} -->

适用：Material PR 3；Blender 5.3.0。证据：单件复现级，覆盖同一环境两种箱体。

## 任务

把手工加、减数据与程序遮罩分开提交。

## 输入

程序灰度、加笔、减笔和相同 UV。选程序为 0、为 1、未绘制三处。

## 执行

用独立 Non-Color 加图 A 和减图 E 组合 `max(P,A) × (1-E)`。冷开后只改程序权重 P，再导出及重建；步骤见[双工具箱原生验证](../labs/toolbox-native.md)。

## 通过条件

加区保留增强、减区保留擦除、无笔迹区跟随程序。独立导出与原图一致；只改 Roughness 时 Base Color 和 Metallic 保持同一 SHA。

## 失败处理

普通输入图变化应触发受管冲突；不要关闭图快照核验。把局部数据接入专用提交路径。保存 .blend 和提交图像分开验；提交后绑定新摘要，保持其他普通受管图的完整性检查。

## 证据

已验证预制加减图在两件工具箱上保存、冷开、改参和导出。Blender 画笔录入与保存待验，参照[原生图像保存说明](https://docs.blender.org/manual/en/5.3/sculpt_paint/texture_paint/introduction.html)和[画笔提交规格](../research-handoff.md#画笔提交的最小规格)。[0.9.2 图像快照](https://github.com/tsist/blender-material-workflow/blob/9d560ee71fa9ece6dab007f2159541823eb9c093/procedural_core.py#L52)。

### 复制后验收写入范围

区分「独立副本」和「显式共享」。复制后两张图像素可完全相同，像素摘要只能证明内容相同，不能证明编辑目标独立。放两个初始相同的遮罩，一个连两层，另一个独立；只改一笔。独立副本的写入只能影响自己的目标；显式共享只能影响登记的消费层。共享之外全部像素不变。保存或打包后重开，重测两次，不能只凭节点名和文件名通过。

[最小探针](../labs/evidence/mask-identity/probe.py)（仓根执行 `python docs/wiki/labs/evidence/mask-identity/probe.py`）以假图像运行已固定提交的本插件签名函数。同尺寸、同色彩空间和像素的独立对象与共享对象初始签名相同；同一对象改像素时两引用同时变化，独立对象不变。此探针只验证签名口径；未实测 Blender 画笔、撤回或冷开。

### 画笔有三个不同的保存判定

1. **会话内撤销**：走一笔加、一笔减、一次程序重算，逐步核对 A、E 和留白区；撤销、重做都比图像像素，不只看 UI。固定源码的[原生撤销测试](https://github.com/blender/blender/blob/02f0899d78e374b63e7181d9061e1f7ab03419cc/tests/python/sculpt_paint/texture_paint_undo_test.py#L128-L224)覆盖两种编辑器与打包／生成切换，不涵盖项目冷开。
2. **自动恢复**：只记为草稿恢复。Blender 5.3 的[恢复入口](https://github.com/blender/blender/blob/02f0899d78e374b63e7181d9061e1f7ab03419cc/source/blender/windowmanager/intern/wm_files.cc#L2427-L2440)为符合条件的图像另存恢复数据；[打开时](https://github.com/blender/blender/blob/02f0899d78e374b63e7181d9061e1f7ab03419cc/source/blender/blenkernel/intern/image.cc#L4578-L4624)读入缓存并标为未保存。[上游反例](https://github.com/blender/blender/blob/02f0899d78e374b63e7181d9061e1f7ab03419cc/tests/python/bl_blendfile_autosave.py#L184-L216)：原工程与外图是旧像素，恢复出新像素，但外图 Reload 后又回到旧值。画面看得到笔迹，不代表提交过。
3. **正式提交**：显式保存 A、E 外图或更新工程内正式打包的图，再记受管绑定与摘要。另进程只开交付件，不使用 autosave 或 quit.blend。外图方案带依赖一起移位，打包方案移开旧外图；核对 A、E、底图、不应改变的输出通道及重算后的像素。撤销只验当前会话，不要求冷开还带撤销历史。

证据等级：固定的上游源码和用例。工具箱的原生画笔、撤销、自动恢复与正式提交尚无新实跑；已通过的预制图冷开不替代这些用例。

### 整包资源不能代替保存遮罩

Blender 5.3 的 [Pack Resources](https://github.com/blender/blender/blob/02f0899d78e374b63e7181d9061e1f7ab03419cc/source/blender/editors/space_info/info_ops.cc#L162-L191) 会警告未保存的改图可能丢失。[批量路径](https://github.com/blender/blender/blob/02f0899d78e374b63e7181d9061e1f7ab03419cc/source/blender/blenkernel/intern/packedFile.cc#L273-L294) 跳过已打包的图，对未打包的外部图读磁盘文件，不写当前画笔缓冲。[单图 Pack](https://github.com/blender/blender/blob/02f0899d78e374b63e7181d9061e1f7ab03419cc/source/blender/editors/space_image/image_ops.cc#L3510-L3532) 则会对修改过的图调用[内存打包](https://github.com/blender/blender/blob/02f0899d78e374b63e7181d9061e1f7ab03419cc/source/blender/blenkernel/intern/image.cc#L1539-L1615)。

复验时用同一张已打包的 A 遮罩，记下旧包与新笔迹的像素。负例只做整包资源；正例明确提交该图，再保存工程。两件放到新位置、移走旧外图，在独立进程读取 A 的新旧像素，并确认 E 和底图未变。只看到“已打包”或操作返回成功都不能通过。此处为固定源码核对，未运行工具箱画笔。

### 外部遮罩必须检查真实写入目标

不同 Image ID 可以指向同一个外部文件。[Blender 5.3 的 Save All Modified](https://github.com/blender/blender/blob/02f0899d78e374b63e7181d9061e1f7ab03419cc/source/blender/editors/space_image/image_ops.cc#L2490-L2573) 在预查里用原始路径字符串找重复，报的是警告；执行仍遍历可写、路径有效的外部图像。保存选项另外[计算输出路径](https://github.com/blender/blender/blob/02f0899d78e374b63e7181d9061e1f7ab03419cc/source/blender/blenkernel/intern/image_save.cc#L100-L127)。[批量操作符](https://github.com/blender/blender/blob/02f0899d78e374b63e7181d9061e1f7ab03419cc/source/blender/editors/space_image/image_ops.cc#L2590-L2599) 不使用保存函数的布尔结果，返回 Finished 不等于所有图片正确落盘。

受管提交先解析外部目标，再写入。可独立编辑的 A、E 使用各自的作业内新文件，不复用源图路径；相对路径与绝对路径指向同一文件也算冲突。负例：两个不同 Image ID 初始像素相同，绑定同一有值的外图，分别画出不同笔迹；受管写入须在改动磁盘前拒绝，外图原摘要不变。正例：分配两个不同的新文件，只提交 A；移位冷开后验证 A 新像素、E 旧像素及其他依赖摘要。固定源码检查，未实测原生画笔或批量保存。

### 画笔先确定写入对象，再确定通道

[TextureCraft v0.6.1 固定源码](https://github.com/storytold/texturecraft/blob/34a196190fe2daa2f43017a0f32b254cca4836f2/crates/engine/src/painting.rs#L64-L197)先把选中项解析成实际图层或遮罩效果：实例内容可能写到源层，遮罩可能有自己的属主。内容画笔使用工具启用、贴图集支持和目标层声明三者的交集；非擦除的内容笔刷交集为空时拒绝。本项目借鉴检查顺序，不沿用其默认写回实例源层。遮罩写入 A 或 E 的灰度图，不把颜色笔刷的通道筛选误当成遮罩效果的输出范围；后者单独限制为 Roughness。

原生用例增加两组反例：选中的是实例而写入目标解析成源层时，独立编辑模式必须拒绝，或明确创建本地副本后才允许绘制；绘制笔刷请求 Metallic 而图层仅允许 Roughness 时，拒绝并核对像素和历史步数不变。正例允许集合的交集仅为 Roughness，完成一笔后立即核对 A、E、Base Color、Metallic 与未选的同名遮罩；然后执行撤销、重做、改参重算和移位冷开。遮罩属主、像素摘要、导出通道各验一遍。

最小数值参考（在仓外执行 `python3 -`，粘贴下列代码）：

```python
base, polished = 0.55, 0.20
def roughness(p, a, e):
    mask = max(p, a) * (1 - e)
    return round(base + (polished - base) * mask, 5)

# 加区、减区、留白区和半擦区。
strokes = [(1, 0), (0, 1), (0, 0), (.5, .5)]
assert [roughness(.25, a, e) for a, e in strokes] == [.20, .55, .4625, .4625]
assert [roughness(.75, a, e) for a, e in strokes] == [.20, .55, .2875, .41875]
assert {"Roughness", "Metallic"} & {"Base Color", "Roughness"} & {"Roughness"} == {"Roughness"}
assert {"Metallic"} & {"Base Color", "Roughness"} & {"Roughness"} == set()
```

证据：上游固定源码和四条合成算例断言，在 Linux 上已跑。算例只给预期值与通道集合，不证明原生笔刷、实例隔离、撤销或冷开。

### 撤销和冷开逐步比较原始遮罩字节

先固定同一张图的 ROI、取样顺序、位深和端序。每一步分别比对程序遮罩 P、独立加图 A、独立减图 E，另比粗糙度输出；Base Color、Metallic 和非目标遮罩与基线比对。按基线→加→减→撤销减→重做减→改参→只从正式交付冷开的顺序记录。均值、直方图或最终预览不够：把同一遮罩里的位置互换，统计量可完全相同，手工笔迹已经错位。原始值和导出编码分开核对，下面的摘要只针对解码后按固定顺序排列的 16-bit 数值，不是 PNG 文件摘要。

```python
from hashlib import sha256
from struct import pack

# Frozen synthetic 16-bit ROIs: two add pixels, two erase pixels, one untouched.
P0, P1 = (16384,) * 5, (49151,) * 5
Z = (0,) * 5
A = (65535, 32768, 0, 0, 0)
E = (0, 0, 65535, 32768, 0)
def digest(pixels):
    return sha256(pack('<5H', *pixels)).hexdigest()
def output(p, a, e):
    return tuple(round(65535 * (.55 - .35 * max(pi, ai)/65535 * (1-ei/65535)))
                 for pi, ai, ei in zip(p,a,e))
def step(actual, expected):
    return tuple(digest(channel) for channel in actual) == tuple(digest(channel) for channel in expected)
trace = [(P0,Z,Z), (P0,A,Z), (P0,A,E), (P0,A,Z), (P0,A,E), (P1,A,E), (P1,A,E)]
assert output(*trace[1]) == output(*trace[3])
assert output(*trace[2]) == output(*trace[4])
assert output(*trace[5]) == output(*trace[6])
assert output(*trace[5]) != output(*trace[4])
for stage, bad in [(3,(P0,Z,Z)), (4,(P0,A,Z)), (5,(P1,A,Z)), (6,(P1,Z,E))]:
    assert not step(bad,trace[stage])
swapped = (A[1],A[0],*A[2:])
assert sum(swapped)==sum(A) and sorted(swapped)==sorted(A)
assert not step((P1,swapped,E),trace[6])
print("PASS 5 planted negatives; exact 16-bit little-endian mask digests")
```

Linux 合成验收：检出五个故意注入的反例（撤销连带丢加笔、重做不生效、重算吞减笔、冷开丢加笔、像素错位但直方图相同）。这是验收探针，不是 Blender 的结果。接入实机时用原图 ROI 像素替换此处五点，另外核对全图的非目标区域与通道。

### 热预览与冷开分别验收

先让预览显示基线，再在工具箱把手的固定 UV 行内写一笔，只改 Roughness。预先选中笔迹内侧、最后一个受影响像素、紧邻的非零旧值（笔刷权重为零）和非目标贴图。先读内存中的遮罩像素，再检查**同一会话已打开的预览**，最后显式保存并另开进程读交付件。热预览取样前保持同一视图、预览缓存和显示设置，不做 Reload 或重建缓存；有数值读回就用固定采样，否则用同视图截图对照，不把截图颜色当原始像素。入口没有热预览见证时记为未测。

[Blender 5.3 固定源码](https://github.com/blender/blender/blob/02f0899d78e374b63e7181d9061e1f7ab03419cc/source/blender/editors/sculpt_paint/mesh/paint_image_3d.cc#L665-L731)在改像素前记录撤销瓦片，再按半开区间 `[x, x + size) × [y, y + 1)` 合并脏区。[单张图像入口](https://github.com/blender/blender/blob/02f0899d78e374b63e7181d9061e1f7ab03419cc/source/blender/blenkernel/intern/image_gpu.cc#L643-L672)进入[已有纹理增量更新或新建纹理的分支](https://github.com/blender/blender/blob/02f0899d78e374b63e7181d9061e1f7ab03419cc/source/blender/imbuf/intern/util_gpu.cc#L749-L819)。因此，已有预览可能漏更新，但冷开从正确像素建新纹理时正常。工具若提供脏区，验它覆盖实际改动的像素；允许对齐瓦片及扩边，不要求边界与笔迹逐像素相等。

合成反例（`python3 -` 后粘贴）：预览整个没刷新、漏传行末一格，两种错误都能同时通过内存像素和冷开检查。

```python
old = (38, 61, 94, 117, 142, 167, 196, 221)
new = (38, 61, 94, 117, 45, 95, 153, 221)

def check(cpu, warm, cold, normal):
    return (cpu == new, None if warm is None else warm == new,
            cold == new, normal == old)

assert check(new, new, new, old) == (True, True, True, True)
assert check(new, old, new, old) == (True, False, True, True)
edge_miss = (*new[:6], old[6], new[7])
assert check(new, edge_miss, new, old) == (True, False, True, True)
assert check(new, new, old, old) == (True, True, False, True)
assert check((*new[:7], 1), new, new, old) == (False, True, True, True)
assert check(new, new, new, (*old[:4], 45, *old[5:])) == (True, True, True, False)
assert check(new, None, new, old) == (True, None, True, True)
print("PASS one control, five faults, one unmeasured preview")
```

证据：固定上游源码＋合成对照。此处不证明 Blender 实际预览、撤销或冷开已通过；原生用例仍用同一把手、同一受管入口复验。


#### 控件响应、正确预览和全分辨率是三件事

[TextureCraft #1002 的合并提交](https://github.com/storytold/texturecraft/compare/25b70c0213d60c3e6d2096ce2a24c331d6cb676e...v0.7.1)是 v0.7.1 的祖先。兼容的分辨率切换会先显示旧 mip（低分辨率层），等新贴图完成再替换。[作者的上游测量](https://github.com/storytold/texturecraft/pull/1002)中，8K 填充层加 Blur 时，最长输入阻塞 0.223 秒，首次报告绘制完成约 1.620 秒，均不是 Blender 性能目标。[另一条开发历史的拖动测试](https://github.com/storytold/texturecraft/commit/60b4e8c93c2dd35e76766443e1d2e7ef7033c533)检查拖动期间持续发布新的非空预览缓冲，不证明缓冲内的像素已更新。

在同一把手试件记录三刻：本笔输入被接收、同一会话首次显示正确的见证区域、目标分辨率完成并读回。见证用两个不对称的 UV 样点及一个不改的邻点，先证明旧图没有新图样。新缓冲 ID、旧 mip、只改大小或编了新修订号都不算正确像素；固定 UV 顺序防止同直方图错位。全量重算和正式交付冷开另比原始像素和非目标通道摘要。只有截图时，把首个可辨认见证作为视觉记录；不要从截图反推原始位深或全分辨率结果。

`node` 合成探针（数组是预先选定的观察点，不是从 Blender 采得）：

```javascript
const rev=7, old=[900,900,120], wanted=[120,650,120];
const base={rev,t:0};
const seen=[
  {id:1,t:210,rev:6,size:128,p:old},        // retained preview
  {id:2,t:280,rev,size:128,p:old},          // fresh buffer, stale pixels
  {id:3,t:330,rev,size:128,p:[650,120,120]}, // same histogram, wrong UV order
  {id:4,t:430,rev,size:128,p:wanted},      // first correct visible region
  {id:5,t:700,rev,size:2048,complete:true,p:old},
  {id:6,t:820,rev,size:2048,complete:true,p:wanted}
];
const eq=(a,b)=>JSON.stringify(a)===JSON.stringify(b);
function receipt(ack,frames,recompute,cold,otherBefore,otherAfter){
  const right=f=>f.t>=ack.t && f.rev===ack.rev && eq(f.p,wanted);
  return [frames.find(right)?.t ?? null,
    frames.find(f=>right(f)&&f.size===2048&&f.complete)?.t ?? null,
    eq(recompute,wanted)&&eq(cold,wanted)&&otherBefore===otherAfter];
}
function check(actual,expected){
  if(!eq(actual,expected)) throw Error(JSON.stringify({actual,expected}));
}
check(receipt(base,seen,wanted,wanted,"S","S"),[430,820,true]);
check(receipt(base,seen.slice(0,3),wanted,wanted,"S","S"),[null,null,true]);
check(receipt(base,seen.slice(0,5),wanted,wanted,"S","S"),[430,null,true]);
check(receipt(base,seen,wanted,old,"S","S"),[430,820,false]);
check(receipt(base,seen,wanted,wanted,"S","changed"),[430,820,false]);
console.log("PASS 1 control / 4 counterexamples");
```

证据：上游版本关系与说明已核，合成探针 1 正例加 4 个反例行为符合预期。未实测原生预览时延或 Blender 冷开。

### 撤销建遮罩后，验下一笔的落点

[TextureCraft #307](https://github.com/storytold/texturecraft/issues/307) 报告：撤销建遮罩后面板显示遮罩已消失，但下一笔仍写进遮罩，把它重新建出来；缓存合成偶尔也与全量重算不同。[#398](https://github.com/storytold/texturecraft/pull/398) 修掉遮罩消失后的错误目标；[#320 的固定源码](https://github.com/storytold/texturecraft/blob/e0273f9d4266e6fade92571cea2207be99706eb3/crates/engine/src/session.rs#L1258-L1319) 补上遮罩恢复及实例覆盖的反向路由。[固定测试](https://github.com/storytold/texturecraft/blob/e0273f9d4266e6fade92571cea2207be99706eb3/crates/engine/tests/it/undo_mask_then_stroke.rs#L145-L211)核对目标和像素分配，不证明整张图、缓存或冷开一致。两个合并提交不在 v0.6.1 标签的祖先中，不据此推断固定发行包实测。

在同一工具箱把手的 Roughness-only 层预先标两个不同 UV 区域。先画内容第一笔，再创建空白遮罩。用独立副本跑三组：

- **对照**：不建遮罩，第二笔写到内容；两笔都有实际变更的坐标。
- **撤销建遮罩**：第二笔只写内容；遮罩保持不存在；第一笔、非目标素材与通道摘要不变。
- **撤销后先重做建遮罩**：第二笔只写恢复后同一属主的遮罩，内容仍保留第一笔。先重做再绘制，避免新笔清空重做历史。实例测试额外检查源遮罩始终不变。

每组先比实际写入属主及前后坐标，再比较同一参数下的热合成、完全失效后的重算和仅从正式交付冷开读出的贴图像素。缓存不符与写错属主分别判失败；最终画面看起来一样不能代替属主检查。下例合成层和遮罩结构只用于判定口径，基准值不代表 Blender 的实际遮罩合成公式。

```python
# (content, local mask or None, source mask, Base Color)
before = ((32, 0, 0), None, (0, 0, 7), (8, 9, 11))
after_undo = ((32, 91, 0), None, (0, 0, 7), (8, 9, 11))
after_redo = ((32, 0, 0), (0, 91, 0), (0, 0, 7), (8, 9, 11))
content_expected = (32, 91, 0)
mask_expected = (32, 0, 0)

def check(actual, expected, live, fresh, cold, composite):
    return actual == expected and live == fresh == cold == composite

assert before[0][1] == 0 and after_undo[0][1] == after_redo[1][1] == 91
assert check(after_undo, after_undo, content_expected, content_expected, content_expected, content_expected)
assert check(after_redo, after_redo, mask_expected, mask_expected, mask_expected, mask_expected)
# Undo writes to phantom mask; redo writes to layer; only visible output could pass.
assert not check(after_redo, after_undo, content_expected, content_expected, content_expected, content_expected)
assert not check(after_undo, after_redo, mask_expected, mask_expected, mask_expected, mask_expected)
# Instance source-mask spill, stale live cache, shifted write, cold-open loss.
assert not check((*after_redo[:2], (0, 91, 7), after_redo[3]), after_redo,
                 mask_expected, mask_expected, mask_expected, mask_expected)
assert not check(after_undo, after_undo, before[0], content_expected, content_expected, content_expected)
assert not check(((32, 0, 91), *after_undo[1:]), after_undo,
                 content_expected, content_expected, content_expected, content_expected)
assert not check(after_redo, after_redo, mask_expected, mask_expected, (0, 0, 0), mask_expected)
print("PASS two branch controls, six seeded faults")
```

证据：上游固定源码与本地合成检查；未运行 TextureCraft 或 Blender 的原生用例。

### 外部 UDIM：提交整套瓦片，不交混合版本

只在手工遮罩用外部 UDIM 时用此检查；单张或内嵌遮罩不额外加 UDIM 要求。[Blender 5.3 固定源码](https://github.com/blender/blender/blob/02f0899d78e374b63e7181d9061e1f7ab03419cc/source/blender/blenkernel/intern/image_save.cc#L645-L712)按序保存瓦片，遇到第一块失败便停止；全部成功才更新图像级文件路径、清生成标记。前面写成功的瓦片没有整组回滚；常规非副本保存的[单块完成函数](https://github.com/blender/blender/blob/02f0899d78e374b63e7181d9061e1f7ab03419cc/source/blender/blenkernel/intern/image_save.cc#L243-L266)还会清该图像缓冲的 dirty 标记。不能用“保存失败”推断磁盘无改动，也不能靠仍标 dirty 的瓦片重建本轮完整交付。

- **执行：** 在隔离的新输出目录按瓦片号记全量清单、实际绑定、解析后路径、解码像素及摘要。每块给不同的非对称标样。全部回读通过后才让本次产物成为交付入口；冷开只从该入口确认绑定与瓦片号一致。旧交付仍保持原状。
- **反例：** 令 1001 写成功、1002 写失败；上一次通过的清单、文件摘要和冷开结果必须保留，不接受单块成功。再测瓦片交换、工程仍引用旧路径，以及回执仍是上一版。只统计成功文件数量或比最终预览都不够。
- **复验命令：** 在 `node` 直接运行下列合成探针。它测试验收口径，不写磁盘、不执行 Blender。

```js
const tiles = [1001, 1002];
const old = {1001: "11,21,31", 1002: "41,51,61"};
const want = {1001: "11,80,31", 1002: "90,51,61"};
function probe({ failTile, swap, inPlace, badRef, staleReceipt } = {}) {
  const published = { ...old };
  const staging = {};
  const dest = inPlace ? published : staging;
  let complete = true;
  for (const t of tiles) {
    if (t === failTile) { complete = false; break; }
    dest[t] = want[swap ? 2003 - t : t];
  }
  const verified = complete && tiles.every(t => dest[t] === want[t]);
  const receipt = verified && !staleReceipt ? "new" : "old";
  const active = verified && !badRef && receipt === "new" ? staging : published;
  return {
    preserved: tiles.every(t => published[t] === old[t]),
    coldNew: tiles.every(t => active[t] === want[t]),
    coldOld: tiles.every(t => active[t] === old[t]),
    receipt
  };
}
function assert(ok) { if (!ok) throw Error("probe failed"); }
const pass = probe();
assert(pass.coldNew && pass.preserved && pass.receipt === "new");
const safe = probe({failTile: 1002});
assert(safe.coldOld && safe.preserved && safe.receipt === "old");
const mixed = probe({failTile: 1002, inPlace: true});
assert(!mixed.preserved && !mixed.coldOld && !mixed.coldNew);
assert(probe({swap:true}).coldOld);
assert(!probe({badRef:true}).coldNew);
assert(probe({staleReceipt:true}).coldOld);
```

证据：固定上游源码＋合成探针，2 个正常场景和 4 个异常场景均按预期判定。项目工具箱未运行原生 UDIM 画笔或失败注入；这项不改变首版进度口径。

### 图层缓存：只复用没有受本笔影响的下层

**证据：TextureCraft v0.7.1 固定源码、上游 [PR #1002](https://github.com/storytold/texturecraft/pull/1002)、7 条合成规则校验，2026-12-08。未执行其 GPU 渲染。** [选择下层边界](https://github.com/storytold/texturecraft/blob/f245cab2aa6789dc4fa0f0dc7d236ef9b1b68261/crates/ui-egui/src/gpu/set_compositor/lower_boundary.rs#L38-L59)只展开透明传递的普通组。有组遮罩、几何遮罩、局部效果或通道不透明度未满的组留在前景整体算；如果没有可分离的下层，就不取这条缓存路线。[刷新 GPU 下层](https://github.com/storytold/texturecraft/blob/f245cab2aa6789dc4fa0f0dc7d236ef9b1b68261/crates/ui-egui/src/gpu/set_compositor/gpu_below.rs#L16-L40)会在下层依赖含当前内容或遮罩属主时放弃缓存候选，避免上层一改、下层实际也受影响。下层仍合法且键相等才沿用旧缓存身份；[键输入](https://github.com/storytold/texturecraft/blob/f245cab2aa6789dc4fa0f0dc7d236ef9b1b68261/crates/ui-egui/src/gpu/underlay.rs#L12-L16)不只看图层数量，还接收工程、像素、辅助图、图片和实际下层。

低成本反例：用一个线性 Roughness 像素模拟满覆盖的两层，底色 0.2，两个子层 0.8 与 0.6。无组遮罩得到 0.6；整组按 0.5 混回底层得到 0.4；错误地把 0.5 分配给两个子层逐次混合得到 0.55。它说明不能为了提高缓存命中率跨过组边界。这是独立合成算例，不是 TextureCraft 像素测量。

```js
const mix=(base,x,a)=>base*(1-a)+x*a;
const near=(x,y)=>Math.abs(x-y)<1e-12;
const base=0.2, lower=0.8, target=0.6, mask=0.5;
const plain=mix(mix(base,lower,1),target,1);
const group=mix(base,plain,mask);
const wrong=mix(mix(base,lower,mask),target,mask);
if(!near(plain,0.6)||!near(group,0.4)||!near(wrong,0.55))throw Error("group boundary");
const old={key:"below:r1", owner:"brush-A", lowerDeps:["base"]};
const classify=(current)=>current.lowerDeps.includes(current.owner)?"bypass":
  old.key===current.key?"reuse":"rebuild";
for(const [current,expected] of [
  [{...old},"reuse"],
  [{...old,above:new Float32Array([0.6,0.8])},"reuse"],
  [{...old,key:"below:r2"},"rebuild"],
  [{...old,lowerDeps:["base","brush-A"]},"bypass"],
])if(classify(current)!==expected)throw Error("cache reuse boundary");
console.log("PASS: three group samples, four cache decisions");
```

**自研复测。** 同一工具箱用一次全量合成当真值，再跑四个动作：只改上层局部、改下层实际输入、上层与下层共享遮罩属主、普通组变成带遮罩的组。分别检查缓存沿用／重算／绕过与最终像素对照，尤其确认未画到的通道不漂移。记录首笔、热缓存、下层变更后首笔和松笔回读各自耗时；不要拿上游 8K 数字当本插件的速度指标。这个缓存方案只加速预览计算，不替代加减原图、撤销或冷开的验收。

### 取消重算后，旧预览可以看，不能作为新版回执

**来源｜MaterialCraft v0.5.0。** [发布源码](https://github.com/storytold/materialcraft/blob/c913d46dd0d04061be13b885212dc366e6a89123/crates/ui-egui/src/cook.rs#L94-L165)和[回归用例](https://github.com/storytold/materialcraft/blob/c913d46dd0d04061be13b885212dc366e6a89123/crates/ui-egui/src/cook_cancellation.test.rs#L73-L117)区分显示与捕获：取消 0.8 的重算后，可以继续显示 0.2，且 busy/dirty 均为假，但当前代不允许捕获。等旧工作退出，新的 0.8 真正应用后，捕获恢复。本证据只覆盖预览参数捕获，不证明所有导出均被阻止。

**验收。** 同一目标完成 A，再发起 B 并取消。允许 A 留在屏幕，但回执不能把 A 记成 B。真正重跑 B 后，检查实际代号、图、目标 UV、通道角色、固定位置的两点采样；Base Color 作为不变对照。另用两级嵌套组中的同名位图替换验证缓存：名称、尺寸、前缀、直方图都相同也要重算。[上游递归资源键](https://github.com/storytold/materialcraft/blob/c913d46dd0d04061be13b885212dc366e6a89123/crates/eval/src/cache_key.rs#L49-L104)读取嵌套图与资源内容；交付仍用独立校验值。

**实测边界｜合成。** 取消重算的检查为 1 个通过、7 个反例。两个各 102 字节的 8×2 BMP 解码对照保留相同前 64 字节和直方图，只交换一行左右区块：弱键仍命中 A（204/51），纳入嵌套资源完整内容后重算 B（51/204），另一行不变。未执行 MaterialCraft 测试套件或 Blender 原生重算。

### 标量遮罩的红通道要单独验

**固定源码＋离线探针，2026-12-08。** 当前分层工作流的图像信号在 `output: VALUE` 时要求 [Non-Color](https://github.com/tsist/blender-material-workflow/blob/41e5130083d7d4ff960e245697a8f8b2c542c5ec/procedural_contract.py#L650-L662)，并用 [Separate Color → Red](https://github.com/tsist/blender-material-workflow/blob/41e5130083d7d4ff960e245697a8f8b2c542c5ec/procedural_core.py#L323-L335)取遮罩。不是取 Alpha，也不是把 RGB 转亮度。用相同灰度填 RGB 的样图，容易让错误的通道在预览里蒙混过去。

**复验。** 放入四个独立 RGBA 色块：`(0,255,192,255)`、`(255,0,64,0)`、`(64,192,0,224)`、`(192,64,255,32)`。用线性数据读红通道，结果应对应 `0/255/64/192`；用局部加笔和擦除后，再看固定位置的原始值和实际送入粗糙度层的值。正式验收先用 Alpha 全不透明的对照排除透明语义，再用这组区分应用实际处理。离线 TGA 编解码探针可区分误接 Green、Alpha、转亮度、把红乘 Alpha、误做 sRGB 转换这五种替代结果。红乘 Alpha 是注入反例，不是 Blender 已证实行为；原生采样、画笔和冷开未执行。

### 设备丢失后恢复工程，不等于恢复最后一笔

**候选源码＋合成回执，2026-12-08。** TextureCraft [#1042](https://github.com/storytold/texturecraft/pull/1042) 尚未合并。其 [GPU 丢失处理](https://github.com/storytold/texturecraft/blob/0a6ae2502971c3da9a5858343fb4f48917115c40/crates/ui-egui/src/gpu_reset.rs#L61-L115)会把已修改工程写到恢复副本；画笔尚在操作或 GPU 的松笔提交仍待处理时，明确提示最后一笔可能丢失。保存失败才退回旧文件；旧文件存在不代表故障前状态恢复。候选的 [受控宿主](https://github.com/storytold/texturecraft/blob/0a6ae2502971c3da9a5858343fb4f48917115c40/apps/texturecraft/src/gpu_restart.rs#L28-L49)不自行重启，已重启进程也有防循环保护。

**复验。** 固定两处遮罩见证：A 写入并确认，B 分别停在 GPU 待提交和已确认，再触发受控故障。冷开时以受保护原件与恢复副本的 SHA、实际打开路径和原始像素分别核对：A 应可在成功恢复副本看到；B 只有提交完成且副本确实保留才计通过。保存失败而打开旧版记为回退，不能记恢复成功。离线回执验证了待提交、已提交、干净原件、落盘失败、受控不重启、二次故障禁止循环六种分支；没有触发驱动重置、运行上游测试或操作 Blender。

### Height 锚点改一笔，验下游磨损的邻域

**来源｜TextureCraft v0.7.2。** [固定源码](https://github.com/storytold/texturecraft/blob/49d74b4ef81a6beb263d30ce4526777a29dc33cc/crates/engine/src/anchored_micro_edit.rs#L20-L35)把 `microAnchor` 绑定到同一纹理集内、位于读者下方的锚点，读取其 Height。Micro Normal 是独立输入；[固定测试](https://github.com/storytold/texturecraft/blob/49d74b4ef81a6beb263d30ce4526777a29dc33cc/crates/engine/tests/it/generator_micro_details.rs#L78-L97)覆盖显式 Normal 输入及拒绝 `microNormal` 的锚点写法。

**验收。** 在工具箱把手的同一 UV 区域写一笔微高度；分别记录直接笔迹与由它派生的曲率／磨损。把同一版本的增量结果和清缓存全量重算比较：取笔迹中心、实际算子跨到的相邻点、远处留白，并核对未授权通道。撤销后按同一坐标比回基线，重做后再比全量；冷开另读交付贴图。增量改中了源像素，邻域结果仍可能是旧值。

**实测边界｜合成。** 7×7 零底图，中心 Height 从 0 变 64。用 `4×中心−上−下−左−右` 模拟局部派生：中心为 256，四邻均为 −64，远点为 0。与全量结果相比，正确增量 0 处差异，只刷中心漏 4 处，刷新区域错移一格漏 3 处，额外改远点错 1 处；撤销恢复基线。这是验收探针，不是 TextureCraft 算法、原生笔刷或实际磨损结果。


### 撤销后改走新笔，旧重算不得写回

**源码边界。** Blender 5.3 固定的[撤销初始化](https://github.com/blender/blender/blob/02f0899d78e374b63e7181d9061e1f7ab03419cc/source/blender/blenkernel/intern/undo_system.cc#L492-L519)与[普通推入](https://github.com/blender/blender/blob/02f0899d78e374b63e7181d9061e1f7ab03419cc/source/blender/blenkernel/intern/undo_system.cc#L535-L562)均有截去活动点之后历史的路径。这里借它设计插件验收；不能据此断言 Blender 原生画笔发生异步回写。

**复验。** 写 A 后写 B，撤销回 A。有两条独立通过路径：直接重做使 B 恢复；另开同一副本，撤销后在第三个位置写 C，B 不再可重做。让 B 的旧重算晚于 C 到达：C 与 B 都在历史第 2 步，回执须按事务身份核对，并用三个不对称像素核对产物；新步骤编号和相同像素直方图都不够。复查实际遮罩、目标通道、未编辑通道，再分别全量重算和冷开。

**离线对照。** B 像素 `[3,9,0]`，C 像素 `[3,0,9]`。直接重做 B、新分支 C 两组通过；拒收同历史序号旧事务 B、冒充 C 的旧像素、错历史序号三组。未执行 Blender 原生撤销或重算。

### 跨撤销块的笔迹：同时验边缘与刷新

**固定 Blender 5.3.0 源码＋离线探针。** [撤销块为 64×64](https://github.com/blender/blender/blob/02f0899d78e374b63e7181d9061e1f7ab03419cc/source/blender/editors/include/ED_paint.hh#L115-L118)，边缘按图像真实尺寸[裁切](https://github.com/blender/blender/blob/02f0899d78e374b63e7181d9061e1f7ab03419cc/source/blender/editors/space_image/image_undo.cc#L85-L102)。[撤销回放](https://github.com/blender/blender/blob/02f0899d78e374b63e7181d9061e1f7ab03419cc/source/blender/editors/space_image/image_undo.cc#L618-L656)恢复需要改的块、标记局部刷新，并将缓冲标为已修改。这是单张图的内部撤销网格，不是 UDIM 或插件烘焙分块。预览更新与实际像素回滚分开检查。

**复验。** 用 67×73 非对称遮罩。跨过 x=63/64、y=63/64 的四点另加右下角 (66,72)，边缘仅 3×9。留相邻未画点 (65,72)；撤销后逐点匹配起始遮罩，重做后逐点匹配新遮罩，同时核对预览，不把底图未变当作遮罩更新的证据。原生再读冷重开发布文件，不能用截图代替。

**离线证据。** 5 个目标像素正确变化的正例通过；拒绝少回一块、遮罩已恢复但预览未刷新、边角没重做、相邻像素串改、同直方图错位 5 个反例。这是合成检查，未运行 Blender 画笔、撤销或重做。


### 整图重置后，撤销不能只补旧块

**上游已修复，固定版本已核源码。** Blender [#163757](https://projects.blender.org/blender/blender/issues/163757) 记录过真像素回滚错误，不只是视口没刷新。[修复提交](https://github.com/blender/blender/commit/f8f0f0429fc31079d445e3d8cce0af34a6203049)是本项目 Blender 5.3.0 构建的祖先；[固定源码](https://github.com/blender/blender/blob/02f0899d78e374b63e7181d9061e1f7ab03419cc/source/blender/editors/space_image/image_undo.cc#L618-L648)按整图缓冲版本决定哪些块可复用，必要时恢复全部块并回写版本。图名、Image 身份与宽高相同，不代表底图缓冲还是当前历史步骤的底图。

**新增验收。** 隔离副本中保留同名、同尺寸的两份不同底图状态。在两个非相邻撤销块写笔迹；中间插一次实际重建底图缓冲的操作，再插一次材质参数改动，交叉撤销和重做。每个停点读笔迹两块和未画到的第三块，并核对材质参数。第三块必须回到对应底图，不能漏留另一版本的像素。只做同一缓冲里的连续笔迹是对照组，不能代替这组测试。本轮核了上游修复和祖先关系，未跑工具箱原生笔刷。

**整图像素才是最终判据。** 上游[逐步回归用例](https://github.com/blender/blender/blob/02f0899d78e374b63e7181d9061e1f7ab03419cc/tests/python/sculpt_paint/texture_paint_undo_test.py#L198-L223)保存打包、切换图源、重建底图和每笔后的完整像素，沿全部历史逐步撤销、再逐步重做；[读回](https://github.com/blender/blender/blob/02f0899d78e374b63e7181d9061e1f7ab03419cc/tests/python/sculpt_paint/texture_paint_undo_test.py#L29-L33)是实际浮点像素，不是缩略图。工具箱测试可借用这套序列：三点用于定位，最终用完整像素摘要判定每一步；同图名、同预览甚至端点正确，都不能跳过中间步骤。上游用例不验证本插件的加减遮罩组合、全量重算或冷重开，均另验。2026-12-09 核读用例，未执行。

### 一次保存多个遮罩，逐张核验后再提交

**固定 Blender 5.3.0 源码＋离线探针。** [Save All Images](https://github.com/blender/blender/blob/02f0899d78e374b63e7181d9061e1f7ab03419cc/source/blender/editors/space_image/image_ops.cc#L2544-L2573)逐张处理图像：已打包图走内存打包；可写外图走各自的保存。外图失败会记录结果，但后续图仍可继续处理；[操作入口](https://github.com/blender/blender/blob/02f0899d78e374b63e7181d9061e1f7ab03419cc/source/blender/editors/space_image/image_ops.cc#L2596-L2600)返回 `OPERATOR_FINISHED`，不把逐张结果当返回值。操作结束不代表加、减两张遮罩一起提交，也不会回滚已写完的图。

**复验。** 在工作副本固定本批加遮罩 A、减遮罩 E、重算输出各自的图像身份和预期像素摘要。逐张验保存报告，再从同一交接目录冷重开，核对三者全部命中本批；内嵌遮罩要求实际像素回读，外部遮罩验证实际写入文件。一张失败就保留上一版完整交付件，不把新 A 和旧 E 发布在一起。此规则针对一次工作批次，允许本来未修改的图沿用原摘要。

**离线证据。** 同批三项匹配且无写入错误的正例通过；仅 A 新、仅 E 新、两张新但重算结果旧、缺内嵌 E、回执报错五项拒绝。未在 Blender 触发写入失败或验证重开。

### 智能遮罩迁移时重绑内部锚点

**TextureCraft v0.7.2 固定源码，2026-12-09。** [`.tcmask` 应用](https://github.com/storytold/texturecraft/blob/49d74b4ef81a6beb263d30ce4526777a29dc33cc/crates/engine/src/smart_masks.rs#L250-L285)一次替换目标层遮罩。同名但内容不同的图先保留接收件原图，再给入库图分配不冲突的名字并重绑读取端。[遮罩复制](https://github.com/storytold/texturecraft/blob/49d74b4ef81a6beb263d30ce4526777a29dc33cc/crates/engine/src/smart_masks.rs#L300-L321)为效果分配新 ID，手绘像素适配目标分辨率，内部锚点跟到新 ID；跨出遮罩的锚点拒绝迁移。它提供的是可撤销的配方替换和像素适配，不是把旧笔迹按新模型形体投射。

**可借鉴的验收。** 在接收工具箱预置同名但不同内容的图；加载含生成器、手绘及内部 Height 锚点的遮罩。核接收件原图不变、遮罩读入库图正确摘要、读取端指向新锚点、目标纹理尺寸正确且非对称笔迹未错位。再给外部锚点做负例：导入失败后原遮罩、资源表和撤销历史都不变。新 UV 的贴合另做实测。[上游用例](https://github.com/storytold/texturecraft/blob/49d74b4ef81a6beb263d30ce4526777a29dc33cc/crates/engine/tests/it/user_smart_mask.rs#L139-L212)覆盖同名资源、内部锚点和外部锚点拒收；本轮只读源码与测试，未执行 TextureCraft，也未新增 Blender 动作。

**迁移到本插件的做法。** 当前 [配方校验](https://github.com/tsist/blender-material-workflow/blob/0f39fcf0c62ee71f8264e807b52d18722ed20388/procedural_contract.py#L484-L494)只认全配方内的唯一信号 ID，[信号引用](https://github.com/tsist/blender-material-workflow/blob/0f39fcf0c62ee71f8264e807b52d18722ed20388/procedural_contract.py#L522-L539)必须能解析，[遮罩入口](https://github.com/tsist/blender-material-workflow/blob/0f39fcf0c62ee71f8264e807b52d18722ed20388/procedural_contract.py#L728-L739)要求 VALUE，[外图](https://github.com/tsist/blender-material-workflow/blob/0f39fcf0c62ee71f8264e807b52d18722ed20388/procedural_contract.py#L915-L936)要匹配声明的路径与 SHA。这不是分组导入器。首版可移植预设从遮罩根向上收齐实际用到的信号与图像，导入时分配新 ID 并按同一映射重写整条引用。先隔离校验，再替换目标遮罩。遇到边界外引用就标出缺项，不能按接收工程的同名信号自动补齐。离线小图通过完整依赖，拒绝缺 Height（即使接收工程同名）、缺图像和成环；未执行插件导入。

### 画笔停手与现场交接分开验

[Material PR #3 的现场交接快照入口](https://github.com/tsist/blender-material-workflow/blob/0f39fcf0c62ee71f8264e807b52d18722ed20388/handoff.py#L49-L76)只接收 Object Mode。它遍历整个工程的图片，跳过渲染和合成结果；任何普通图片有未保存像素都会拒绝，包括与工单无关的图片。UDIM 和序列不走这个静态入口。通过预检后才建快照目录。

- 原生验收分两次取证：先留加减笔、撤销和重算的现场证据；再在隔离副本保存目标图并返回 Object Mode，核对写入内容后交接。目标图无误但仍报未保存时，先查同一副本内其他图，只保存或移除允许改动的副本项。交接成功只代表收到了保存后的静态状态，不能追认笔迹历史。
- 2026-12-09 源码镜像探针：一般干净项目、脏渲染结果两正例通过；仍在绘制模式、目标图未保存、无关图未保存、干净 UDIM 四个反例均拒绝。测试仅复现源码的模式和图像预筛，不包含实际插件快照、笔刷或 Blender 保存。

### 路由记录要能解释笔迹落在哪张图

[Blender 5.3 Texture Slots](https://docs.blender.org/manual/en/5.3/sculpt_paint/texture_paint/tool_settings/texture_slots.html)有两条入口：Material 取所选材质绘制槽；Single Image 取明确选择的 Canvas 和当前活动 UV。只截 Image Editor 或记材质槽号都不够。记录实际模式；Material 另记面材质槽和材质的笔刷槽，Single Image 另记 Canvas 和活动 UV；两条都记录目标 Image 数据块身份。

验收用同一面、同一点和两套故意错开的 UV。同名或同尺寸的对照图不代替目标图。确认目标图仅预期像素变化，另一张图及错 UV 位置保持原值。2026-12-09 合成判定：两条正确路由通过；错绘制槽、错活动 UV、参数正确但像素落到对照 UV、串改旁图、缺实际模式证据五例拒绝。此处坐标是测试数据，不代表已跑 Blender 原生笔刷。
