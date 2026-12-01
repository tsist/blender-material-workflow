# Linux 程序材质：候选隔离与烘焙失败复跑

证据等级：单件复现。2026-12-01，Blender 5.3.0（`02f0899d78e3`），CLI `4046c7a8677514e45b2490a12133b9e587ec279f`，材质插件 `0f39fcf0c62ee71f8264e807b52d18722ed20388`。只在研究副本应用历史 Linux 兼容补丁，SHA-256 `ee6b5215046b1d50cd8a8ec263577caad48847743023d26cf011ffb48b5b0c24`。公开基础版与这套组合不等价。

| 场景 | 实测结果 |
| --- | --- |
| 写入与独立导出 | 原生写入 `0e6d6cdd31c6412296d0e6f7bcc37601`；独立导出 `2581106fd20c4d2f9ee11e4137901623`。单件工具箱 2K 重建保存重开，作者和重建出图可解码。并发错误 SHA 作业 `0ee344bbea1141c789c91f5527dcaa82` 返回 CONFLICT，无工程候选。 |
| 两个合法请求 | `14fef22fb9d841febef422bc3c6f5314` 与 `350a70ba89ce447bbecd8508bef611f0` 重叠约 4.67 秒；源相同、材质名不同，各自产物保存重开、源不变。 |
| 作者保存后、贴图写入前失败 | 无重叠 UV 的控制组和重叠 UV 的作者模式均成功。重叠组带导出时失败，留作者诊断副本，不出贴图与重建。 |
| 首张贴图校验后失败 | 测试补丁只在第一张贴图写入、解码和散列完成后抛错。原生失败回执为 `partial`、`delivery.complete=false`，工作目录仅有一张可核验的 128² 16-bit Roughness 贴图和作者诊断副本，无重建。还原代码、原请求另开作业后成功独立重建，输入散列未变。见[实测回执与精简输入](evidence/linux-procedural-guard/mid-bake.json)及[隔离故障补丁](evidence/linux-procedural-guard/fault.diff)。 |

复跑：用回执中的 `model` 和已验证的 `model prepare` 生成合成双面 UV 样件；记录自身 SHA。使用固定 CLI 和插件的隔离测试副本，将 `material`、`export` 写成独立 JSON，资源列表为 `[]`，通过 `material procedural-run INPUT --expected-sha256 SHA --manifest MATERIAL --resources RESOURCES --export EXPORT` 提交。先做未注入的控制；故障组仅在副本注入上述两行；最后去掉注入并进新作业重跑同一请求。逐项验判断、实际磁盘文件、原始输入 SHA 及冷重开。拒绝消费 `delivery.complete=false` 的贴图集合。

已验的是受保护源文件的候选隔离与可处理异常后的干净复跑。没有测试竞争覆盖同一目标、强制杀进程后的恢复或发布中断回滚。出图解码不是换光画质验收。
