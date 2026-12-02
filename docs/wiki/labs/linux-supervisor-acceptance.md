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
