# 切线法线：原生扩边、普通 RGB 扩边和缺失 UV 的对照

**原生 NORMAL + TANGENT 请求 Adjacent Faces 仍走 Extend。** [固定构建的 Bake 初始化](https://github.com/blender/blender/blob/02f0899d78e3/source/blender/editors/object/object_bake_api.cc#L1775-L1779) 覆盖模式，也对 UV pass 如此。实验实测的是原生切线 Normal，UV pass 仅核源码。**普通 EMIT 的 Adjacent Faces 是另一条路**，不能直接拿来给现成的切线法线 RGB 做跨岛扩边。

## 实验

- Blender 5.3.0 `02f0899d78e3`、Cycles CPU SVM、8 样本、种子 0，正面正交，测量线性浮点 EXR。渲染只用于读取实际法线方向，不是产品渲染。
- 合成平片两面共享一条几何边；左岛 `T=+X, B=+Y`，右岛 `T=+Y, B=−X`。高模是斜率 `−0.75` 的连续平面，世界法线恒定 `(0.6, 0, 0.8)`。烘焙 128²，原生切线 OpenGL +Y。
- 另在平片材质中逐次测量 Normal Map 的世界方向，常量颜色跟随试验控制；缺失名称一组仅改 Normal Map 的 UV 名，不动颜色。[固定构建如何解析命名切线](https://github.com/blender/blender/blob/02f0899d78e3/intern/cycles/scene/shader_nodes.cpp#L7378-L7418)；[缺失时的 SVM 回退](https://github.com/blender/blender/blob/02f0899d78e3/intern/cycles/kernel/svm/tex_coord.h#L233-L248)。

| 对照 | 实测 |
| --- | --- |
| 正确命名 UV，按各岛分别编码 | 左右均倾斜 36.870°，朝 +X，两侧方向一致 |
| 强度 0；强度 1 但 UV 名不存在 | 两种均返回 +Z；单看平整表面无法区分 |
| 两岛读同一 RGB、不换基编码 | 左偏 +X，右偏 +Y，两岛方向差 50.208° |
| 原生 Normal 零扩边 → Extend 8 | 改变 2,336 个岛外像素；零扩边空白填的是中性法线而不是透明，不能用该图 Alpha 判岛 |
| 原生 Normal Extend 8 → 请求 Adjacent Faces 8 | 0 像素变化，浮点数组与 EXR SHA 都一致 |
| EMIT Extend 8 → Adjacent Faces 8 | 1,493 个 RGBA 像素变化；共享边左岛 gutter 的 262 个像素由本岛颜色换成右岛颜色 |

岛外取点 `(50,48)`，以左下为原点。EMIT Extend 给出约 `(0.8,0.5,0.9)`；EMIT Adjacent Faces 给出约 `(0.5,0.2,0.9)`。把后者当左岛的一整份法线来解，方向错 **50.208°**。这是该 gutter 像素经基变换计算的误差，不代表相机实际通过滤波读到同样大的误差。

![线性 EXR 假彩色及扩边对照，黄框标左岛 gutter](images/tangent-normal-uv-guard.png)

## 复跑

在新目录解包已登记的 R16 / R17 单件复跑包为 `r16/`、`r17/`；使用团队云端登记的上述 Blender 构建。下面脚本仅在新目录组装固定 CLI 和材质草稿，先通过 CLI 做已校验的作者工程保护与冷开，再调用[合成探针](evidence/tangent-normal/r19_fixture.py)。不会替换正常插件或安装。读回用 FFmpeg、NumPy 和 Pillow。

```sh
CPUSET="$ALLOWED_CPUSET" BLENDER_BIN="$VERIFIED_BLENDER" \
  bash /path/to/wiki/docs/wiki/labs/evidence/tangent-normal/replay.sh
```

[六份原生烘焙、四张 EXR 的哈希及方向统计](evidence/tangent-normal/r19-receipt.json)。另行用 FFmpeg 解码；六个 bake 的每个 float 与 Blender 内存数组相同。所有证据限合成双岛，未据此改变工具箱默认、贴图分辨率、实际引擎 mip 或 EEVEE。

## 应用前先筛几何：便携工具箱反例

对既有便携工具箱的已求值三角网格做离线筛查：先找两面共享同一几何边、两侧 UV 不连续的切口；再按相邻三角面的几何法线夹角、长度和切线方向筛。把两侧切线最短旋转到共同法线平面再比较。对这个诊断用例，门槛是长 ≥9 mm、几何夹角 ≤5°，并且切线转角 ≥45° 或 UV 手性不同。门槛不是通用资产放行线，也不是 MikkTSpace 插值实测。

工具箱有 856 条双侧切口，312 条长 ≥9 mm；这 312 条最小几何夹角约 45°，**没有一条满足形体连续门槛**。先前用于粗糙度对照的 93–136 边长 41.8 mm、切线转约 90°，但几何夹角也达 52.86°。该切口不能用来隔离法线贴图接缝与真实转角。相同筛法在合成共面 90° UV 正例检出 1 条，正交双边 19/19 可见；给几何加 45° 转角后拒绝该边，倒序输入也不改变工具箱筛查结果。

因此未给这只工具箱做第二条法线接缝渲染。下次在有独立形体连续控制的资产上，再以射线可见性和目标采样的 gutter 权重排机位。单条边接缝大不等于法线图坏；先用几何与 UV 把测试的变量分开。

## 两通道法线：还原 Z 与块量化分开验

**证据：两张既有 Blender 5.3 工具箱的 256² RGB16 切线法线，实际解码后做离线运算。** 同一工具箱、相同 UV 和灯光工单，弱版和增强版来自[此前的法线/高度对照](native-material-extract.md)。输入 SHA 分别为 `da5bedd4b5eee79f87e0b9b8f34585625ae5dfe6a4bceb586aaa0ea9575c55e3`、`8ecb3be1bec768e6e3136257332368537bcdeaf6b6d02b8432be5b13baa7c28e`。没有新渲染、GPU 或引擎验收。

[Direct3D BC5 的格式结构](https://learn.microsoft.com/en-us/windows/win32/direct3d10/d3d10-graphics-programming-guide-resources-block-compression#bc5)在 4×4 块内分别为 R、G 存端点和索引。本次只模拟逐块量化：选每通道的量化极值，取八档线性插值的最近值，**不是实际 BC5 编码**。正半球用 `sqrt(max(0, 1-x²-y²))` 还原 Z 后归一化；照度是分析用的切线 +V、离平面 5° 的点积。输入全部 4096 块符合正 Z、模长偏差小于 0.01。纹素统计含 UV 外填值；另报 R/G 非中性集合，既不把中性值当透明，也不把非中性当 UV 覆盖。

| 处理 | 弱版最大角偏 / 点积误差 >0.005 | 增强版最大角偏 / 点积误差 >0.005 |
| --- | --- | --- |
| 原 RG16 直接还原 Z | 0.000039° / 0 | 0.001531° / 0 |
| 逐纹素 RG8，再还原 Z | 0.316524° / 0 | 0.316524° / 0 |
| 4×4 极值八档，再还原 Z | 0.316524° / 0 | 1.269517° / 734 |

增强版的 734 个中，161 个来自 1883 个 R/G 非中性纹素；平坦输入邻近高变化时也可能被量化到非中性。增强版块内量化的非中性 P95 为 0.587°，最大点积误差 0.021071。**只比较全图均值会漏掉这类局部变化；只看逐纹素 RG8 也不能预报逐块取档。** RG8 在本实验用 `2q/255-1` 解码，中性 0 不可精确表示，约 0.317° 的平坦偏差不能归因于切线基错接。

可复验命令：`python rg_normal_probe.py <已知SHA的弱版法线PNG> <已知SHA的增强版法线PNG>`。用 FFmpeg 输出线性数据字节（不加色彩变换滤镜），NumPy 计算。

```python
import subprocess as s, sys, json, hashlib, struct
from pathlib import Path
import numpy as np
def read(p):
 b=Path(p).read_bytes(); w,h,bd,mode=struct.unpack('>IIBB',b[16:26]); assert bd==16 and mode in (2,6) and w%4==h%4==0
 raw=s.check_output(['ffmpeg','-v','error','-i',p,'-pix_fmt','rgb48le','-f','rawvideo','-'])
 return np.frombuffer(raw,'<u2').reshape(h,w,3),hashlib.sha256(b).hexdigest()
def blocks(a):
 h,w,c=a.shape; return a.reshape(h//4,4,w//4,4,c).transpose(0,2,1,3,4).reshape(-1,16,c)
def norm(a):
 return a/np.maximum(np.linalg.norm(a,axis=-1,keepdims=True),1e-9)
def reconstruct(rg):
 z=np.sqrt(np.maximum(0,1-(rg**2).sum(axis=-1,keepdims=True)))
 return norm(np.concatenate([rg,z],axis=-1))
def stats(arr):
 return [round(float(x),6) for x in np.percentile(arr,[50,95,99,100])]
for p in sys.argv[1:]:
 raw,sha=read(p); enc=blocks(raw/65535); xyz=enc*2-1
 valid=(xyz[:,:,2]>0).all(axis=1)&(abs(np.linalg.norm(xyz,axis=-1)-1)<0.01).all(axis=1)
 enc=enc[valid]; xyz=norm(xyz[valid]); rg=enc[:,:,:2]; q=np.rint(rg*255)
 lo,hi=q.min(axis=1),q.max(axis=1)
 palette=lo[:,None,:]+(hi-lo)[:,None,:]*np.linspace(0,1,8)[None,:,None]
 near=np.argmin(abs(rg[:,:,None,:]*255-palette[:,None,:,:]),axis=2)
 packed=np.take_along_axis(palette,near,axis=1)/255
 light=np.array([0,1,np.tan(np.deg2rad(5))]); light/=np.linalg.norm(light)
 neutral=(np.abs(xyz[:,:,:2]).max(axis=-1)<0.00005)
 differentiated=(~neutral)
 rec={}
 for name,out in {'RG16+Z':reconstruct(rg*2-1),'RG8+Z':reconstruct(q/255*2-1),'4x4 extrema+Z':reconstruct(packed*2-1)}.items():
  ang=np.rad2deg(np.arccos(np.clip((xyz*out).sum(axis=-1),-1,1)))
  lum=abs(np.maximum(0,xyz@light)-np.maximum(0,out@light))
  rec[name]={'angle-p50/p95/p99/max':stats(ang),'luma-p50/p95/p99/max':stats(lum),'luma>.005':int((lum>.005).sum()),'neutral-angle-max':round(float(ang[neutral].max()),6),'nonneutral-angle-p50/p95/p99/max':stats(ang[differentiated]),'nonneutral-luma>.005':int((lum[differentiated]>.005).sum())}
 flat=np.logical_and((np.ptp(rg,axis=1)==0).all(axis=-1), (xyz[:,:,2]>.9999).all(axis=1))
 print(json.dumps(dict(sha=sha,size=raw.shape[:2],blocks=int(valid.sum()),all_blocks=int(valid.size),accepted=int(valid.sum()*16),flat_blocks_texels=int(flat.sum()*16),nonneutral=int(differentiated.sum()),results=rec),ensure_ascii=False))
```

将来如有目标引擎的明确交付，分别测真实压缩器、目标着色器的中性解码约定、各 mip 与掠射局部，且固定 UV 覆盖图。本轮不改现有 PNG16/Height EXR 交付，也不定通用的角误差阈值。
