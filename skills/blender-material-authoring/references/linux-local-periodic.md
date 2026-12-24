# Linux 本地周期、贴图重建与取用

这份说明随材质技能包分发。技能 ZIP **不含** Linux 本地生产执行器；
从配套源码检出或经核实的发行取得下面的实际入口，查看 discover 和 help。
确认用户授权、原文件保护和本机资源后再执行。Windows 托管命令与 Linux
本地新建文件是不同路线。

## 1. 有界数值网格：真实几何周期投射

先明确目标物理周期、参考和分层材质身份。下例仅为单一高度场和固定光学值，
不是任意高模或全部粗糙度变化。行零对应 V=0，整数微米；不要重复端点。

```json
{
  "schema": "surface.periodic-grid.v1",
  "name": "Small metal relief",
  "size_mm": [125, 125],
  "heights_um": [[0, 800, 0, -800], [800, 1400, 800, 0],
                 [0, 800, 0, -800], [-800, 0, -800, -1400]],
  "resolution": 128,
  "samples": 64,
  "base_color_linear": [0.25, 0.32, 0.38],
  "roughness": 0.45,
  "metallic": 0.0
}
```

在配套源码根目录：

```sh
./blenderctl discover --product surface --actions
./blenderctl surface-local periodic-bake-new --help
D=$(mktemp -d)
./blenderctl surface-local periodic-bake-new --request /absolute/trusted/grid.json \
  --expected-sha256 "$GRID_SHA256" --blender /absolute/trusted/blender \
  --output "$D/tile.zip"
mkdir "$D/tile"
unzip "$D/tile.zip" -d "$D/tile"
```

- 输入 4–64 行列、20–1000 mm 矩形周期、64/128/256/512 像素、8–64 样本、
  整数微米高度与相邻及跨边坡度不超过 1.5。光学值为线性基色与标量。输入
  可信摘要、目标目录和 Blender 二进制均由调用方核实；本机至少保留
  2 GiB 可用内存与 3 GiB 输出卷空间，共享生产环境先取得既有 Blender 作业锁。
- 3×3 周期高模覆盖中间活动 UV 单四边面。Cycles 真正投射颜色、粗糙度、
  金属度、切线 +Y 法线与几何 AO；最终高度由冻结几何逐像素中心的真实射线
  相交计算。原 Cycles 高度另外保存为比较参考，不替代最终高度。
- 完整 ZIP 内含真实六张 16 位贴图、仅 Material 的原生库、物理尺度与高度
  基准、覆盖和检查记录。接收进程重开之前，暂存源高模与独立原图已移除。
  不接受任意已存 .blend、未受管节点图、额外路径、既有输出覆盖或托管作业替代。

## 2. 独立重建

在完整 tile 或面板完整导出的同目录清单及贴图基础上，使用下列接口。
摘要取可信清单与转换输出；已烘到贴图的面板倍率不可再乘一次。

```sh
python3 -B skills/blender-material-authoring/scripts/tile_variant.py \
  "$D/tile/manifest.json" "$D/maps.json" \
  --expected-sha256 "$MANIFEST_SHA256" --maps-only
./blenderctl surface-local maps-new --request "$D/maps.json" \
  --expected-sha256 "$MAPS_SHA256" --blender /absolute/trusted/blender \
  --output "$D/receiver.blend"
```

转换后没有 studio 渲染请求；角色明确，颜色使用 sRGB，法线、标量、AO、
高度使用非彩色。AO 与高度作为独立辅助图；如果确需位移、微层、端面映射、
自定义切线，不应为迁移而擅自舍弃物理通道。改后需核对真实图像、活动 UV、
原生工作副本与独立重开。

## 3. 从可信的本地内容包取用

```sh
python3 -B scripts/linux_native/receive_catalog_material.py \
  --index /absolute/trusted/catalog/index.json --expected-index "$INDEX_SHA256" \
  --asset my-material --expected-asset "$MATERIAL_SHA256" \
  --blender /absolute/trusted/blender --output "$D/catalog-sample.blend"
```

这个命令只用于用户已确认来源的内容包与其可调 Surface 材质，输出新 UV 球。
摘要只证明读取字节一致，不证明未知 Blender 文件安全。它不会写入既有工程、
不会修改或正式发布内容包、不会签署或代替 Windows 的 tile-retrieve 托管事务。

## 4. 已测证据与尚未核实

[公开 Linux CI 实测](https://github.com/tsist/blender-material-workflow/actions/runs/51485341159)
使用固定官方 Blender 包并核版本和摘要，完成 128² 平地与非对称起伏、以及
160×96 mm 非方形的 64×64 输入网格与 512² 输出，真实六图以及可编辑重建。
262,144 个中心射线全覆盖，编码实际高度相对于独立三角插值最大误差
0.1605 微米，半周期高度最大差 0.315 微米，AO 边缘分段均值差最大约
0.0043。每件工作仍需要真实覆盖、法线方向、活动 UV、四角、半周期、
物理意义和原生重开核验。随机 AO 并不保证逐像素完全相等。

这是小型、公开数值输入和实际材质工具的可复查证据，不是任意已有 .blend
高低模投射或 4K 托管烘焙的证明，不是双引擎最终渲染、商业资产质量或
正式入库验收。原有 Surface 工作室、Windows 托管事务、未知依赖、项目
保护和用户明确的停步要求仍然有效。
