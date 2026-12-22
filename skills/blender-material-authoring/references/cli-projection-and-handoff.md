# Surface 制作、返修和取用

独立材质、平铺贴图与高模到单周期投射直接走[烘焙与材质重建](tile-baking.md)。本页的普通层、对象配方和按槽交换保留具名 UV 与边缘延展。即使得到单材质副本，仍未证明双轴平铺，禁止直接改受管图后沿用旧回执。

按[公共入口](public-cli.md)准备环境。执行前用 `surface describe` 和 `surface <动作> --help` 核对当前能力。下文均从项目根运行 PowerShell 7。每次把请求写在作业目录之外的独立版本目录，使用 UTF-8 JSON，绝对路径、真实对象及大小写一致的材质名。处理中文路径时用 JSON 序列化器。勿自行拼接反斜杠。

## 从已拆分的图层开始

`recipe` 的 `draft` 操作把明确声明的图片、分量、常量和遮罩转换为普通批次。输入空槽的最小示例在 [recipe-draft.json](../assets/recipe-draft.json)。替换工作副本路径、可信摘要、对象、槽和已有 UV。模板的第二层模拟保护膜，正式制作请按工艺调整或删除。批次可以只有一个目标。手工确认输入之后再固定请求摘要。

```powershell
$ctl = './blenderctl.ps1'
# $jobs、$request 与 $token 分别是作业根绝对路径、请求文件绝对路径与本次唯一请求号。
$common = @('--jobs-dir',$jobs,'--timeout','600','surface')
$path = (Resolve-Path -LiteralPath $request).Path
$key = (Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash.ToLowerInvariant()
$r = & $ctl @common recipe --request $path --expected-sha256 $key | ConvertFrom-Json
if (-not $r.ok) { throw $r.error.message }
$r.data.targets
$batch = @('--request',$r.data.batch,'--expected-sha256',$r.data.batch_sha256,'--request-id',$token)
$plan = & $ctl @common batch-plan @batch | ConvertFrom-Json
if (-not $plan.ok -or $plan.data.phase -ne 'planned') { throw 'Inspect batch state and request ID' }
$plan.data.targets
```

此时核对图层顺序、每个插口的消费者、通道角色、几何、旁件和未绑定资源。检查 `unprobed` 中的图，有必要时补定位点。预演通过且意图一致再执行。请求号为 1–64 位小写字母、数字、下划线和连字符，首位用字母或数字。前后命令用同一个号、请求文件和作业根。

```powershell
$b = & $ctl @common batch @batch | ConvertFrom-Json
if (-not $b.ok -or $b.data.phase -ne 'verified' -or -not $b.data.receipt.independent_reopen) { throw 'Check batch-status' }
$b.data.receipt | Select-Object candidate,candidate_sha256,targets
$b.data.receipt_path
$b.data.receipt_sha256
```

以上只说明生成并复验候选。继续[看实图](acceptance-and-delivery.md)。若已有合法的 `surface.batch.v1` 可直接从 batch-plan 开始。重复查询 `batch-status --request-id TOKEN`，核对 `error`、`next_action`、状态摘要和各阶段。中断且原进程已结束，按提示用 `batch-recover --request-id TOKEN --expected-sha256 STATE_SHA`。旧作业与旧构建绑定。新输入、新实现或新任务另起编号，不能借用旧回执。

### 加入 AI 已生成的多张图

在目标的 recipe 中设置共同的 `registration`，每个逻辑图 ID 声明一次真实路径、摘要和角色。在 layer.channels 下直接指定来源。以下两个片段属于同一份配方。

```json
{"images":{
  "color":{"path":"C:/SurfaceDemo/sample/color.png","sha256":"<sha256>","role":"sRGB"},
  "orm":{"path":"C:/SurfaceDemo/sample/orm.png","sha256":"<sha256>","role":"Non-Color"},
  "edge":{"path":"C:/SurfaceDemo/sample/edge.png","sha256":"<sha256>","role":"Non-Color"}
}}
```

