# 材质核心的独立进程与本地函数对照

> 本文保留研发时的接口与示例。独立发行版请先按[根目录说明](../../../../README.zh-CN.md)构建。历史审计目录、试件和内部构建脚本依赖各自工作区。命令中的工程、回执与请求路径需替换为本次真实输入。

只用测试目录生成的两套试件。使用本机 Python 3.11 以上、Pillow 和已编译的 Windows x64 Release 可执行文件。不会编译 Rust、安装依赖、启动 Blender 或运行插件。每次试验的输出目录必须是全新的绝对路径。

```powershell
$tests = 'C:/SurfaceDemo/tools/surface_workflow/tests'
$inputRoot = 'C:/SurfaceDemo/runtime/audit/material-b-receiver-20261217'
$benchRoot = 'C:/SurfaceDemo/runtime/audit/material-b-bench-20261217'
python -B "$tests/bench/bench.py" --small "$inputRoot/input64" --large "$inputRoot/input2048" --out "$benchRoot/run02" --runs 9 --warmups 2
```

新建输入可使用 [receiver/fixture.py](../receiver/README.md)，分别传入 `--size 64` 和 `--size 2048`。可选参数 `--exe` 指定已编好的核心文件。默认使用 `native/target/release/surface-core.exe`。

## 怎样解读 bench.json

每项都按 Rust 新进程、Python 新进程、同一 Python 内直接调用这三种方式实测，逐轮循环改变先后顺序。报告记录每次耗时和中位数，单位均为微秒。首轮预热前已用 Python 读取相同原件生成参照，文件系统缓存可能持续命中。没有清除系统缓存或独占硬件。

- **wall_us** 对两种子进程都从父进程将同一输入编码为 UTF-8 JSON 开始，包含 Windows 启动、管道、退出和父进程解析。直接调用从已解码的对象开始，省去进程和协议。
- **elapsed_us** 取自子进程自身。Rust 从 main 入口计时，Python 子进程在导入标准库和对应 PNG 模块后计时。包括读标准输入、解析、处理、构造结果，均不含最后的响应序列化和标准输出。二者初始化路径不同，墙钟与内部耗时的差额还包括调度和等待，不能直接称为纯启动时间。
- **describe** 与分辨率无关，只测一次组。Python 侧返回预定义协议元数据。**prepare** 仅覆盖有效 build 输入，检查已构造的请求、绑定、角色、大小声明与去向，读十张 PNG 的文件字节做 SHA-256，按同一排序计算计划 ID。原工程摘要及清单读取在计时前完成。**freeze** 读相同十个文件并核 SHA，解码、计算解码摘要与通道数，统计 chip 红分量及 gM 单通道中 0、中间值、255 的数量。
- Pillow 按 PNG 扫描行顺序输出。16 位单通道高度通过 `I;16B` 导出大端样本，保留完整精度。其他图按原生 L 或 RGBA 输出。每次调用都要求完整 data 与基准结构相等，数值包括每个文件摘要、全部解码摘要和两个直方图。不匹配即停止，不产生成功报告。
- Python 对照只支持这里的固定正例。Pillow 和 Rust png 库对其他编码、异常文件、CRC 和资源约束的行为可能不同。高压缩率试件不代表真实摄影纹理。本测试不涉及材质视觉、贴图烘焙、保存重开、实际插件框架、全流程耗时或其他业务操作。
