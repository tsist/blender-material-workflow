# Linux 主控失联：可打开的文件仍可能未验收

证据：blenderctl 0.64.0（4046c7a）与 Blender 5.3.0，R44 受保护的隔离提取材质作业和原生输出。故障只发生在 Blender 正常退出后、主控接受结果之前，不测试运行中 worker 孤儿或生产发布锁。

## 执行

1. 用同一打包作者件异步运行 `asset prepare`。在独占研究副本的主控读取正式结果前设观察点，确认 Blender worker 真实退出 0、原始回执和候选已写，且无最终回执。
2. 仅中止该测试主控。核对作业目录、主控进程身份和退出标记；不要发信号给未知或其他作业。使用常规入口读取状态与正式结果。
3. 保留原目录作诊断，不补写成功状态。还原 CLI，锁定原输入 SHA，另建作业重试；候选另移到新目录独立核验。

```bash
blenderctl --jobs-dir "$isolated_jobs" job status "$job"
blenderctl --jobs-dir "$isolated_jobs" job result "$job"
```

## 实测与判定

- 故障组有可读 `worker-result.json` 和可独立冷开的 `.blend`，但是无 `result.json`。状态仍显示 `running`，心跳超 15 秒后提示 `stale_supervisor_review_required`。查询结果返回 `CONFLICT: Result is not ready; use job status`。
- `job cancel` 写出了取消请求，已退出的主控未把它变成取消终态。
- 新作业有主控最终回执和 `succeeded` 终态；源 SHA 不变，材质结构、节点树和内嵌图与故障组一致。两件均从新目录可打开且无外部输入。新资产 UUID 独立分配，不要求整文件字节相同。

**放行门槛：**最终回执、对应作业成功终态及后续文件验收缺一不可。失联后先核实真实作业进程；诊断件和正式结果分开。故障没有续跑或发布，不推导中途主控失联时 worker 的清理行为。

[实测回执](evidence/linux-supervisor-acceptance.json) · [R40 活着的主控发现 worker 中断](linux-hard-interrupt.md)

## 独立复验：把回执绑到实际收到的文件

R45 的既有归档在另一云端 Linux 工作目录取回，ZIP 摘要与 CRC 均通过。对归档的**真实文件**复核：作业 `a68cdd26476040da9be5a8334ee0d1fb` 的成功状态和最终结果一致，作者件摘要及接收件摘要也匹配。另一作业只有 worker 回执、状态仍为 running，不放行；再用真实诊断件替换成功接收件，尽管两者都为材质提取产物，摘要不符仍拒绝。另注入错作业号、错作者 SHA，各自拒绝。回执绝对路径只用于溯源，移动后按核定文件的实际字节验收。

下列探针以解包后的 R45 证据目录为唯一参数，不读旧回执所指的绝对路径、不运行归档脚本或 Blender。运行 `python3 compare-receipts.py <R45证据目录>`，应通过 1 个真实正例并拒绝 4 个负例（含真实未完工状态）。

```python
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import sys

root = Path(sys.argv[1])
def read(p):
    return json.loads((root / p).read_text())
def digest(p):
    return sha256((root / p).read_bytes()).hexdigest()
source = digest("replay/author.blend")
good = read("accepted/status.json")
result = read("accepted/result.json")
orphan = read("diagnostic/status.json")
worker = read("diagnostic/worker-result.json")

def check(st, receipt, payload):
    if not receipt or receipt.get("ok") is not True or st.get("state") != "succeeded":
        return "nonterminal"
    if st.get("job_id") != receipt.get("job_id"):
        return "job"
    if st.get("source_sha256_before") != source:
        return "source"
    if receipt.get("data", {}).get("candidate_sha256") != digest(payload):
        return "candidate"
    return "pass"

wrong_source = deepcopy(good)
wrong_source["source_sha256_before"] = "0" * 64
checks = [
    check(good, result, "accepted/material.blend"),
    check(orphan, worker, "diagnostic/material.blend"),
    check(good, dict(result, job_id=orphan["job_id"]), "accepted/material.blend"),
    check(wrong_source, result, "accepted/material.blend"),
    check(good, result, "diagnostic/material.blend"),
]
assert checks == ["pass", "nonterminal", "job", "source", "candidate"], checks
print("Verified 1 accepted receipt; rejected nonterminal, wrong job, wrong source, and swapped candidate.")
```

**新版接收路线还需自证。** 同轮取回 R44 原始候选，归档和候选 SHA 均匹配。现装的 Linux 0.63.1（`62afb29791c17884636add2e47385ce6d7c05b49`）不是 R44 的受保护 0.64.0 路线：`inspect` 和 `project verify` 遇到 Windows 事务依赖；`scene inspect` 拒绝原始 Zstandard 压缩文件。独立解压的副本通过压缩格式检查后，仍被旧解析器拒绝为不支持的数据块。这说明读回成功不能算原生冷开，也不能拿旧 CLI 的限制判定原件损坏。完整的独立复跑仍需还原受管入口并生成新的成功回执。

## 受保护入口恢复复跑

2026-12-07 在新的 Linux 工作目录核对 R11 归档、原兼容补丁和 R45 作者件后重建研究入口。Blender 5.3.0 构建 `02f0899d78e3`；blenderctl 0.64.0 基线 `4046c7a8677514e45b2490a12133b9e587ec279f`。原补丁 SHA-256 为 `ee6b5215046b1d50cd8a8ec263577caad48847743023d26cf011ffb48b5b0c24`，通过 `git apply --check --ignore-space-change`。只在 CLI 研究副本把既有 Linux 输入保护接到 `asset.prepare` 与 `project.verify`，运行后恢复改动前的 runner 字节。没有改生产工具，也没有执行归档中的故障注入脚本。

| 检查 | 新作业 | 实际结果 |
| --- | --- | --- |
| R44 归档候选，错误输入 SHA | `1e352d1bbb764c4f939d406cb9ae7e82` | `CONFLICT`，未启动 worker |
| R44 归档候选，正确输入 SHA | `698368ea55204c04bcc580f179e437ed` | 在 Blender 中直接打开原 Zstandard 压缩工程，不需手动解压 |
| R45 作者件重新提取一个原生材质 | `081122e8aa21492db64b893087d8f8ff` | worker 和主控共有的回执字段一致，主控终态 `succeeded`，作者件未变 |
| 只拿新候选，从接收目录启动另一 Blender 进程 | `2d5cfb9ea2d74c119c98484be24b0a05` | 原作者路径移开，冷开通过；外部路径和未声明路径均为 0；主控最终回执核定候选 SHA |

作者件 SHA-256：`6b0a71810120f7471b20e1b93514b1237784a30eedc7f627e8d0dd7ebde20045`。新候选 SHA-256：`5834d87337b874afbf1289f2160539980acdec2fd46cf76505154ccc803c6265`。新提取和接收副本实际字节与回执匹配。

**复验范围：**受保护的 Linux 入口已重新跑通。此处只证明单材质提取、文件交接和冷开，不是目标工程中的 Append、两份材质的原位编辑隔离、原生画笔或画质放行。
