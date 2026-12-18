# 审看、返修与交付

## 先确定要看什么

关键物体先锁定用途、实际尺寸、最近画幅、参考证据和禁改区。以两种不同的光向判断材质。浅色高光方向正好相反时先排法线方向和切线 UV。高光总固定在同一纹理位置时先查基础色是否混入了光照。

| 检查点 | 视角和可复核证据 | 必须退回的例子 |
| --- | --- | --- |
| 材料身份 | 同一中性灯光下并排观察整件与参照图 | 喷漆像裸金属，瓷釉像塑胶，丝绒只剩一块亮色 |
| 宏观组织 | 正面、侧后、底面看分件边界与新旧区域 | 不同部件串色，磨损均匀包边，禁改区被改款覆盖 |
| 中尺度结构 | 接触面、边角、沟槽与相邻遮挡件 | 手触区在不受接触的内腔，沟槽移动后积灰留在旧位置 |
| 微表面与反射 | 近景与掠射光看高光宽度、方向和粗糙变化 | 凹凸反转、起伏叠加两遍、亮边跳断或纹理压平 |
| 物理尺度 | 用已知尺寸估算颗粒间距、织物或加工纹密度 | 同料在相邻件大小明显不一，贴花拉伸或漂移 |
| 连续性 | 灯光换侧，接缝、折角、背面和远景缩图都看 | 换光仍有竖直断线、漏底、扩边污染或摩尔纹 |
| 交换保真 | 每个引擎内原生对重建，并对照通道原值 | 槽接错、细节失真、改款混入旧图、未改部位改变 |

先看整体缩略图再按最近用途查看原尺寸。个人工作记录可写明不适用项和原因。正式目标要求的检查若未执行，保留待核。按项目约定，主角特写另请未参加制作的人独立只读复核。技术复验、画面判读与用户审美认可分开。

## 作者候选审看

保存完整的来源作业和可信回执。先复制[镜头清单示例](../assets/inspection-plan.json)，它以控制器为例，必须按新对象调整 scene、context、包围盒、检查点、引擎、光向和输出尺寸。

- eye 与 aim 为世界米制，正交 span 为横向米数。先在中性光下试整件主视角，再补背面、代表性局部和接缝。context 只列留在场内、无需纳入主体构图的旁件。必查目标不得排除。
- 每项 check 给唯一 id、object、slot、question 和左上原点归一化矩形 area [左,上,右,下]。射线命中只证明检查框内某点可见。微弱瑕疵必须看原图。左右光向用 left、right，引擎用 CYCLES、BLENDER_EEVEE。每个关键视角均应覆盖约定的灯光和引擎。超过单次预算时按组拍摄，保留总镜头表，按版本逐项勾对。
- 调用 `surface inspection --request PATH --expected-sha256 SHA`，SHA 是本次请求文件字节摘要。请求不是镜头清单本身。以下为批次示例。单件改 kind 为 single，普通取用用 reuse。

```json
{"schema":"surface.inspection.v1","op":"capture","kind":"batch",
 "file":"C:/SurfaceDemo/sample/candidate.blend","expected_sha256":"<candidate_sha256>",
 "receipt":"C:/SurfaceDemo/sample/receipt.json","receipt_sha256":"<receipt_sha256>",
 "checklist":"C:/SurfaceDemo/sample/plan.json","checklist_sha256":"<plan_sha256>"}
```

从当前 verified 响应的 data.receipt 取 candidate 和 candidate_sha256。单件和批次用 data.receipt_path，reuse 用外层 data.receipt_file。检查 `targets_without_check`，缺目标先补拍。不重写已有图或证据。

1. capture 后保留 `data.evidence` 和 `data.evidence_sha256`，在原请求中增加这两项，改 op 为 verify，沿用作业根复核。
2. 打开 `frames[].file` 的每一张实图。按机位、光向、引擎和问题逐条判读。以 controls 中的有序图片摘要定位每项。Agent 负责判读，程序不代替审美确认。
3. 沿用 verify 请求，把 op 改为 record 并加 review。所有检查点都要填。任何一项 return，decision 就是 return。每组证据限一份新记录。重拍才可再次记录。

```json
{"reviewer":"审看人和范围","decision":"return","findings":{
 "joint":{"verdict":"return","notes":"背面中央断线在左右光下都能看到","images":["<按 controls.joint 顺序逐项填写>"]}
}}
```

4. 用 verify 请求加 `record_sha256` 并改 op 为 verify-record 再查。保存实际意见和版本摘要。任何图、场景、清单、来源或实现变化后重新核对并拍摄。此流程保持 accepted=false。

## 两版交接

先核对 [UV 交接条件](uv-handoff.md)，以定稿 UV 白模的只读副本为起点。每版单独保留原生可编辑工程、回执和参考，核验无插件打开与使用、贴图内嵌以及装回插件后真实改一处再独立重开。工作分支签收不能代替这些步骤。标准图交接另存清单和贴图，避免跨版本复用错误。以下两个入口均使用独立请求文件及其小写 SHA。

```json
{"file":"C:/SurfaceDemo/sample/author.blend","expected_sha256":"<author_sha256>",
 "white":"C:/SurfaceDemo/sample/white.blend","white_sha256":"<white_sha256>","resolution":2048,
 "targets":[{"object":"Body","slot":0,"uv":"SurfaceUV"}]}
```

