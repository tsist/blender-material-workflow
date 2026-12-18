# Surface 程序化与混合材质

> 本文保留研发时的接口与示例。独立发行版请先按[根目录说明](../../../README.zh-CN.md)构建。历史审计目录、试件和内部构建脚本依赖各自工作区。命令中的工程、回执与请求路径需替换为本次真实输入。

通过 `surface procedural --request PATH --expected-sha256 SHA` 运行。模块入口为 `surface_workflow.procedural.execute(params, *, blender, jobs_dir, timeout=600, core=None)`。参数是外层已由 `Frozen.json` 按请求文件摘要读取的字典。返回普通字典，失败抛 `jobs.Failure`。仅支持 Windows Blender 5.3.0 02f0899d78e3 和随包重建的 surface-core。不能把此配方传给旧 compose。

## 首次制作

把下面的路径、摘要和对象名换成已核实的本地工程。颜色是线性 RGB。纯程序无需任何已存在的 UV 或面属性。

```json
{
  "schema":"surface.procedural.v1", "op":"plan",
  "source":"C:/SurfaceDemo/example/part.blend", "expected_sha256":"<64 位小写十六进制>",
  "object":"Part", "slot":0, "expected_material":null,
  "edit":{
    "op":"create", "name":"Grain", "paths":{},
    "recipe":{
      "schema":"surface.procedural.recipe.v1","id":"finish","revision":1,
      "registration":"local","uv":null,"images":[],"unbound":[],
      "fields":[{"id":"grain","period_mm":1.5,"seed":701,"detail":2,"roughness":0.52,"contrast":3.2}],
      "layers":[{
        "id":"shell","kind":"base","strength":1,"enabled":true,
        "inputs":[
          {"port":"shell.base_color","channel":"base_color","source":{"kind":"noise","field":"grain","low":[0.012,0.036,0.065],"high":[0.095,0.32,0.31]}},
          {"port":"shell.roughness","channel":"roughness","source":{"kind":"constant","value":0.42}},
          {"port":"shell.metallic","channel":"metallic","source":{"kind":"constant","value":0.36}}
        ]
      }],
      "masks":[]
    }
  }
}
```

1. `plan` 会在后台打开工程、编译配方并在内存中建图。先检查 `report.target` 的目标、写通道、区域、尺度与图像。无工程输出。
2. 保留输入，把 `op` 改为 `run`，补入上次返回的 `plan_sha256`。调用外层命令时需重新计算本次请求文件的 SHA-256。源文件、目标、配方、图片或实现变更后重新预演。
3. 只取 `phase=verified` 的 `candidate` 与 `candidate_sha256`。每次新建隔离目录，独立重开再查几何、材质、内嵌图像与其他槽。失败目录只用于排错。回执永远不代表审美签收。
4. `verify_request` 可在另一个作业目录复验。独立副本只需将其中的 `source` 和摘要换为当前文件及其真实摘要。只读查看改动可把 `op` 改成 `inspect` 并去掉 `expected_record`。发现未知手改会阻止自动接续。

## 信号与混合

沿用 [Surface 图层与 PNG 声明](../layers/README.md) 的端口、图层顺序、色彩空间、通道、法线与高度语义。程序化增加 `fields`、`masks` 和 `noise` 源。至少一个有效场或朝向遮罩。无图且无 UV 时显式 `uv:null`，只允许常量和噪声源。图像、UV 棋盘格以及切线输入必须指定实际具名 UV。单图块坐标逐三角形核对 0–1 与非零面积，图像按原摘要和角色装入新材质并打包。运行时不会切换、创建或修理 UV。计划内的基础层和覆盖层可各自选择常量、噪声或图像。

