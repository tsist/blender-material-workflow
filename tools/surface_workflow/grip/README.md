# Surface Grip 0.1.0

> 本文保留研发时的接口与示例。独立发行版请先按[根目录说明](../../../README.zh-CN.md)构建。历史审计目录、试件和内部构建脚本依赖各自工作区。命令中的工程、回执与请求路径需替换为本次真实输入。

面向已冻结网格的独立 Rust 库。`surface_workflow.grip.extract(obj, index, spec)` 仅读取 Blender 当前场景的指定物体与有效槽，返回可直接交给 `surface_grip::execute(&serde_json::Value) -> Result<serde_json::Value,String>` 的对象。没有注册动作、常驻服务或项目写入。测试版 `surface-grip.exe` 从 stdin 读一个 UTF-8 JSON，成功返回 `{"ok":true,"data":...}`，错误返回 `{"ok":false,"error":"..."}` 并退出 1。**只有 data.state 为 ready 才能继续**。

## 从 Blender 调用

按项目约定把 `C:\SurfaceDemo\tools` 放在宿主的模块路径中。先冻结源工程、目标和路径，更新依赖图。以 [example.json](example.json) 和 B0 试件 为例。`approved_dir` 是调度端已批准、已创建的空目录。

```python
import json
from pathlib import Path
from surface_workflow.grip import extract

spec = json.loads(Path("C:/SurfaceDemo/tools/surface_workflow/grip/example.json").read_text("utf8"))
spec["exports"] = {k: str(approved_dir / (k+".png"))
                   for k in ("weight","baseline","add","erase","guard")}
request = extract(bpy.data.objects["Case_B"], 0, spec)
```

小样提取后的请求 · 小样结果 · 全信号 spec · 替换件请求。旧请求里有实际导出路径，复算先去掉 `exports` 或改为另一个获准空目录下的新文件。

### 输入约定

| spec 字段 | 解释 |
|---|---|
| `uv`、`size` | 必须指名实际 UV 和 [宽,高]，1001 单块。每边 1–4096，总像素 ≤ 4,194,304，2048² 已测。UV 超界、零面积、纹素中心重叠、整面无有效采样、非流形共边或绕向冲突拒绝。没有做连续域的任意小重叠证明 |
| `bindings` | 角色到本物体 Mesh 属性名。必填二值 FACE `contact`、`guard` 和标量 `coverage`。可选标量 `add`、`erase`，未绑定默认零，已指名但缺失时阻断。后三种标量可用 FACE、POINT、CORNER。类型取 FLOAT、INT 或 BOOLEAN，值域 [0,1] |
| `coverage_png` | 可替代 `bindings.coverage`，两者同时出现报错。传 `{"path":"绝对路径","sha256":"小写文件摘要"}`，同尺寸 8 位无交错普通灰度/RGB，可有 Alpha，读取 R 数据。最多 64 MiB |
| `anchor`、`anchors` | 传 guard 的稳定 ID 与上游声明数组。数组元素含 `id,object,slot,attribute,order` 和可选 `depends_on`。本站序号为 0，前置口严格小于 0，依赖再向前。名称相同不能代替 ID。调度端需从真实图核准该声明 |
| `parameters` | `strength` 默认 1，范围 [0,1]。`falloff` 默认 3，单位毫米，范围 [0,20]。`enabled` 默认 true，false 时权重清零。消费端禁用通道时可直接旁路 |
| `preset,site,instance,mode` | 默认 `mask.grip@1`、`grip.mask`、场景/物体/槽/站位的确定性摘要、`independent`。可显式给实例 ID 和 `linked`。批量或跨分支须由上层分配、保护真实身份和登记升级。这里只返回模式和独立结果，不执行母版升级 |
| `effects` | 省略时只算抛光。可单独启用下表列出的效果，始终要求握持预设的基础输入。`neighbours`、`reference` 是要从当前场景实际提取的对象名数组和主参考名。`gravity_world` 默认取场景有效重力，排水时非零 |
| `prior,rebind` | 已有局部修正时须传前版结果的 `local` 作 prior。映射包含目标、网格名、UV、尺度、分辨率和全部世界位置/拓扑。映射变化后，先保留原始文件和 prior。按新件实际属性生成独立预演并核实每个修正，再传 `{"from":旧映射摘要,"to":新映射摘要,"checked":{"add":[旧R摘要,新R摘要],"erase":[旧R摘要,新R摘要]}}`。只填旧版有的项。缺一项整批阻断。程序验证绑定与摘要，不推断笔序或自动配准 |
| `probes,exports` | 最多 2048 个左下原点、零基 [x,y]。每个导出项为下表键名到本地绝对 PNG 路径，目录预先存在。省略导出项即纯预演，仍返回统计、取样和摘要 |

