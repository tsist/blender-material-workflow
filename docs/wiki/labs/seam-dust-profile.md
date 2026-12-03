# 缝线积灰：以几何边界代替圆斑

证据：CarryToolbox 的 Blender 5.3.0 原生对照，blenderctl 0.64.0（4046c7a），Material Workflow 0f39fcf0，沿用隔离 Linux 输入保护。实验只替换 R46 同层组合里的 Non-Color 局部遮罩，材质值、八层顺序、划痕层、机位和曝光保持原样。

## 执行

1. 取锁扣面 614 的实测世界顶点、同一套 UV 和下缘高度。按沿缝与离缝距离落三段不同长度、厚薄和强度的遮罩，端部与离缝方向渐淡，避免一圈均匀亮线。数据只写面 614。
2. 保留 `MAXIMUM(protectedDust, localMask × weight)`，替换局部 Non-Color 图并核对资源 SHA。把旧 R46 关／开两组当固定参考；新组独立原生烘焙、在同机位柔光和掠射各渲节点版与纯贴图版。
3. 把正面三角形回投影到记录的实际相机，找出遮罩投影与离投影 12 px 以上的面内区域。用最大 RGB 通道显示码差核对变化，不用单一全画面均值代替局部检查。

```bash
python3 make.py
blenderctl --jobs-dir "$isolated_jobs" material procedural-run "$whitebox" \
  --expected-sha256 "$source_sha" --manifest inputs/seam.json \
  --resources inputs/resources.json --export "$export_2k_json"
```

## 通过条件与观察

- 遮罩强度加权离缝距离从 0.01340 BU 减至 0.00312 BU，源 1,088 个非零纹素收至 237 个。
- 相比 R46 关遮罩，只有底色 358 和粗糙度 351 个纹素中心改变，均在面 614；其余八张 2K 图逐字节相同。节点作者件和纯贴图重建原生保存重开通过。
- 柔光下，在事先由新遮罩投影定义的 1,045 个缝线位置，差值 ≥5/255 的像素从 R46 宽斑的 265 个增至 667 个。掠射从 221 增至 506 个。距离新遮罩超过 12 px 的面内区域，柔光下 R46 有 4,041 个同等差值像素，R47 为 0；掠射从 3,812 到 0。远处面板对照与关闭版一致。
- 新近景的缝缘出现低对比度的间断薄灰，宽圆斑没有了。纯贴图柔光、掠射分别保留 666、492 个缝线位置像素变化。实测仅为既定 5× 镜头；未验角色距离、第二形体或主观定稿。

![关闭、原圆斑、贴缝新遮罩和纯贴图重建，两种灯光](images/seam-dust-profile.jpg)

## 复用

按实际存灰边界定中心，沿缝用长度、宽度和权重做不规则间隔，离边快速衰减。画面验收同时测指定缝线和远离缝线的同一块面。不要直接把面 614 的 UV 图贴给另一件几何。已验证同层导出，不是原生笔迹编辑、重算或撤销。

[原生作业与数据](evidence/seam-dust-profile.json) · [R46 原同层组合对照](existing-layer-latch-dust.md)

[同材质的近景、中景与全物件画幅实测](seam-dust-shot-scale.md)

[从扣体边界重绑程序积灰：双箱和错误锚点反例](latch-anchor-rebind.md)
