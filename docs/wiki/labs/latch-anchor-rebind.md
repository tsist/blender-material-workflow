# 把程序积灰重绑到另一件工具箱的锁扣

## 输入

两种冻结工具箱：CarryToolbox 的已核网格见证、ChestToolbox 的已核构造输入。两箱各有两块独立的前伸扣体，前面是物体局部 −Y。使用 Blender 5.3.0、blenderctl 0.64.0（4046c7a）和 Material Workflow 0f39fcf0 的隔离 Linux 配置。证据：两件按各自锚点独立复验；仅验证这一类扣体。

## 执行

1. 从实际输入按面连通性拆元件。用最靠前的窄件筛出两块锁扣，按 X 排序。读取每块边界，而不是复用旧 UV、面号或另一件的坐标表。数量不是两块，停止绑定并检查前轴和输入。
2. 以每块下缘为 Z 基准，沿 X 做收边，前方 Y 和局部 −Y 法线限制落区。用低频噪声调强弱；在原八层的积灰层里用 `MAXIMUM(原凹处积灰, 新程序积灰)`。只让该层写底色和粗糙度。这个遮罩没有图像输入，导出仍沿各自的 UV。
3. 两件独立出 2K 贴图、保存重开并渲节点版和纯贴图版。固定 512² 柔光和相同近景宽度分别对比原配方。额外作反例：把 Carry 的数字原封不动套到 Chest，用全物件帧查面板污染。

```bash
python3 prepare.py carry && python3 prepare.py chest
bash run-carry.sh > evidence/carry.json
bash run-chest.sh > evidence/chest.json
python3 make_stale.py chest
bash run-stale.sh > evidence/stale.json
python3 verify.py
```

## 通过条件

原件 SHA 不变，八层保留，每箱仅底色／粗糙度两张图改变。用实际相机矩阵投影扣体下缘的坐标窗口，核对原尺寸变化集中在扣体附近。窗口用于定位，不等于逐像素材质域或面归属。与基准比较前先核相机和原生图 SHA。

## 对照与反例

| 512² 柔光近景 | 窗口内变化 ≥5/255，节点 | 同阈值，纯贴图 |
| --- | ---: | ---: |
| CarryToolbox | 2667 | 2686 |
| ChestToolbox | 2719 | 2735 |

两箱的局部下缘均出现一条有起伏的薄灰。错误重绑在 Chest 的主箱面而不是扣体生成两块斑，两个预计窗内分别 50 和 65 个像素出现 ≥5/255 的差异。反例只渲节点整箱，不把它当成烘焙测试。

![上两排为两箱实际锁扣近景；下排为错误锚点的面板污染及放大的差值](images/latch-anchor-rebind.jpg)

## 取舍

跨资产复用的是选件规则、空间衰减和组合层，不是位置数字。适用于相同前轴和几何组织的扣体；更换导入轴、尺度、构造或连续壳体时重做几何选择与校验。程序薄灰仍比手工间断遮罩连续，作为初始层可以，特写定稿仍需局部修饰。这个测试不验证手刷、撤销或从 Asset Browser 导入。

## 证据

[作业、机位和图像差异](evidence/latch-anchor-rebind.json) · [局部手工形状对照](seam-dust-profile.md) · [Blender 手册：物体坐标](https://docs.blender.org/manual/en/3.0/render/shader_nodes/input/texture_coordinate.html#outputs)