1. 执行 `assembly-export`。逐槽列出目标，核对源与原白模摘要、已用槽以及 `coverage.scope`。整件要求 all_mesh_faces，partial 必须逐项说明缺失。遇到异常数据或物性缺失时停止该交付。留存外部可信的 manifest_sha256。
2. 将白模副本、原名 PNG 和公开 manifest.json 放到新的交接目录，独立传递摘要。另起干净进程运行 `assembly-receive`，请求如下。接收者无需作者工程和插件。只提交接收方持有的路径。

```json
{"white":"C:/SurfaceDemo/handoff/white.blend","white_sha256":"<white_sha256>",
 "manifest":"C:/SurfaceDemo/handoff/manifest.json","expected_sha256":"<manifest_sha256>"}
```

3. 检查 independent_reopen、coverage.domain、targets、blend 与 blend_sha256。接收端只能按可信声明核对，无法识别被重新背书的错误物性或 UV。按[原生接法](pbr-channels-and-layering.md)核对各通道。
4. Cycles 原生对 Cycles 重建，EEVEE 原生对 EEVEE 重建。两引擎间另外观察材质特征。两个版本分别完成全套后，再在同一镜头比较改款方向和禁改区。不要只交一份渲染或总误差值。
5. 在最终目录独立重开验证无丢失、无不应保留的本地依赖。保留贴图约定、尺度、组合方式、来源许可、限制与接收记录。再按任务实际需要补目标引擎、缩图、性能或动画时序测试。未授权的正式入库和外发留待单独决定。


## 同机位复核

按[配对请求](../assets/pair-capture.json)和[四机位示例](../assets/pair-plan.json)改填。示例针对双槽波面，重新按实际对象摆放、定尺度、写检查点。使用 `surface inspection` 和独立的请求文件摘要。

1. 从作者 verified 响应核对候选、摘要与回执。程序化来源 kind=procedural，取 data.candidate、candidate_sha256、receipt、receipt_sha256。其余沿用单件审看字段。确属独立来源才使用 external 和外部可信摘要。禁止绕过作业登记。
2. 从接收返回的 data.blend、blend_sha256、receipt 填 receiver。接收回执的摘要是原回执文件 SHA-256。保留接收作业目录。填白模和公开清单及各自可信摘要，targets 按公开清单顺序只抄 object、slot、uv。domain 必须与交接一致。整件要求 all_mesh_faces。局改后仍检查全部沿用槽。局部交接标 partial。
3. capture 后沿用同一请求，将 op 改为 verify 并补 evidence 和 evidence_sha256。打开每个 frames[i].author.file 和 receiver.file 对照，按 controls 中对应的 index、视角、光向和引擎判读。统计只供定位。过期或不完整须重新拍摄。
4. 在 verify 请求上将 op 改成 record，加入 review。下方示例仅演示结构，images 必须原样使用对应控件的完整数组。observations 和它逐条同序。每个检查点都要出现，存在返工项时总意见为 return。登记后在 verify 基础上改用 verify-record 和 record_sha256 复查，去掉 review。

```json
{"review":{"reviewer":"<审看人>","domain":"all_mesh_faces","decision":"return","findings":{"highlight":{"verdict":"return","notes":"重做凹凸交换","images":["<将整个数组替换为 controls.highlight>"],"observations":[{"author":"色带向外变暗","receiver":"边缘生出白线","comparison":"高光形状改变，退回"}]}}}}
```

5. 主角整件用 `op=verify-delivery` 复查。在 verify-record 的输入上增加 `"views":{"whole":"whole","back":"reverse","seam":"joint","close":"ridge"}`，填本次四个不同的机位 ID。要求整件全槽、全景有两光向、反向全景、接缝和近景、四个机位与各槽双引擎、逐项通过。工具能核验角度、覆盖、证据版本和记录。Agent 仍需看实图确认命名机位看到了真实问题部位。scope_verified 不能代替独立复审和用户认可，accepted 保持 false。

## 版本与禁改区

使用 `surface revision-check --request PATH --expected-sha256 SHA` 和[两版请求](../assets/revision-check.json)。使用同一白模、同一对象与槽、UV、分辨率、通道集合和解释。预期改款要引入绒光时先在初版保留对应通道，可将权重设为零。每个声明的角色都须真实改变，未声明的图须逐字节不变。声明列表只列实际改变的槽。protect 为等尺寸、非隔行、8 或 16 位单通道灰度 PNG，非零像素禁止改动，坐标原点在左下。明确无保护要求才填 null。为线性过滤留出缓冲。独立分辨率的图应使用适配其像素网格的保护范围。版本检查仅覆盖声明的标准图，须另查几何、接线、照明和过滤后的实际画面。

高光附近出现新亮边时，对照原生高度和法线。默认展平最终法线。能追溯到原始独立法线和高度时，在 assembly-export 对应目标加 `"height_mode":"separate"`，要求两图各为 64 到 2048 像素方图。按[独立接法](pbr-channels-and-layering.md)恢复，不叠加两次。此模式会交出两张整图，包括所选面以外的像素。先核实交付许可，再切换。

混合纹理同时核对最终显示尺寸与局部原尺寸。EEVEE 远景若细颗粒变软，应在同一镜头下分别改变贴图尺寸、输出画幅，并补近景。只提高贴图尺寸未必能恢复小画面中的细节。按目标画幅判断，保留失败记录。正式接收仍依赖原生外观时应明确退回标准图，不能用近景通过替代远景。
