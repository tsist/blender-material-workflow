# Linux 烘焙被硬中断：部分文件不算交付

证据：真实 Blender CLI 正反例，Blender 5.3.0、blenderctl 0.64.0（4046c7a）、材质插件 0f39fcf0 与隔离 Linux 兼容补丁。研究副本使用 CarryToolbox 和 R39 配方，输出 128²。同一份源文件不做写入。

## 做法

1. 用独立作业目录提交 `blenderctl --async material procedural-run`。测试插桩在第一张贴图写盘、重新解码、核对 SHA 并进入通道记录之后暂停，最长等待 45 秒。外部先回读图像和 SHA。
2. 验证暂停进程是此作业的 Blender worker、其父进程是此作业的 bootstrap、bootstrap 的父进程是此作业的 supervisor。worker 和 bootstrap 属于同一个独占进程组，supervisor 不在其中。只从外部硬中断这个已验证的 worker 组。
3. 保留原作业回执和文件。恢复插件副本原样，以原输入、同参数提交新作业。用新 SHA 和真实解码核对每个输出。旧目录只供诊断，不能当发布输入。

## 结果

| 检查 | 实测 |
| --- | --- |
| 中断时点 | Roughness 已完整落盘且可重新解码，其余通道尚未写入 |
| 中断后的终态 | Blender worker 组退出 `-9`；supervisor 写下 `failed / WORKER_FAILED`，CLI 退出码 5 |
| 旧作业残留 | 有作者工程与 1 张 Roughness；没有 `partial.json`、完成报告或重建工程 |
| 全新作业 | 完成 9 个通道：8 张 16-bit PNG、1 张 32-bit Height EXR；贴图逐张解码、摘要匹配、纯贴图工程保存重开 |
| 输入和首张图 | 源工程和外部图 SHA 不变；重跑的 Roughness 与中断前落盘图 SHA 完全相同 |

发布门槛：要求成功终态、完整烘焙报告、全部预期文件与可重开的重建工程。单图能打开不放行。普通异常可写 `partial.json`；进程被强制终止时，插件清理代码不会执行。不要自动续用旧目录中的图。

[实测回执与摘要](evidence/linux-hard-interrupt.json) · [固定版本调度分支](https://github.com/tsist/blenderctl/blob/4046c7a8677514e45b2490a12133b9e587ec279f/tools/blenderctl/runner.py#L372-L409)

本项只验 supervisor 仍在时的 worker 硬中断与新作业重试。同目标并发写入、supervisor 自身丢失、就地续跑与发布回滚各自验收。
