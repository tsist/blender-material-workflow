# 智能材质配方跨箱复用：显式 UV 与迁移冷开

证据级别：两种形体的原生复跑，以及搬迁后独立进程读回。环境：Blender 5.3.0、blenderctl 0.64.0（4046c7a）、Material Workflow 0f39fcf0。Linux 使用隔离兼容补丁；双 UV 测件由已验证的 R3 建模入口生成。另存和读取都不改源件。证据限本试件，不是生产版认证。

## 输入和命令

1. 从 CarryToolbox 执行 `material procedural-run`，保存真实输出 `procedural-manifest.json`。测试配方保持八层，在已有握位抛光层乘一张原创非对称 Non-Color 灰图。这张图只用于校验路径和绑定，不是跨资产通用的局部补绘。
2. 把同一份规范化 2.0 配方带到 ChestToolbox。只改 target 和图像绝对路径；图像改名，SHA 不变，并在 resources 声明同一新路径和 SHA。用目标箱重新生成 edge 和 cavity，带原 UV 的辅助图不从源件拷贝。
3. 在副本为深箱加入全部退化的 `DecoyActiveUV`，设它为编辑及渲染默认；配方仍明确绑定非活动的 `UVMap`。对照无诱饵与有诱饵两个版本。

```bash
blenderctl --jobs-dir "$jobs" material procedural-run "$blend" \
  --expected-sha256 "$source_sha" --manifest "$recipe" \
  --resources "$image_receipts" --export "$export"
blenderctl --jobs-dir "$audit_jobs" project verify "$moved_blend" \
  --expected-sha256 "$blend_sha" --resources "$moved_resource_receipts"
blenderctl --jobs-dir "$audit_jobs" model inspect "$moved_blend" \
  --expected-sha256 "$blend_sha"
```