```json
{"layers":[
  {"id":"ground","channels":{"base_color":{"image":"color","component":"RGB"},"ao":{"image":"orm","component":"R"},"roughness":{"image":"orm","component":"G"},"metallic":{"image":"orm","component":"B"}}},
  {"id":"polish","kind":"roughness","strength":0.35,"channels":{"coverage":{"image":"edge","component":"R"},"roughness":0.22}}
]}
```

- 以上 ORM 顺序只适用于确有该声明的文件。RGB 颜色与线性数据分开。按需在图像声明加 `landmarks` 数组，每项填左下原点像素 x、y 和全部源分量原始整数 codes。必须来自可信锚点。文件摘要、尺寸与同名标识不能证明套准。接图前核对非对称标记及真实特征边界。
- 法线用 Non-Color RGB。配方附 `"normal":{"space":"tangent","green":"+Y","triangulation":"observed"}`。高度与同层法线配对，附 `"height":{"zero":0.5,"metres_per_unit":0.0004,"mode":"bump_once"}`，示例数值须按来源替换。折射率灰度图仅在编码已知时加 `"encoding":"ior_x3_plus_1"`。
- 未确定投影、方向或单位的深度图不填入 images。可在配方列 `"unbound":[{"file":"depth.png","label":"depth","missing":["projection","units"],"allow_material_height":false}]`，核验后再用。若它是必需输入，未解决前暂停该项。
- 除图像外可直接用线性数值、线性颜色数组，或显式给出棋盘格 `{"low":0.2,"high":0.4,"scale":12}`。基底必须给颜色、粗糙度、金属度，并先声明后续要改的通道。覆盖层带强度和可选遮罩。开关用布尔值。零强度必须保留。握持层由单独的几何预设生成。

## 返修和换件

对当前副本先查 `surface inspect FILE --object NAME --slot N --expected-sha256 SHA`。确认 `data.target.surface.issues` 和 `changes` 为空。记录 material、instance_id、author_sha256、图像身份及旧图摘要。手改或疑似串改时先保全差异，不能直接重建覆盖。

普通层修改可用单目标或多目标批次。保留原始对象和槽，填当前材质名和本次新名称。一次每槽只改一项。各槽可选不同改法，但初建和返修要分批。已打包原图从工程中读取。

```json
{"schema":"surface.batch.v1","source":"C:/SurfaceDemo/sample/author.blend","expected_sha256":"<file_sha256>","targets":[
  {"object":"Body","slot":0,"expected_material":"Coat","edit":{"op":"retouch","name":"Coat B","expected_instance":"<instance_id>","expected_record":"<author_sha256>","change":{"op":"strength","layer":"polish","value":0.5}}}
]}
```

也可提交 `{"op":"enabled","layer":"polish","value":false}`，或 `{"op":"replace_image","image":"edge","expected_sha256":"<old>","path":"C:/SurfaceDemo/sample/new.png","sha256":"<new>"}`。换图保持角色、位深和尺寸。核对所有使用这张图的插口。

- 单件分支使用 `surface.request.v2`，顶层放 source、expected_sha256、branch、generation 和一个目标的 object、slot、expected_material、edit。新分支从 0 开始。用 `plan --request PATH` 后执行 `run --plan PLAN --expected-sha256 PLAN_SHA --request-id TOKEN`。同一作业根用 lookup 查看现场，按 recover 帮助处理异常。单件 observe 会隔离对象，不能代替完整审看。单件 accept 推进工作分支，仅在审看通过且获相应授权时用。
- 握持按目标网格面域、禁区、方向和原有笔迹核查。用 compose 建立，revise 修改固定值或接纳升级。换网格通过 transfer 重绑；缺锚点则保留修正停下。换件用 `surface transfer --help` 核对输入和请求号。
- 直接从另一工程的普通已打包槽独立取用，按 `surface reuse --help` 提交 donor、target、fit。只认外层 receipt_file。几何专用遮罩不能借普通取用跳过重算。

