# 两种材质交接件：按用途解包

## 输入

同一喷漆钢研究的两个独立工件：R43 可重新生成几何信号的配方，R44 含三张内嵌图的原生材质检查件。两份源 ZIP 必须用可信记录里的 SHA-256 核验。私有候选 `0.1.0-research.1`；不是对外发布的智能材质库。

## 执行

1. 使用固定路径清单、排序和时间戳构建包。清单记录资产 ID、版本、两种路线、来源压缩包 SHA、每件大小和 SHA、公开授权状态；材质数据与插件源码许可分开。
2. 解包前先拿到独立可信的整包 SHA 和预期版本；再检查内部清单及每件。需要换几何时，只提取 `recipe`；核对现有原生材质时，只提取 `native`。已有目的目录不改写。
3. 配方用途落到独立接收对象、明确 UV 名及材质槽。源形体的边缘／遮蔽图不随配方拷到别的形体。原生检查件留着旧图供复核，不能代替重新生成。

```bash
python3 pack.py build incoming NEW_BUNDLE.zip
python3 test_pack.py
python3 pack.py select NEW_BUNDLE.zip NEW_DIR \
  --release 0.1.0-research.1 --sha256 "$trusted_bundle_sha" \
  --role recipe --purpose rebind_on_new_geometry
```

## 通过条件

两个独立源目录构建的 ZIP 逐字节相同。移位配方在两种对象名上生成各自的请求、UV 绑定和原始 Non-Color 见证路径。原生路线只提取三件，.blend 与 R44 冷开样件 SHA 一致。清单能证明内容完整性，不能证明授权或代替签名。

## 反例

12 项本地测试通过。错误外层 SHA、错误版本、拿原生检查件作跨几何输入、内部配方被替换、少件或多件均在创建输出前拒绝。已有输出或同名包保留原样。仅把分发字段改成仓库代码的 GPL 字样不能开启公开分发。

## 使用边界

现场已核对 blenderctl 1.0.0 的 [固定源码](https://github.com/tsist/blenderctl/tree/225d8f602f1d750332abb7ff6e2671d4631207f1/tools/blenderctl)：`project.link.prepare` 只选择 Object／Collection；`asset.prepare` 的原生提取不是另一工程中的 Material Append；检查到的材质动作没有原生画笔笔迹和撤销。此次是源码与交接实测，不是新 CLI 安装、Blender 渲染、接收端双实例或公开授权验收。

## 证据

[本地验收摘要及固定源码](evidence/material-package-preflight.json) · [R43 重绑原始验证](private-recipe-replay.md) · [R44 原生材质提取](native-material-extract.md)

## 同目录竞争与中途退出

**R52｜隔离 Linux 主机实测。** 对同一份经 SHA 核对的 R50 原版包，两种用途同时选进一个原先不存在的目录。重复 12 组，每组仅一方成功，另一方都返回 `FileExistsError` 且无成功 JSON。按获胜方核对 6 件配方或 3 件原生检查文件的 SHA，无混写。

这不是原子发布。让实际选择器关闭第一件、准备写第二件时暂停，用 SIGKILL 停掉它；旧目录仍有一份 SHA 完全正确的 `.blend`，但缺 README、核验 JSON 和成功回执。重试旧目录被拒，旧件不变；改用新目录重试，3 件全部完成并匹配包清单。源包和选择器位元组不变。

**消费端规则：** 先要作业退出成功与成功 JSON，再比对用途、完整文件清单和逐文件 SHA。目录存在、先写出的文件甚至该文件 SHA 正确，都不能代替完成。失败件留作取证，重试另开路径。以后确需让下游自动发现成品，另验隔离暂存、整组校验、提交时排他及崩溃后的可见性；本轮不声称磁盘断电耐久、网络盘、Blender 同目标保存或发布回滚已通过。

[并发、部分残留及新目录重试回执](evidence/material-selector-interrupt.json)

## 单 ZIP 交接：文件可见与交付回执分开

**R53｜隔离 Linux ext4 试验。** 用原 R50 私有 ZIP 做输入。在同一文件系统完成暂存、关闭写句柄、验证包 SHA、CRC、清单与每件内容后，才用不覆盖的硬链接建立最终文件名。链接后再由独立读取者检查；成功回执绑定资产、版本、权限范围和 ZIP SHA。参考 [blenderctl Linux VSE 单文件写入](https://github.com/tsist/blenderctl/blob/62afb29791c17884636add2e47385ce6d7c05b49/tools/blenderctl/video_workflow.py#L143-L150)；本次跑的是独立研究脚本。

- 链接前 SIGKILL：只有暂存件，最终 ZIP 和回执都不可见。链接后、回执前 SIGKILL：最终 ZIP 已完整，另一个进程可验证所有内容，但交付仍未确认。同路径重试不会覆盖。错摘要拒绝。
- 12 组双进程竞争都只有一个成功回执。竞争包是内部载荷相同、归档注释不同的两份有效 ZIP；另做两组按序对照，两个版本都能各自先取得文件名，再拒绝另一方。普通文件和悬空符号链接即使在暂存完成后才占住最终名，也保持原状。
- 消费时区分**不存在、完整但未确认、已确认、冲突**。只有匹配已知版本、范围和摘要的完整包及回执才是已确认交付。崩溃后补发回执应另订取证规则；实验没有实现补发、生产发布、目录事务或断电耐久。不要把此结果外推到网络盘。

[本地试验回执](evidence/material-zip-commit.json)
