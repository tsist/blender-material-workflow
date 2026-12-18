# 普通层遮罩笔触

只处理一张灰度遮罩。在外部 PNG 的像素坐标作画，原图、已有笔迹包、工程与 UV 均保持只读。每次绘制和撤销都生成新目录。CLI 接收 UTF-8 JSON 和该请求文件的 SHA-256。

~~~powershell
$ctl = "C:\SurfaceDemo\blenderctl.ps1"
$jobs = "C:\SurfaceDemo\runtime\audit\my-mask\jobs"
$req = "C:\SurfaceDemo\runtime\audit\my-mask\paint.json"
$key = (Get-FileHash -LiteralPath $req -Algorithm SHA256).Hash.ToLowerInvariant()
$result = & $ctl --jobs-dir $jobs surface strokes --request $req --expected-sha256 $key | ConvertFrom-Json
if (!$result.ok) { throw $result.error.message }
$result.data.output
$result.data.receipt
~~~

## 绘制和重放

将下例的路径、摘要与图像 ID 改成自己的值。源图和可选的保护图分别取文件的 64 位小写 SHA-256。无需保护时删除整个 protect 字段。两图尺寸必须一致，均为单通道 8 或 16 位非交错静态 PNG，无透明通道，每边 1–4096 像素，文件至多 64 MiB。保护图非零即锁定，拒绝全黑保护图。按原始数据码值运算，结果图不继承颜色配置或文字元数据。用于 Non-Color 数据。

~~~json
{
  "schema":"surface.strokes.v1", "op":"paint", "image":"coverage",
  "source":{"path":"F:/masks/base.png","sha256":"原图摘要"},
  "protect":{"path":"F:/masks/guard.png","sha256":"保护图摘要"},
  "strokes":[
    {"id":"line","mode":"add","radius":12,"amount":160,"feather":4,"points":[[20,40],[120,160],[188,124]]},
    {"id":"dot","mode":"subtract","radius":7,"amount":80,"points":[[95,130]]}
  ],
  "undo":[]
}
~~~

- points 为像素中心整数坐标，左下角 [0,0]，向右、向上为正，越界拒绝。单点画圆，多点连续连接并加圆头。同一笔的交叉、回折、重合处只取最大覆盖，分笔按顺序累加或减去并截至有效范围。
- radius 取 1–4096，feather 取 0–radius，单位为像素。默认硬边，包含圆周。羽化使外圈线性衰减，在半径处为零。amount 为整数，8 位取 1–255，16 位取 1–65535。
- 每批 1–256 笔，每笔 1–4096 点。id 取 1–48 个英文字母、数字、点、下划线或短横线，逐笔唯一。图像 ID 须以字母或数字开头。绘制请求规范化后至多 2 MiB，所有线段裁剪后的外接框总计至多 1.28 亿像素。超限可减少折点，或在完整笔画之间分批。
- undo 列出本次跳过的笔 ID。始终从原始底图重新计算。全部撤销时恢复原图文件字节。返回的 replay 指向包含底图副本和完整笔序的请求，可原样重放或另存一份改填。保留该作业目录和绝对路径。换图复用需自行核对 UV、分辨率和方向，重新指定源图与保护图摘要。
- 输出中的 report 记录逐笔实际改动与拦截数、最终增减像素数和解码像素摘要。像素摘要按 PNG 自上而下的行顺序计算，16 位用大端字节。verify 指向可直接再次提交的复验请求，复验会校验回执及其引用文件，然后重算整张图。回执摘要须来自可信的原始运行。

## 按回执撤销

把原结果的 data.receipt 对象填入下例，ids 指定仍然生效的笔。沿用上面的命令并换用新请求文件和新摘要。

~~~json
{"schema":"surface.strokes.v1","op":"undo","receipt":{"path":"F:/jobs/strokes/作业目录/receipt.json","sha256":"回执摘要"},"ids":["dot"]}
~~~

独立复验使用同一结构，将 op 改为 verify 并删除 ids。

## 接入普通图层

1. 新建时将 data.draft_images 合入 surface.recipe.v1 的 targets[i].recipe.images，在覆盖层 channels 填入 {"coverage":{"image":"coverage","component":"R"}}，图像 ID 按实际填写。按常规 draft、预演和候选流程继续。
2. 续编时检查 surface inspect 的材质、实例、记录和目标图像摘要。将 data.change 原样填入 surface.request.v2 的 edit.change，edit.op 选 retouch。paint 的旧图摘要指向底图，按回执 undo 的旧图摘要指向该回执输出。未改变文件时不提供 change。换图会影响共用该 ID 的所有绑定，需核对角色、位深、尺寸和定位标记。
3. 本工具不从工程提取图像，不改投影，不处理 RGB 或打包通道，不作用户签收。禁改只保证源图像素不变。插值、接缝、重叠 UV 和镜头中的影响仍要检查。若需保护实际画面边缘，请为过滤范围预留保护带。
