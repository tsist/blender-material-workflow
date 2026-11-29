# glTF ORM 主机证据：PNG 读回

输入是 2×2 的合成标量图。四个定位点的通道值均不同。使用 Pillow 13.0.0 生成 RGB PNG，从磁盘重新解码，逐通道与原始样点比较。下图是 PNG 读回值的放大板，不是渲染。

```sh
python docs/wiki/labs/evidence/orm/probe.py /tmp/orm-proof
```

![RGB 通道打包正例和三种错误](images/orm-channel-readback.png)

| 改动 | R/G/B 错误像素数 | 首样点读回 |
| --- | --- | --- |
| 正确 | 0/0/0 | 255, 64, 0 |
| G、B 交换 | 0/4/4 | 255, 0, 64 |
| G 误用 Glossiness | 0/4/0 | 255, 191, 0 |
| G 误做 sRGB 解码再存线性 | 0/4/0 | 255, 13, 0 |

[全部像素与拒绝条件](evidence/orm/receipt.json)。探针另验证 8-bit Glossiness 经第二次反相精确还原字节。Gamma 负例模拟重写 PNG 像素的错误，不代表样片测试了目标渲染器中的 sRGB 标记。目标验收单独检查实际 glTF 的材质 JSON、UV 与间接光下 AO；本次没有导出 glTF 或验证 GPU 采样。
