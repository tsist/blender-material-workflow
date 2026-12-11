# 区分 CLI 能发现与事务能执行

<!-- wiki-index: {"id":"MW-006","title":"区分 CLI 能发现与事务能执行","stage":"mask","material":"通用","effect":"Linux 入口","channel":"全部","symptom":"有命令但材质事务不启动","evidence":"single","applies":"Linux；CLI 0.64.0 PR #2"} -->

适用：Linux；CLI 0.64.0 PR #2。证据：单件复现（按所列范围）。

## 任务

核对 Linux CLI 是否真正进入材质创建和导出。

## 输入

Blender 5.3.0，CLI 4046c7a，独立输入文件和作业目录，记录 SHA-256。

## 执行

先用 `material describe --operation procedural-run --schema` 核对合同。再提交 `material procedural-run` 和 `material procedural-export` 的合法小样，记录作业编号与终态。

## 通过条件

两条作业实际产出，纯贴图重建工程独立重开，且输入 SHA 不变。并行任务各有独立候选目录；只有完整交付报告的贴图才进入重建。帮助文本只是命令发现。

## 失败处理

若返回 `Transactions currently require Windows`，先核对是否走了旧事务后端；换模型或渲染器不解决。若烘焙回执是 `partial`，检查已写文件和保留的作者诊断，不下发贴图；排除失败条件后以原 SHA 在新作业重跑。

## 证据

基础入口在 Linux 复现事务拒绝。固定的隔离兼容组合已复测写入、2K 独立导出、两个合法并发作业及首张图写入后的故障恢复。详见[实测与复跑](../labs/linux-procedural-guard.md)。未合并到生产，也未验证强制中断或发布回滚。[CLI PR #2](https://github.com/tsist/blenderctl/pull/2)。

### 硬中断后看终态再重试

[Linux worker 硬中断试验](../labs/linux-hard-interrupt.md)：首张 Roughness 已写盘并可解码，也不能放行。检查 supervisor 写下的失败终态、完整烘焙报告及重建件，再从未变更的输入开一个新作业。不要依赖硬中断后的 `partial.json`。