- `period_mm` 是三维噪声基频的一个输入单位对应的毫米数，范围 0.001 至 100000。它不等于每个随机斑点的直径。物体局部坐标逐轴乘世界矩阵列长和公制比例，除以该尺度后再加种子偏移。位置跟随物体，非等比缩放通过显式刷新校正。种子为 u32，细节 0–12，粗糙度 0–1，对比度 0.01–32。噪波可复用到基础色、粗糙度、金属度、清漆权重及粗糙度、覆盖或露底。
- 每个 `over` 或 `roughness` 层可有一条独立朝向遮罩。例如给名为 dust 的覆盖层设置下列一项。除非确有绑定，否则省略 `field` 与 `variation`、`region`、`guard`。无修正传空数组。

```json
{"layer":"dust","up":[0,0,1],"start":0.15,"end":0.94,"field":"grain","variation":0.72,
 "region":"Coatable","guard":"Guard","corrections":[
   {"id":"wipe","anchor":"Wipe","amount":-0.45},
   {"id":"repair","anchor":"Patch","amount":1}
 ]}
```

世界空间真实面法线点乘单位向量 `up`，在 `[start,end]` 做 smoothstep，再乘 `1-variation+variation*field`。修正按顺序向 1 或 0 插值，比例为有符号量的绝对值。最后应用允许区、禁改区、原层遮罩、启用和强度。禁改只约束指定覆盖层。权重从原生节点组的 `W:<层 ID>` 读取。`face_estimates` 仅统计未混入噪声和修正的面朝向。遮蔽、光线可达性、邻件接触不在本模型内。

属性须为目标网格已有的二值 FACE FLOAT、INT 或 BOOLEAN，名称独立且覆盖目标槽。修正必须至少命中一个允许面。转用时由上游负责同名属性的语义对应，不按顶点号或最近距离猜测。当前只允许无修改器、无动画及形态键、公制、无剪切和正行列式的本地私有静态网格。新建选择空 DATA 槽，或给尚无槽的网格指定槽 0。外链工程、共享和实例化风险均拒绝。

## 续编和换件

以当前候选的 `verify_request` 为起点。把 `op` 改回 `plan`，将外层 `expected_record` 移入 `edit`。每次给出未占用的 `edit.name`。预演通过后按上面的方法提交。下列是可选的 `edit` 字段组合。

| 操作 | 除 op、name 之外的字段 | 效果 |
|---|---|---|
| create | recipe、paths | 给空槽建新实例 |
| edit | expected_record、change | 修改一项并增加配方修订号 |
| adopt | expected_record、layer、value | 接纳一个与 inspect.changes 完全一致的原生强度改动，含零 |
| refresh | expected_record | 只接受矩阵或公制比例改变，原位置数据、UV 和锚点必须仍匹配 |
| reuse | donor | 外层目标是另一文件的空槽。donor 使用来源 verify_request 中除 schema、op 之外的所有字段。使用具名 UV 时另传 fit={uv,agent_confirmed:true,basis}，确认真实目标坐标、位置与比例。无 UV 来源禁止传 fit。重新核实来源，再按目标网格重建独立实例 |

`change` 的闭合形状见 [contract.py](contract.py)。例如 `{"op":"field","field":"grain","parameter":"seed","value":812}`、`{"op":"append","layer":"dust","correction":{"id":"repair","anchor":"Patch","amount":1}}`、`{"op":"amount","layer":"dust","id":"repair","value":-0.9}`。也支持单层 strength、enabled 和按原 ID、原摘要换 PNG，图像尺寸、位深、角色与端口不变。PNG 路径仅用于当前操作。原生节点组的公开强度可脱离插件编辑并另存。受管记录存在材质关联的内嵌文本中。不能接纳任意重接节点。

原生交接只需打包的候选文件。贴图交换另走 assembly-export 的完整白模、切线、重叠、通道与解码检查。仅接受明确绑定的具名 UV 和支持的不透明通道。世界朝向效果固定在导出姿态，硬边遮罩会受分辨率和线性过滤影响。原生版应保留用于换件或后续修改。程序化回执不会声称已经交付标准图。
