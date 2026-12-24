# Linux：从给定高、低模投射法线和 AO

这个入口接收真实的一对几何网格，不会用临时生成的平面替代低模，也不处理正式材质入库。技能包是说明，不包含 Blender 二进制或源码命令。须在随附此功能的 Surface Workflow 源码检出中先核对：

```sh
./blenderctl discover --product surface --actions
./blenderctl surface-local mesh-pair-bake-new --help
```

## 先看输入是否匹配

- 高低模都是米制、同一原点与坐标系的可信本地 OBJ。每个文件只有一块连通的平滑三角或四边面几何；高模不带材质库，低模有 UV。不能拿含贴图链接、骨骼、修改器、定制分离法线或外部脚本的工程直接代替。
- `surface.mesh-pair.v1` 使用**一个连续、正向、完整铺满 0–1 的 UV 岛**。翻转、重叠、UV 裂口和任意多个岛都不属于这个请求。不要擅自改动正式模型的 UV 来迎合工具。
- 工作目录应归你所有且不可由其他用户写入，目标 ZIP 尚不存在。低模、高模、请求分别核对摘要。不会覆盖任何输入或现存结果。
- 接受的边长为 128、256、512、1024、2048、4096 像素；采样 8–64。射线长度和包围距离是**米**，要根据这一件模型选，不应照抄示例数值。4K 需要至少 5 GiB 当前可用内存和 5 GiB 工作盘空间；2048 至少 3 GiB、4 GiB，更小的尺寸至少 2 GiB、3 GiB。输入合法不代表已经成功烘焙。

## 低模有多个 UV 岛时

先看实际源码是否支持 `surface.mesh-pair.rect-islands.v1`，不能把多岛强行塞进原单岛请求。这个新格式沿用同一个 CLI，仅额外设置 `"uv_padding_px":16`（允许 4–64），边长可选 128、256、512 或 4096；4K 沿用 5 GiB 可用内存与 5 GiB 工作盘要求，是否通过要看对应版本的实烘记录。只收 2–16 个不重叠、边界对齐像素、沿真实几何接缝完全拆开的矩形岛。每个岛四周需要留出要求的空隙；相邻两岛之间需要容下两侧留边。它不替你展开新 UV，不支持自由轮廓、镜像或堆叠岛或 UDIM。
   
这种请求应核对每个岛内实际像素都命中，而不是要求整幅图纯白。空白区仍是未占用的画布，不计入命中。实际原始高模命中保留在 `native-coverage.png`；同一低模单独烘出的底层范围保留在 `native-footprint.png`。部分边界像素的中心虽不在岛内，Blender 仍可能写入；实际高模命中只有同时属于真实 UV 中心域时才在 `coverage.png` 标成有效，不把原生边缘算成有效投射。三张图要分别检查；额外的 `uv-layout.json` 列出岛的像素边界和真实接缝。原始几何烘焙的像素保留不动，工具没有向留边做扩色；需要引擎缩图无缝时单独检查 mipmap 和边缘，不能把留边说成有效几何投射。

## 提交一个新结果

将以下内容保存为自己的新 JSON，把地址、文件摘要和投射距离改为实际值。只给本机可信的 Blender 5.3.0 可执行文件。

```json
{"schema":"surface.mesh-pair.v1","low":{"path":"/abs/work/low.obj","sha256":"低模摘要"},"high":{"path":"/abs/work/high.obj","sha256":"高模摘要"},"resolution":512,"samples":48,"cage_m":0.014,"ray_distance_m":0.035,"shading":"smooth"}
```

```sh
./blenderctl surface-local mesh-pair-bake-new --request /abs/work/pair.json \
  --expected-sha256 REQUEST_SHA256 --blender /abs/blender-5.3.0/blender \
  --output /abs/work/result-new.zip
```

命令先把高、低模导入新的场景，再从高模向这件低模真正烘焙。完整单岛请求的 UV 每个像素中心都应接到高模；高模错位导致漏投时不输出 ZIP，也不会用黑色像素补洞。成功包中有 `normal.png`、`ao.png`、`coverage.png`、`low.blend` 和三份记录。法线是线性 16 位 RGB、切线空间 OpenGL +Y；AO 是独立的线性灰度 16 位，不乘进底色。低模保留原几何、UV 和可编辑节点。工具会先移走烘焙临时使用的两件 OBJ 和独立 PNG，再另起 Blender 读取嵌入材质后才发布。

## 怎么判断这一件是否可用

核对高低模、参考图和 UV；打开新包里的低模确认粗看轮廓没变、凹槽两边法线方向相反，凹处 AO 比裸露肩部暗。检查 `coverage.png`、两个节点使用的 UV 和 Non-Color、实际贴图像素及独立重开结果。公开自动测试用带斜槽与凸起的弧面，另用等半径高模当平整对照、错位高模当失败对照；它不证明所有艺术资产都合格。该入口不是 Windows 受管作业、外部引擎互通、现场安装或硬件 GPU 验收。

公开样件在相同的 48 采样、固定 Blender 5.3.0 下已实际完成 512 与 4096 单岛投射。4K 命中 16,777,216 个像素；另一进程逐像素读取嵌入的法线和 AO，两张图每个通道误差都小于 0.002 个 16 位码值。95% 的实测法线与解析参考误差不超过 1.006°。该托管 Linux CPU 样件实烘约 6 分 33 秒，不代表本机速度或多岛 4K 能力。[原始实测与下载](https://github.com/tsist/blender-material-workflow/actions/runs/51487954105)。

512 双矩形岛已经[在 Linux Blender 上实际通过](https://github.com/tsist/blender-material-workflow/actions/runs/51490526744)。两个岛内的 172,032 个像素全部命中，90,112 个留白不算命中。保留下来的三张图解释了原生栅格在左/下边缘多写的 1,282 个点；没有误算成实物命中。另验缺失部分高模时不会输出包。
