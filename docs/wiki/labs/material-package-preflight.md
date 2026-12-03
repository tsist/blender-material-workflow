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
