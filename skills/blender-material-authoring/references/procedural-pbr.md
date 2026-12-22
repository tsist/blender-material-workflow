# 程序化与混合表面

可平铺材质先按[单周期方案](tile-baking.md)构造周期场并复验每个输出。局部三维 Noise 的 `period_mm` 只是纹理尺度，不能保证 U/V 跨边相接。物体本地场、面域遮罩与原点依赖仅供指定模型，不能直接当独立材质。

先看目标是否有可用 UV，哪些细节必须留在具体位置，交付是否要求贴图。以材料工艺、实物尺度和镜头距离选信号。大面积基材可用物体局部三维噪声，局部图案用具名 UV。积灰看朝向，手印和擦拭看接触，禁改区优先。朝向不能证明遮挡、磨损史或水流方向。不要把噪声直接当作木纹、织法或自然磨损。

## 三种可改填的请求

- [最小纯程序](../assets/procedural-basic.json)用一个底层和毫米尺度的局部噪声。适合无 UV、无区域属性的私有网格。更换对象名、工作副本和摘要即可试预演。
- [带几何修正](../assets/procedural-pure.json)用法向与 up 的点积、start 与 end 设定过渡区间。region 约束允许范围，guard 覆盖禁区。模板假定有 Coatable、Guard、Wipe、Touch 等二值面属性。先核对面域语义，按真实网格替换。缺锚点时不要猜测。没有局部要求可从最小模板开始。
- [混合贴图](../assets/procedural-mixed.json)在既有 UV 上叠加区域图案。除上例还需要 Mark。填入实际 PNG 路径、摘要、位深、尺寸、采样通道、角色与端口。保留已有 UV 和活动层。无 UV 仍可做原生程序材质，禁止把它当成已交标准贴图。覆盖不足的部位交给上游。

只用静态、本地、单用户、正向且无剪切的私有 DATA 网格。先核实场景为公制，正式审看、交换和高度图要求一单位一米。不支持此分支带修改器或变形。按实物选 period_mm，用 seed 锁定位置。detail 与噪声 roughness 影响频谱，材质 roughness 是独立通道。底色与绒光色为线性 RGB，其他标量分开调节。换件看相同物理尺寸内的颗粒密度，再看实际网格与贴花位置。

## 实施

1. 用公共 `surface inspect` 查工程、槽和身份。预演使用 `surface procedural --request PATH --expected-sha256 SHA`。所有操作都给本次请求文件的真实字节摘要，全局 `--jobs-dir` 与 `--timeout` 放在 surface 之前。检查 `data.report.target` 内的 channels、recipe、binding、routes、changes 以及同级报告中的 data.report.protected 旁件摘要。
2. 意图无误后复制该请求，将 op 改为 run，顶层加入预演返回的 plan_sha256，重新计算请求摘要再执行。只用 phase=verified 且 independent_reopen 为真的候选。另起副本时用返回的 verify_request 复核。程序化响应的 candidate、candidate_sha256、receipt 与 receipt_sha256 都在 data 这一层。用 kind=procedural 接入[审看](acceptance-and-delivery.md)。
3. 返修时以 verify_request 为底，保留 source、expected_sha256、object、slot、expected_material 和 schema，把顶层 expected_record 移入 edit，顶层 op 改 plan。传入新名称和一处明确变化。下例需已有 Patch 面属性和 dust 遮罩。完成后照第二步运行，确认禁区、旧修正及旁件不变。

```json
{"edit":{"op":"edit","name":"Dust B","expected_record":"<record_sha256>","change":{"op":"append","layer":"dust","correction":{"id":"repair","anchor":"Patch","amount":1}}}}
```

4. `edit.op=refresh` 用于变换后的重算，保留 name 与 expected_record，去掉 change。无插件改过强度时先用顶层 inspect，去掉顶层 expected_record。仅在 changes 恰好识别一项时，用 edit.op=adopt、layer、value 明确接纳。值为 0 仍是有效改动。未知手改保留工程另议。
5. 换件时用目标空槽与 expected_material=null。edit 指定 op=reuse、name 和 donor。donor 取源 verify_request 除 schema 与 op 的全部字段。供体用了具名 UV 时另给 edit.fit，例如 `{"uv":"FinishUV","agent_confirmed":true,"basis":"两套展开方向、图案位置和实际比例已比对"}`。纯程序无 UV 模板不传 fit。核实真实方向、尺度和套准再确认。按[公共入口](public-cli.md)核对当前动作。

验收时在同一灯光下看全件与局部，改物体朝向时重新计算上表面，禁改区与受保护图案不得受影响。换光检查接缝与粗糙高光。交换版会固定导出姿态，无法继续动态响应朝向。保留原生主工程用于返修。
