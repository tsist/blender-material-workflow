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

## 接收验收串联：包的回执和 Blender 的回执各验一次

证据：用 [R50 预检](evidence/material-package-preflight.json)、[R53 ZIP 竞争](evidence/material-zip-commit.json) 和 [R45 主控失联](evidence/linux-supervisor-acceptance.json) 存档字段做 9 组联合规则回放。三个实验各自独立；回放的正例是组合数据，不是一次真实的整链安装或接收。

在接收方把下列顺序组织成一次验收：上一关失败就停在对应工序；保留诊断件，重试另开作业目录。每关的期望字段来自上一份已经固定的工单或回执，不能拿现收文件重算后回填成期望值。

| 关卡 | 核对字段 | 典型反例 |
| --- | --- | --- |
| 交付包 | 独立可信的 ZIP SHA；发布回执也必须指向该 SHA，并匹配资产、版本、权限 | 另一 ZIP 内层文件完全相同，也有自己的合法摘要，但不是本次工单要求的归档；ZIP 完整且有文件名但根本没有发布回执 |
| 用途 | 当前工单、清单角色和允许用途一致 | 原生检查件被当成另一工程中的 Append 成果 |
| 受管作业 | 同一个作业 ID 出现在状态和最终回执，终态成功；回执匹配冻结的输入 SHA | worker 正常退出但没有主控最终回执；拿另一作业的回执；源文件 SHA 不对 |
| 实际接收物 | 从实际字节算候选 SHA，对照本作业最终回执；从新目录冷开后再看依赖 | 能打开且零外链的诊断件替换了正式件；候选摘要正确但接收项目还有依赖未交齐 |

回放中，1 组匹配的组合仅到「原生检查可用」，另外 8 组各停在上表对应关卡。R53 的两个真实 ZIP 摘要可检出“内层一样、外包不同”，R45 两个真实候选摘要可检出“内嵌图相同、替换了正式候选”。如果资产使用外部贴图，最后一关验证**声明与实际绑定逐项一致**，而非要求一概零外链；对 R45 已打包的单材质检查件才要求零外链。

