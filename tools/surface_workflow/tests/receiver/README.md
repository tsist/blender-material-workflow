# 原生材质接收试验

> 本文保留研发时的接口与示例。独立发行版请先按[根目录说明](../../../../README.zh-CN.md)构建。历史审计目录、试件和内部构建脚本依赖各自工作区。命令中的工程、回执与请求路径需替换为本次真实输入。

在工作区根目录用 PowerShell 执行。输出目录须是未占用的绝对路径。需要 Python 3.11 以上、公共入口可发现的 Blender 5.3.0 构建 `02f0899d78e3`，以及可在后台运行 EEVEE 的图形环境。脚本不会安装扩展、操作当前窗口或改写候选。

```powershell
$tools = 'tools/surface_workflow/tests/receiver'
$inputRoot = 'C:/SurfaceDemo/runtime/audit/my-receiver/input'
python -B "$tools/fixture.py" --out $inputRoot --size 64
# 先用待测工具从 fixture.blend 和 intake.json 制作自包含的 Case_A 工作件。
python -B "$tools/verify.py" --fixture "$inputRoot/fixture.blend" --candidate $candidate --out 'C:/SurfaceDemo/runtime/audit/my-receiver/native'
```

## 输入

- `intake-template.json` 固定本次设计样例。生成器同步修改图像尺寸。默认 64，接受 16 至 2048。十张图在 `A/`，depth.exr 仅为清单里的未绑定数据，不生成文件。
- 三个独立网格各有空的 0 号槽、Finish 面属性和 FinishUV。固定正交相机从负 Y 拍正面。屏幕位置和 UV 取样仅适用于这个试件。
- 以 64 格表示纹理，左下角为 (0,0)，按像素中心定位。gM 为单通道灰度，从左到右分别为 0、128、255，分界为第 21 和 43 格。gR 红值恒为 25。第 15 行起，左侧前 7 格为全露钢，后 3 格为 128，其他位置为零。
- 漆和钢的 ORM 绿值各为 160 + floor(y/2)、62 + floor(y/3)，蓝值分别为 0、255。高度为 16 位单通道，值为 31003 + 61x + 13y。其他数据图用 8 位 RGBA，不透明。切线法线使用 +Y，位于上半区的绿值高于中性值。

## 输出和判断

验证器只用出厂环境和宿主自带模块，禁用自动执行和联网。省略 `--fixture` 会先单独生成一个干净试件。候选需有可调的公开 Strength，且初值不能已经是 0.25。

1. 两个新进程分别输出 `cycles.png` 和 `eevee.png`。每次重新打开完全相同的独立输入副本。两个图都需人工看过才能作视觉结论。
2. 第三个进程临时把 Roughness、Grip Weight 和常量 0.375 接到自发光 RGB，输出浮点 `channels.exr`。临时节点不落盘。六处读数在 `channels.json`，目标坐标按最近屏幕像素取样，允许线性过滤及抗锯齿误差。脚本校验标记、有限性和范围。各通道的预期数值取决于待测候选，需另行比对。
3. 第四个进程只追加目标材质，附带其依赖，核对编辑文本及打包图的摘要。将其赋给新工程 Case_A，保留假用户，强度手改到 0.25，另存 `edited.blend`。测试独占的追加源移到同目录备用名，原候选保持不动。
4. 第五个进程断开追加源后冷开，核强度、文字、图像和实际文件依赖。Blender 留存的追加来源弱引用按本地数据块逐项核对，独立登记。成功汇总在 `receipt.json`。需要恢复工具接着编辑时，用 `edited.blend` 单独做观察和接纳测试。

这里只检查原生接收、露出的端口和指定试件的画面采样。正式入库、任意网格适配、断源后再渲染及插件恢复接续均需另外验证。
