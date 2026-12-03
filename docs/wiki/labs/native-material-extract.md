# 提取原生材质资产并验证独立重开

证据：在 Blender 5.3.0、blenderctl 0.64.0（4046c7a）上实测。只在隔离研究 CLI 把既有 Linux 文件保护接到 asset.prepare 和 project.verify，两条命令仍核验源 SHA，错误 SHA 不启动 Blender worker。没有运行发布事务。

## 执行

1. 对已有作者工程先用空外部清单核对材质依赖。以 R39 深箱作者工程为试件；同 R43 配方系列。唯一目标材质为 `Painted Steel Weathering Study`。
2. 用 `operation: extract` 指定 `type: Material`、准确名称和 `library: null`。只提取材质及节点、图像依赖。设置测试描述与标签，保持正式 Catalog 未分配。
3. 把作业候选复制到新目录，用同一 SHA 独立启动 `project verify`。比对材质节点与子节点树；逐图比对打包 SHA，另查所有已声明的外部路径。

```bash
blenderctl --jobs-dir "$isolated_jobs" asset prepare "$author" \
  --expected-sha256 "$author_sha" --manifest "$extract_manifest"
blenderctl --jobs-dir "$independent_jobs" project verify "$moved_candidate" \
  --expected-sha256 "$candidate_sha" --resources "$empty_json_array"
```

## 通过条件与结果

- 只有一个原生标记 Material；无工具箱 Object、Mesh、Camera 或 Light。材质节点图和一个子节点树与源一致。源 SHA 不变。
- 三张图像保留内嵌原字节，独立重开未读外部输入：局部修正遮罩、源箱边缘图、源箱遮蔽图；已验这三项，不扩张为所有依赖类型认证。旧路径元数据仍在，图像实际为 packed。
- Native `asset_id` 是 UUID，与程序材质 `mwp_id` 分开。移位冷开后 Fake User 为真，零用户也保留材质。没有浏览器缩略图、正式 Catalog 或独立接收件 Append 验收。

## 取用

把这个文件作为内部工作候选。独立标记、接收件实际使用、程序化再编辑和正式登记分开验收。即使接收件的 UV 层也叫 `UVMap`，已内嵌的边缘／遮蔽图仍是源形体数据；换形体按 [R43 的配方重跑](private-recipe-replay.md)。程序重新绑定不沿用已保留、重复或共享的同一 `mwp_id`。本轮不修改注册库或选择分发许可。

[作业与 SHA 回执](evidence/native-material-extract.json)

生产保护补充：[R45 主控验收窗口对照](linux-supervisor-acceptance.md)。冷开通过也不能替代主控最终成功回执。

[R50：用版本、用途与来源校验两类材质交接件](material-package-preflight.md)