**Linux 接收流程：** 预检阶段核对已经验证的 Blender 构建、CLI 基线、材质插件及兼容补丁摘要，不用「二进制能启动」当作写入验证。第一次写入只在隔离副本上做，用正确源 SHA 发起受管作业，保存 `job status` 与 `job result`；最后用独立的审查作业做 `project verify`。 [已有原生复跑命令和作业](linux-supervisor-acceptance.md#受保护入口恢复复跑)可作为单关证据。本页未执行统一命令、未重新安装工具，也未验证原生 Append 或画笔。

## PNG 交接差异：分开验文件、采样值和色彩解释

交付先用发布方的文件 SHA-256 验原件。SHA 不符就隔离并报差异，不能用接收方重算的值放行。排错才比较解码后的精确采样值和色彩解释，判断是无损重编码、色彩标签改动，还是贴图本身真的改了。

**证据：对真实导出文件做受控改动。** 2026-12-08，R41 CarryToolbox Base Color，256² RGBA16，原文件 SHA-256 `5587e2a98f7b736662fca9f212e37966c4f089c739c0a917cd07268770f12181`、FFmpeg `rgba64le` 采样 SHA-256 `3fe4fb690e87be539f39cb3cfe8ddcc65c8bc71a7c585df16706d1f232f51c34`。原文件保留，三张候选均重新读回。

| 候选改动 | 文件 SHA | 解码后的采样 | FFprobe 传递函数 | 判定 |
|---|---|---|---|---|
| 相同过滤扫描行，用 zlib level 0 重编码 | 不同 | 完全相同 | sRGB | 像素和标签未改，文件不是发布原件 |
| IDAT 一字节未动；将 cICP 的传递函数从 13 改为 8，移除旧的回退标签 | 不同 | 完全相同 | linear | 颜色解释已变，单验像素会漏 |
| 保留标签，只给 (164,204) 红通道加一个 16 位码值 | 不同 | 仅一个通道值不同 | sRGB | 确实有数据改动 |

**读数。** 第二个反例中同一红通道码值仍为 12320。若解释为 sRGB，解码线性值为 0.029486；若解释为线性，为 0.187991。本轮只运行 FFmpeg/FFprobe 与公式对照，没有测 Blender/OCIO 或其他接收器究竟服从标签还是赋值；正式验收还需读取实际材质绑定的色彩空间。PNG 的标签优先顺序见 [W3C PNG 规范 §4.3](https://www.w3.org/TR/png/#4Concepts.ColorSpaces)：先看接收器支持的最高优先级，不只查 `gAMA` 或文件扩展名。

<details>
<summary>复跑：真实 PNG 上的三种受控改动</summary>

保存下面代码为 `probe.py`。先检查输入 SHA，然后运行 `python probe.py base_color.png candidates`。只写候选目录；用 Linux、NumPy、FFmpeg/FFprobe。

```python
import hashlib, json, pathlib, struct, subprocess, sys, zlib
import numpy as np
sig=b'\x89PNG\r\n\x1a\n'
sha=lambda b:hashlib.sha256(b).hexdigest()
def chunks(b):
    assert b[:8]==sig
    i=8
    while i<len(b):
        n,tag=struct.unpack_from(">I4s",b,i)
        dat=b[i+8:i+8+n]
        assert zlib.crc32(tag+dat)==struct.unpack_from(">I",b,i+8+n)[0]
        yield tag,dat
        i+=n+12
    assert i==len(b)
def pack(parts):
    return sig+b"".join(struct.pack(">I",len(d))+t+d+struct.pack(">I",zlib.crc32(t+d)) for t,d in parts)
def raw(p):
    return subprocess.check_output(["ffmpeg","-nostdin","-v","error","-i",str(p),"-frames:v","1","-pix_fmt","rgba64le","-f","rawvideo","-"])
p=pathlib.Path(sys.argv[1])
b=p.read_bytes(); cs=list(chunks(b))
w,h,bd,col,_,_,inter=struct.unpack(">IIBBBBB",dict(cs)[b"IHDR"])
assert (bd,col,inter)==(16,6,0)
assert dict(cs)[b"cICP"]==bytes([1,13,0,1])
s=raw(p); x=np.frombuffer(s,dtype="<u2").reshape(h,w,4)
tags={b"cICP",b"iCCP",b"sRGB",b"cHRM",b"gAMA"}
profile=lambda parts: [(t.decode(),sha(d)) for t,d in parts if t in tags]
idata=lambda parts:b"".join(d for t,d in parts if t==b"IDAT")
def replace_idat(new):
    pos=next(i for i,(t,_) in enumerate(cs) if t==b"IDAT")
    return cs[:pos]+[(b"IDAT",new)]+[(t,d) for t,d in cs[pos:] if t!=b"IDAT"]
changes=x.copy()
assert changes[204,164,0]<65535 and changes[204,164,3]==65535
changes[204,164,0]+=1
scan=b"".join(b"\0"+row.astype(">u2").tobytes() for row in changes)
cases={
    "recompressed":(replace_idat(zlib.compress(zlib.decompress(idata(cs)),level=0)),(False,True,True,0)),
    "retagged-linear":([(t,bytes([1,8,0,1]) if t==b"cICP" else d) for t,d in cs if t not in tags-{b"cICP"}],(False,True,False,0)),
    "one-code-edit":(replace_idat(zlib.compress(scan)),(False,False,True,1))
}
out=pathlib.Path(sys.argv[2]);out.mkdir(exist_ok=True)
def fftag(p):
    return subprocess.check_output(["ffprobe","-v","error","-select_streams","v:0","-show_entries","stream=color_transfer","-of","csv=p=0",str(p)]).decode().strip()
print(json.dumps(dict(case="original",file=sha(b),pixel=sha(s),transfer=fftag(p),idat_sha=sha(idata(cs)),bytes=len(b))))
for name,(parts,expected) in cases.items():
    dest=out/(name+".png")
    altered=pack(parts);dest.write_bytes(altered)
    checked=list(chunks(dest.read_bytes()))
    sp=raw(dest); delta=int(np.count_nonzero(np.frombuffer(sp,dtype="<u2")!=x.ravel()))
    observed=(sha(altered)==sha(b),sha(sp)==sha(s),profile(checked)==profile(cs),delta)
    assert observed==expected,(name,observed,expected)
    print(json.dumps(dict(case=name,file=sha(altered),pixel=sha(sp),profile_match=observed[2],changed_components=delta,transfer=fftag(dest),idat_sha=sha(idata(checked)),bytes=len(altered))))
v=int(x[204,164,0]); c=v/65535
print(json.dumps(dict(x=164,y=204,red16=v,srgb_decoded=((c+.055)/1.055)**2.4,linear_tag_decoded=c)))
assert p.read_bytes()==b
```
</details>

### 冷开、块 CRC 和解码退出码都通过，仍要验图像完整

**实测，2026-12-08。** 用工具箱的真实 `roughness.png`（256 × 256、RGBA16、非交错、发布 SHA `6eee95eae117e65466ba1f70cb00d02d2c1c7889473aa95008547a4d99ea9aba`）。在两个隔离接收目录制作离线反例，再用各反例真实字节建立试验清单。重建工程 SHA 始终为 `2ea2275980bac49dc9abf2e07ab402dda006643cc97f61bffb3be8219abce7a1`。同一 Blender 5.3.0、blenderctl 0.64.0 的既有受保护 Linux 只读适配：三个独立冷开都报 `open=pass`、9 个外链存在、0 个未声明，原工程和原贴图 SHA 未变。

| 输入与作业 | PNG 块 CRC / Pillow `verify()` | Pillow 13.0.0 `load()` | FFmpeg 7.1.5 `-xerror` | IDAT 完整性 |
| --- | --- | --- | --- | --- |
| 原图 `6d3e4bc44e184ae0aefbaf1afc70e1e3` | 通过 | 通过 | 通过 | 524,544 字节 |
| 仅改流末尾校验字节、重算块 CRC `e53fdfc00ed74489908b375cf804a45c` | 通过 | 拒绝 | 拒绝 | zlib 返回 incorrect data check |
| 去掉末尾 1,024 字节滤波数据，再合法重压 `1fcd775a46aa41e9ba00a52bd0110e33` | 通过 | 拒绝 | **退出 0，仍输出一帧** | 523,520 字节，少于 IHDR 定义的全图 |

第三组用 FFmpeg 输出 RGBA16 并与原图逐像素对比：最后一行的 91 个像素不同，最大通道误差 65,535，其他行未变。**不能用“给了我一帧”当成读全。** [W3C PNG 第三版压缩说明](https://www.w3.org/TR/2025/REC-png-3-20250624/#10Compression)区分块 CRC 和 zlib 流检查；滤波扫描行还须与 IHDR 的尺寸、位深和通道数对齐。本样本每行有 1 字节滤波类型 + 256 × 8 字节像素数据。

**复跑。** 篇首的发布 SHA 与路径门槛保持不变。下面是非交错 RGBA16 工具箱样件的严格扫描行验收补充；先用正常 PNG 头与块扫描验证顺序/CRC，再把所有 IDAT 负载拼为 `payload`。不把该公式用于 Adam7、RGB、灰度或其他格式。

```python
import zlib
from PIL import Image

def load_toolbox_rgba16(path, payload, w, h):
    assert (w,h)==(256,256)     # 先按 IHDR 锁定 16-bit RGBA、非 Adam7
    want = h * (1 + 8*w)
    z = zlib.decompressobj()
    raw = z.decompress(payload, want+1)
    assert len(raw)==want and z.eof and not z.unused_data and not z.unconsumed_tail
    assert all(t<=4 for t in raw[::1+8*w])
    with Image.open(path) as im:
        assert im.size==(w,h)
        im.load()
```

复造第一反例时只改最后一块 IDAT 的最后一个字节，再计算该块 CRC；第二反例将最后 1,024 字节去掉，重压为一个 IDAT，其余块保持原次序。测试清单重算仅用于隔离“格式可解码”这一变量；正式接收仍与发布时的哈希对账。冷开验证本例未强制 Blender 解码贴图像素，没有运行 Blender 渲染，不据此判断它具体会显示什么。