## 保存可复用材质

`surface recipe` 各操作都使用同一组 `--request` 和 `--expected-sha256`，每次重新固定本次请求文件。只使用可信文件。普通层保存例子如下。

```json
{"schema":"surface.recipe.v1","op":"save","item":{"id":"enamel.ivory","revision":1,"origin":"自制样件编号","license":"仅本机验证"},"donor":{"source":"C:/SurfaceDemo/sample/current.blend","expected_sha256":"<sha256>","object":"Body","slot":0,"expected_material":"Coat B","expected_instance":"<instance_id>","expected_record":"<author_sha256>","uv":"SurfaceUV"}}
```

- 通用配方选固定的本地 `--jobs-dir`，按 item.id 和 revision 保存在其中的 `recipes/library`，同一版本禁止覆盖。查目录用 `{"schema":"surface.recipe.v1","op":"list"}`。目录只报告当前观测，保留保存时的外部可信 manifest_sha256。
- 用 `{"schema":"surface.recipe.v1","op":"check","manifest":"C:/SurfaceDemo/sample/package/manifest.json","manifest_sha256":"<sha256>"}` 在新目录核验。apply 使用相同清单与摘要，另填 source、expected_sha256、targets 和 fit。每个目标只填 object、slot、name、uv。fit 为 `{"agent_confirmed":true,"basis":"实际检查过的尺度、方向和部位对应依据"}`。输出新 batch 请求，按上文预演和执行，默认私有独立实例。不要假设插槽布局自动适配。
- 低频或风格化材质以 `material.blend` 中的单个原生材质为独立资产管理流程的候选输入。原模型的几何记录不能证明新对象已适配。高级续编优先通过配方重新取用再返修。保留来源、许可和外层回执。保存、复核、资产候选与正式入库各自分开，GitHub 发布另需授权。


## 遮罩局部加减与撤销

对确实需要修正的外部灰度 PNG，用 `surface strokes --request PATH --expected-sha256 SHA`。可用增减笔、羽化、禁改和撤销。源图为单通道 8 或 16 位，protect 与其同尺寸，非零像素优先锁定。纹理像素左下为 [0,0]，坐标向上为正。审看检查框则从左上起算。每笔只在同一像素记一次最大覆盖，笔与笔按顺序生效。用整数 amount 和像素半径，先核对当前分辨率。

```json
{"schema":"surface.strokes.v1","op":"paint","image":"coverage",
 "source":{"path":"C:/SurfaceDemo/sample/old.png","sha256":"<png_sha256>"},
 "protect":{"path":"C:/SurfaceDemo/sample/lock.png","sha256":"<guard_sha256>"},
 "strokes":[{"id":"rim","mode":"subtract","radius":5,"feather":2,"amount":40,"points":[[48,54],[64,56]]}],"undo":[]}
```

用 data.verify.path 作为 --request、data.verify.sha256 作为 --expected-sha256 直接复算，勿把文件引用当请求正文，按 receipt 和 ids 撤销指定笔。保留原始图和回执。初建时将 draft_images 合入 recipe.images。续编时先确认同一图像 ID 的全部消费者都要修改，再把返回的 change 放入 retouch，按同一批次流程预演、另存、冷开、对照。图像坐标不能替代真实表面定位，接缝两侧另拍近景。

重做用 data.replay 对应的原请求副本，从 undo 列表移去已确认要恢复的笔 ID，再以新请求执行。继续落笔可在副本的 strokes 末尾追加一个新 ID。用新图接替当前材质时要把 expected_sha256 设为当前图像的摘要，复核每个消费者。

按交付区域先留一份验收禁区图，再复制出覆盖边界更宽的绘制保护图。实际留量依分辨率和过滤确定。必要时用 strokes 的 add 在保护图边沿加笔，复查保护前后差异。最终 revision-check 仍使用原验收范围。源图改变却没有对应导出变化时检查目标槽实际占用的 UV 范围、遮罩叠加和饱和值，不要用笔迹记录替代结果。