### 输出和算法

所有图片为灰度 PNG，8 位 Non-Color 取 R，磁盘从上到下存行，主调度读回用左下原点。`maps[key]` 含 `nonzero,max,sum_u8,raw_sha256`，摘要针对左下起逐行单字节 R。导出项另含 `path,sha256` 文件摘要。`probes` 返回指定采样的面、三角形、重心、UV、毫米位置、法线及量化前数值。`geometry` 给出覆盖归属和尺度范围，`source` 给出字段与几何来源摘要。未写入的预演结果不含可还原栅格，正式保留时显式导出各项。

| 效果及额外输入 | 可导出字段与评价方式 |
|---|---|
| [提手抛光](native/grip.json) | `domain contact guard allowed coverage inner baseline add erase weight`。连通接触岛内到实际边界线段的最短世界空间直线距离除以衰减宽度，限制在 [0,1]，宽度 0 用硬边。`baseline=inner×coverage`。`weight=contact×(1−guard)×clamp(strength×max(baseline,add)×(1−erase),0,1)`。强折叠同岛的直线距离可能小于测地距离 |
| `projection` 指定 `object,cage_mm` | `hit`。世界三角面法线正负各 cage_mm 范围对指定主参考做双面射线相交。漏射整批阻断。仅证明范围内有命中，不负责高模烘焙、面身份配准或任意自定义笼 |
| `seam` 指定 `width_mm,ao`，绑定二值 FACE `seam` | `seam_zone concavity ao_valid ao self_occlusion neighbour_occlusion seam`。凹二面角按 90° 归一，按实际毫米半径衰减。`ao` 要求 `neighbours` 精确名单及 `radius_mm`。在缝区每点测 24 条余弦半球射线，分别查本槽和指定邻件，AO 为无遮挡比例。积灰权重为凹度乘联合遮蔽比例，禁区清零。域外 AO=0 且 ao_valid=0。漏传 AO 时不出积灰，仍可核水迹统计 |
| `drain` 指定 `length_mm,amount,peak,threshold,jitter`，绑定二值 FACE `source` | `source propagation drain flow_x flow_y flow_z`。由每个点反向沿世界重力切向分量追到源面，断边、平坡、禁区、反向折返停止。每条最多 1024 步。扰动 [0,0.35] 按重力高度分段积分。传播为 1 减路径长度比，乘总量再限峰值，低于阈值清零。总量与峰值 [0,1]，阈值 [0,1)。传播区方向图以 0.5 为零，域外全零 |
| `chip` 指定 `width_mm,bare,lift,rust`，绑定 FACE `impact,exposure`，开锈还需 `wet` | `bare lift rust` 单向读撞击区和露底源，各自有独立开关。只在明确相邻的实露底和完好漆侧生成翘边，半灰不推断边界，氧化再乘湿度。禁区全部清零。附加图是独立信号，交给各自的材质消费者 |

对 `weight` 使用具名 UV、Non-Color 和最近取样，按 `R=R下+weight×(R目标−R下)` 连接实际粗糙度。图中已经乘过强度，再套首轮节点时外层强度应为 1。严格的面边界排除需在消费端再次使用面属性，缩图、线性滤波和边界足迹可能跨过纹素中心的保护线。

### 运行边界

- 仅静态本地 Mesh、对象模式、明确物理单位、正行列式和有面的材质槽。拒绝修改器、形态键和实例生成器。只对指定槽三角化，其余遮挡须显式提供。每物体 ≤ 150000 三角面、300000 顶点，次级组 ≤ 32 件共 ≤ 300000 三角面。测试进程 JSON 上限 64 MiB，公共核心既有入口限额另计。
- `state=blocked` 时看 `issues`。缺笔迹对应时 `pending` 列未绑定项，`retain` 回传前版记录，全程不写文件。输入非法或 I/O 失败走 Err。全批导出前预查可用键、重复及已有路径，落盘用 create_new。目录授权、冻结内容、失败后的临时文件隔离、签收与原子提交由调度端负责。
- [独立测试](tests/run.py)及[断源接收](tests/material.py)只用于开发。详见实测、复跑和交接。