重定位审查的两条只读命令使用单独审查副本，同一 Linux 文件保护仅扩展到 `project.verify` 与 `model.inspect`。原材质兼容入口没有解锁这两条。用结构报告读回两种默认 UV；通用网格 SHA 覆盖 UV 坐标和面材质索引，不覆盖默认选项。[快照实现](https://github.com/tsist/blenderctl/blob/4046c7a8677514e45b2490a12133b9e587ec279f/tools/blenderctl/inspection.py#L117-L157)

## 正例与判据

| 检查 | 实测 |
| --- | --- |
| 配方复用 | 规范化配方除 target、图像路径外完全一致；搬迁的图像 SHA 不变；两箱的 edge/cavity 各自生成，两个辅助图 SHA 均不同 |
| 显式 UV | 深箱两臂各九张 256² 16-bit PNG，9/9 SHA 一致；携行箱九张也逐图解码核验 |
| 搬迁冷开 | 作者版仅复制一个 .blend 和空资源清单，三张内嵌图摘要匹配，无外部路径；重建版的九张外部图全部解析到新目录且摘要匹配 |
| 绑定读回 | 664 个面仍用槽 0；两版保留原 UV 的坐标以及诱饵编辑／渲染默认状态；重建版 UV Map 与 Tangent Normal Map 均显式写入 `UVMap` |

![两箱作者版和纯贴图版的实际 Cycles 柔光小图](images/recipe-rebind.jpg)

## 反例

- 不存在的 UV、图片错 SHA、留有空缺的槽号、指定退化 UV：全部拒绝，不生成最终贴图。
- 已有槽 0 时新增槽 1：作者阶段能另存，但槽 1 未由任何面使用，导出拒绝。要验真实分配，数目标面的材质索引，不能只看槽列表或另存成功。
- 以上五例均无重建件。目标槽 1 的正面分配、跨多个已占用槽的保护、原生画笔/撤销、GUI 智能材质导入与迁移后重渲不在本项结论中。

[可机器读回的摘要、摘要值和作业编号](evidence/recipe-rebind.json)。`material template-save` 是另一条受管分层合同；本项直接复跑规范化程序配方。

后续：[R43 的工作配方拆包和双箱复跑](private-recipe-replay.md)，已验证独立路径重放，原生资产标记尚未通过。

## 接收方按目标核对：同配方不是同一套贴图

证据：2026-12-08 比对 [R39 独立基线](evidence/recipe-rebind.json) 与 [R43 三次作业回执](evidence/private-recipe-replay.json)，另做三项错件对照。此轮比的是已归档的摘要回执，未重跑 Blender 或重新读取贴图字节。

| 实际接收目标 | 生产／回执的检查依据 | 接收端复核 |
| --- | --- | --- |
| CarryToolbox，R43 作业 `57ea46a9` | 取 R39 的 Carry 通道和辅助图作为固定基线 | 9 张交付图、2 张网格辅助图全符；作者版与重建版均有保存重开回执 |
| ChestToolbox，R43 作业 `68d3a3cc` | 取 R39 的 Chest 基线，不继承 Carry 的辅助图 | 9＋2 张全符；两版均有保存重开回执 |
| 从 ZIP 解包再跑 Chest，作业 `f6cd0a30` | 仍取 R39 的 Chest 基线，不把这次的输出当成期望值 | 9＋2 张全符；这是配方复跑，不是已有材质的原生 Append |

**检查顺序：** 先固定预期接收对象、面实际使用的材质槽与显式 UV；再用该对象的基线逐键核对材质格口及网格辅助图。以真实接收文件复验时，从发布方保留的清单取摘要，按接收工程实际绑定定位文件后再算，不能把接收目录里的文件名当绑定。作者版还要区分随配方搬迁的原创灰度图（保持源 SHA）与随目标重算的网格辅助图。

本样件两箱 9 张输出和 2 张网格辅助图的摘要逐项都不同。把整套 Carry 回执交给 Chest 会报 9 张通道不符；只混入真实 Carry 的 Normal 摘要，恰好报 1 张 Normal；保留 9 张正确图但换掉真实 `shelter` 辅助图摘要，只报 `shelter`。两种单项错件仍可同时拥有正确的其余字段和通道数量。**无需要求不同形体的每张图都不同；要求它与指定目标的来源和绑定一致。**

从仓库根目录运行下面的探针只会读取两份 JSON，不会开工程。正例是已有真实回执；反例混入另一箱已有摘要，不是 Blender 实机替换。

```python
import json
from pathlib import Path

root = Path("docs/wiki/labs/evidence")
r39 = json.loads((root / "recipe-rebind.json").read_text())
r43 = json.loads((root / "private-recipe-replay.json").read_text())

def diff(expected, received):
    return {role for role in expected.keys() | received.keys()
            if expected.get(role) != received.get(role)}

for job, target in [("carry", "carry"), ("chest", "chest"),
                    ("archive-chest", "chest")]:
    entry = r43["replays"][job]
    assert not diff(r39["export_sha"][target], entry["maps"])
    assert not diff(r39["helper_sha"][target], entry["geometry_helpers"])
    assert entry["named_uv"] == "UVMap"
    assert entry["saved_reopen"] == {"author": "pass", "reconstructed": "pass"}

carry, chest = (r43["replays"][i] for i in ("carry", "archive-chest"))
assert len(diff(r39["export_sha"]["chest"], carry["maps"])) == 9
assert diff(r39["export_sha"]["chest"],
            dict(chest["maps"], normal=carry["maps"]["normal"])) == {"normal"}
assert diff(r39["helper_sha"]["chest"],
            dict(chest["geometry_helpers"], shelter=carry["geometry_helpers"]["shelter"])) == {"shelter"}
print("3 archived receipts matched; 3 wrong-target controls rejected")
```

[原生接收验收](native-material-extract.md)另验来源 ID、依赖路径及另一个工程的实际使用；本表不把配方重放算作原生接收，也不替代换光重建对照。
