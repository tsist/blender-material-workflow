# 提取原生材质资产并验证独立重开

证据：在 Blender 5.3.0、blenderctl 0.64.0（4046c7a）上实测。只在隔离研究 CLI 把既有 Linux 文件保护接到 asset.prepare 和 project.verify，两条命令仍核验源 SHA，错误 SHA 不启动 Blender worker。没有运行发布事务。

## 执行

1. 对已有作者工程先用空外部清单核对材质依赖。以 R39 深箱作者工程为试件；同 R43 配方系列。唯一目标材质为 `Painted Steel Weathering Study`。
2. 用 `operation: extract` 指定 `type: Material`、准确名称和 `library: null`。只提取材质及节点、图像依赖。设置测试描述与标签，保持正式 Catalog 未分配。
3. 把作业候选复制到新目录，用同一 SHA 独立启动 `project verify`。比对材质节点与子节点树；逐图比对打包 SHA，另查所有已声明的外部路径。

```bash
blenderctl --jobs-dir "$isolated_jobs" asset prepare "$author" \
  --expected-sha256 "$author_sha" --manifest "$extract_manifest"
blenderctl --jobs-dir "$independent_jobs" project verify "$moved_candidate" \
  --expected-sha256 "$candidate_sha" --resources "$empty_json_array"
```

## 通过条件与结果

- 只有一个原生标记 Material；无工具箱 Object、Mesh、Camera 或 Light。材质节点图和一个子节点树与源一致。源 SHA 不变。
- 三张图像保留内嵌原字节，独立重开未读外部输入：局部修正遮罩、源箱边缘图、源箱遮蔽图；已验这三项，不扩张为所有依赖类型认证。旧路径元数据仍在，图像实际为 packed。
- Native `asset_id` 是 UUID，与程序材质 `mwp_id` 分开。移位冷开后 Fake User 为真，零用户也保留材质。没有浏览器缩略图、正式 Catalog 或独立接收件 Append 验收。

## 取用

把这个文件作为内部工作候选。独立标记、接收件实际使用、程序化再编辑和正式登记分开验收。即使接收件的 UV 层也叫 `UVMap`，已内嵌的边缘／遮蔽图仍是源形体数据；换形体按 [R43 的配方重跑](private-recipe-replay.md)。程序重新绑定不沿用已保留、重复或共享的同一 `mwp_id`。本轮不修改注册库或选择分发许可。

[作业与 SHA 回执](evidence/native-material-extract.json)

生产保护补充：[R45 主控验收窗口对照](linux-supervisor-acceptance.md)。冷开通过也不能替代主控最终成功回执。

[R50：用版本、用途与来源校验两类材质交接件](material-package-preflight.md)

## 接收工程：验身份，再验能否独立编辑

**证据：固定源码已核；接收工程未运行。** 原生资产的标记、Fake User、`asset_id` 和 `mwp_id` 是四项不同的状态。不要用资产徽标或画面一样来判定两份材质独立。

- [Blender 5.3 导入分派](https://github.com/blender/blender/blob/02f0899d78e374b63e7181d9061e1f7ab03419cc/source/blender/editors/asset/intern/asset_import.cc#L35-L100)：调用者和资产库都没指定模式时选 Append (Reuse Data)。两个 Append 模式都请求清除资产元数据；只有 Reuse 模式请求复用匹配的本地数据。
- [本地化与元数据](https://github.com/blender/blender/blob/02f0899d78e374b63e7181d9061e1f7ab03419cc/source/blender/blenkernel/intern/lib_id.cc#L224-L262)及[自定义属性复制](https://github.com/blender/blender/blob/02f0899d78e374b63e7181d9061e1f7ab03419cc/source/blender/blenkernel/intern/lib_id.cc#L1730-L1736)：资产元数据和 ID 自定义属性分开处理。Material [没有资产清除回调](https://github.com/blender/blender/blob/02f0899d78e374b63e7181d9061e1f7ab03419cc/source/blender/blenkernel/intern/material.cc#L270-L284)。因此，去掉标记不保证去掉两个自定义 ID；两份独立 datablock 仍可能有相同 ID。Fake User 同样单独查，它可能先被清除，再由[追加参数](https://github.com/blender/blender/blob/02f0899d78e374b63e7181d9061e1f7ab03419cc/source/blender/blenkernel/intern/blendfile_link_append.cc)重新设置。
- [插件更新入口](https://github.com/tsist/blender-material-workflow/blob/0f39fcf0c62ee71f8264e807b52d18722ed20388/procedural_core.py#L504-L528)会拒绝重复 `mwp_id`；Fake User、共享绑定和错槽另有分支。[CLI 校验](https://github.com/tsist/blenderctl/blob/225d8f602f1d750332abb7ff6e2671d4631207f1/tools/blenderctl/inspection.py#L547-L562)检查所有收录 datablock 上重复的 `asset_id`，不以资产标记为条件。

**执行门槛：** Linux CLI 真正支持从独立 .blend 引入 Material 后，用同一干净工程、两个兼容对象、两个明确槽位。正例强制选普通 Append 两次；另用新工程跑明确的 Reuse 控制。操作前后各记录数据归属和源 SHA。不要把源侧提取、对象 Link、占用本地材质槽当成接收端导入。

| 检查 | 判定 |
| --- | --- |
| 编辑隔离 | 分别查 Material、嵌套 Node Group 和 packed Image 的实际归属。改 A 的局部遮罩参数，B 和源保持原样；图像像素隔离另做一次编辑验证。 |
| 管理身份 | 对 A、B 各记资产标记、Fake User、`asset_id`、`mwp_id`。显示正常但两份 ID 重复时，不放行为可独立管理的材质，不在正式件自动改 ID。 |
| 冷重开 | 隔离源库后以新进程打开接收工程，再查绑定、依赖及上面两项。更换形体时走 R43，给每个实例新 `mwp_id` 并重生成边缘和遮蔽图。 |

旧技能里的 `asset find-assets` / `asset use-asset` 不在所核 [1.0.0 CLI 解析器](https://github.com/tsist/blenderctl/blob/225d8f602f1d750332abb7ff6e2671d4631207f1/tools/blenderctl/cli.py#L254-L265)或[请求注册表](https://github.com/tsist/blenderctl/blob/225d8f602f1d750332abb7ff6e2671d4631207f1/tools/blenderctl/protocol.py)中。没有接收端命令或截图，不能计作已验证导入。[源码核查与试件基准](evidence/native-material-recipient-contract.json)

## 区分普通 Append 和 Pack

**R55｜固定源码和上游测试勘核，未运行接收工程。** [Pack](https://github.com/blender/blender/commit/4e4976804e772ec697752fa2ecd2b84c66926c58) 把链接的数据块存进接收工程。源库移走后，它仍能显示，但保留链接关系。R44 打包的是图像文件内容；这里 Pack 打包的是链接数据块。两种打包解决的不是同一个问题。

- **正例：** 记录实际执行的普通 Append；验 Material 和所需独立 Node Group、Image 本地归属，且可独立编辑。用 R51 的 A 改、B 和源不变验证独立性，再冷开复查。不要只查 `is_editable`：[5.3 的定义](https://github.com/blender/blender/blob/02f0899d78e374b63e7181d9061e1f7ab03419cc/source/blender/makesdna/DNA_ID.h#L697-L711) 对处于可编辑资产库的某些链接类型也返回真。材质的内嵌根节点树随材质看归属，不当作独立组。
- **负例：** 当前入口以后若支持 Pack，在干净对照工程里检查 `is_linked_packed`、`library` 和具体编辑失败；移开源库重开后保持归档库归属。只核对源库缺失后能打开会误放行。[上游间接链接测试](https://github.com/blender/blender/blob/02f0899d78e374b63e7181d9061e1f7ab03419cc/tests/python/bl_blendfile_liblink.py#L645-L675) 对材质和图像均断言归档库归属及 `is_linked_packed`；[基础测试](https://github.com/blender/blender/blob/02f0899d78e374b63e7181d9061e1f7ab03419cc/tests/python/bl_blendfile_liblink.py#L594-L626) 在重开后复核归档归属。这些测试未在本项目运行。
- **记录规则：** [界面选择器](https://github.com/blender/blender/blob/02f0899d78e374b63e7181d9061e1f7ab03419cc/source/blender/makesrna/intern/rna_space.cc#L4084-L4105) 默认显示 Pack，禁用数据块打包的实验开关才显示 Reuse；[导入内核](https://github.com/blender/blender/blob/02f0899d78e374b63e7181d9061e1f7ab03419cc/source/blender/editors/asset/intern/asset_import.cc#L35-L96) 未收到明确方法时仍可能回退到 Reuse。回执记实际方法，不从菜单名或贴图打包状态倒推。研究不要求改偏好。

## 同名不代表同源：材质接收回执

[Adobe 的 Smart Material 文档](https://experienceleague.adobe.com/en/docs/substance-3d-painter/using/features/smart-materials-and-masks#adding-a-smart-material)说明，预设应用到层栈后无法从层栈追查原预设；[Painter 12.2.0 已知问题](https://experienceleague.adobe.com/en/docs/substance-3d-painter/using/release-notes/known-issues)另记录同名资源可能被更新器当成同一项。这两个现象用于设计反例，不代表本插件有相同缺陷。

在原有「同一来源追加两次」用例之外，增加「两个来源故意同名」：两个源配方有不同资产 ID 和摘要，两个接收实例也各有 ID。保存各自的来源 ID、版本、整包摘要；另存实际接收的材质身份与通道摘要。给 A 改显示名，再只改 A 的粗糙度；移开源库、另进程重开后验证 A 仍指向原配方，B 的来源与贴图不变。旧版本、同名误认、通道串改都要拒绝放行。形体更换仍走配方重绑，不复用源箱辅助图。

以下 `python3 -` 探针复验的是回执判定。两份配方和通道摘要来自合成数据，不是实际贴图；写入和读回 JSON 不等于 Blender 冷开。

```python
import copy, hashlib, json, tempfile
from pathlib import Path

def sha(data):
    return hashlib.sha256(data.encode()).hexdigest()

ids = ("recipient-a", "recipient-b")
sources = (("recipe-a", "1.0", sha("steel roughness .55")),
           ("recipe-b", "1.0", sha("steel roughness .71")))
baseline = {i: {"label": "Painted Steel", "origin": list(src),
                "rough": sha(r), "base": sha("blue"), "metal": sha("0")}
            for i, src, r in zip(ids, sources, (".55", ".71"))}

def valid(records):
    keyed = {r["id"]: r for r in records}
    if len(records) != 2 or set(keyed) != set(ids):
        return False
    for i in ids:
        for key in ("origin", "base", "metal"):
            if keyed[i][key] != baseline[i][key]:
                return False
    return (keyed[ids[0]]["rough"] == sha(".34")
            and keyed[ids[1]]["rough"] == baseline[ids[1]]["rough"])

good = [dict(r, id=i) for i, r in baseline.items()]
good[0].update(label="Painted Steel Work Copy", rough=sha(".34"))
bad_cases = [
    (0, "origin", list(sources[1])),                 # same-label wrong source
    (0, "origin", list(sources[0][:1] + ("0.9",) + sources[0][2:])),
    (1, "rough", sha(".34")),                        # shared edit
    (0, "base", sha("red")),                         # channel spill
    (1, "id", ids[0]),                               # duplicated recipient
]
with tempfile.TemporaryDirectory() as d:
    receipt = Path(d) / "receipt.json"
    for index, case in enumerate([None, *bad_cases]):
        candidate = copy.deepcopy(good)
        if case:
            n, key, value = case
            candidate[n][key] = value
        receipt.write_text(json.dumps(candidate), encoding="utf-8")
        assert valid(json.loads(receipt.read_text(encoding="utf-8"))) == (index == 0)
print("PASS 1 positive / 5 planted negatives")
```

Linux 本地结果：1 个正例通过，5 个注入反例全部检出。原生接收、编辑隔离和冷开留待受管入口。

## 原位编辑：换绑不是隔离通过

**证据：Blender 5.3 固定源码与合成回执，未运行原生接收。** [材质复制](https://github.com/blender/blender/blob/02f0899d78e374b63e7181d9061e1f7ab03419cc/source/blender/blenkernel/intern/material.cc#L98-L125)按嵌入数据处理根节点树；[节点复制](https://github.com/blender/blender/blob/02f0899d78e374b63e7181d9061e1f7ab03419cc/source/blender/blenkernel/intern/node.cc#L4327-L4414)复制节点、插口和属性，引用 ID 与类型回调另行处理；[图像纹理节点](https://github.com/blender/blender/blob/02f0899d78e374b63e7181d9061e1f7ab03419cc/source/blender/nodes/shader/nodes/node_shader_tex_image.cc#L31-L50)分别读取 Image ID 和节点自身存储。根 Material 分开不能证明嵌套组或绘制图可独立修改；这些源码也不能代替 Append 实测。

取得受管 Linux 接收入口后，先记录 A、B 的实际槽位、来源和图像绑定。分别验证 A 的根插口、实际嵌套组和实际遮罩图：图像试验在原绑定内改一个非对称像素，不新建图像替换。每步核对 B、源文件和非目标通道，然后移开源库冷开。会话内才比对对象指针；跨进程比对象与槽位、稳定回执 ID 和依赖摘要。packed 图像的遗留路径文字相同不算碰撞，查绑定、实际内嵌数据和改动；外部图像另查解析后的底层文件，两个 Image ID 仍可能写同一文件。仅对承诺独立编辑的依赖设门槛。

将下面代码交给 `node`（例如 `node <<'JS'` 后粘贴代码并以一行 `JS` 结束）。输入是合成状态，不是 Blender 采集数据。正例应通过，并检出组值串改、像素串改、图像换绑、存储别名、冷开丢失和源被修改六类假通过。探针只验回执逻辑。

```javascript
const phases=["BASE","ROOT","GROUP","IMAGE","COLD"];
const base={root:10,group:20,px:[1,2,3,4],other:"unchanged"};
const same=(a,b)=>JSON.stringify(a)===JSON.stringify(b);
const good=phases.map((phase,i)=>({
  phase, a:{...JSON.parse(JSON.stringify(base)),root:i>=1?11:10,
    group:i>=2?21:20,px:i>=3?[1,9,3,4]:[1,2,3,4]},
  b:JSON.parse(JSON.stringify(base)), source:"source.sha",
  aImage:i<4?"id-a":"fresh-session-a",
  aReceipt:"A/slot-1/source-v1", bReceipt:"B/slot-1/source-v1",
  aStore:"packed-A",bStore:"packed-B"
}));
function accept(trace){
  return trace.length===phases.length && trace.every((r,i)=>{
    const g=good[i];
    return r.phase===g.phase && same(r.a,g.a) && same(r.b,base)
      && r.source===g.source && r.aReceipt===g.aReceipt
      && r.bReceipt===g.bReceipt && r.aStore!==r.bStore
      && (i>=4 || r.aImage===trace[0].aImage);
  });
}
const faults=[
  t=>t[2].b.group=21,
  t=>t[3].b.px[1]=9,
  t=>t[3].aImage="replacement",
  t=>t[3].aStore=t[3].bStore,
  t=>t[4].a.px[1]=2,
  t=>t[3].source="mutated.sha"
];
if(!accept(good)) throw Error("positive rejected");
for(const inject of faults){
  const trace=JSON.parse(JSON.stringify(good)); inject(trace);
  if(accept(trace)) throw Error("negative escaped");
}
console.log("PASS 1 positive / 6 planted negatives");
```

## 同工程双槽的程序参数隔离

2026-12-07，在云端 Linux 用 R41 的双槽工具箱副本（SHA-256 `6407253d0d598e404ae53ce4b57474c1fa6260724365f8d19722ab89843419cf`）、R11 小样配方与兼容补丁。Blender 5.3.0 `02f0899d78e3`，blenderctl 0.64.0 `4046c7a8`，材质 PR #3 `0f39fcf0`。仅在隔离工具副本复跑。

1. 在同一份 CarryToolbox 各用一个稳定的材质 ID：槽 0 为 `IsolationA`，槽 1 为 `IsolationB`。只用两层：底材 Roughness 0.34；抛光层 0.15，以单一常量遮罩混合。A、B 遮罩分别 0.2 和 0.6。用 `material procedural-run` 逐层生成，第二次以前一作业的作者件作输入。
2. 再对 A 槽运行同 ID 配方，只把遮罩 0.2 改成 0.9。改前与改后的作者件分别复制到新目录，用 `project verify` 独立冷开，检查 B 材质和实际引用的节点组记录逐字段相同。A 使用同一受管 ID，但生成并换绑新数据块，**不是原位修改同一 Blender Material**。
3. 对改前／改后的 A、B 分别运行 `material procedural-export`：128²、16-bit PNG、0 px 扩边、4 samples。核对 PNG 真文件 SHA，再以 `ffmpeg -v error -i <map.png> -f rawvideo -pix_fmt rgb48le -` 独立解码并逐像素比对。粗糙度是线性值，不能从预览亮度推算。

| 检查 | 新作业 | 结果 |
| --- | --- | --- |
| 只改 A | `cce3b5f167e442b6b100652509dd1140` | A 的有效区域 Roughness 0.302 → 0.169，共 5,212 个像素变化；另 7 张 PNG 像素一致 |
| B 的独立对照 | 改前 `b6fd8eec8abc40fdaee22af5a1fdb750`；改后 `dce6dae7e2a34601b8dd9a2e32d41660` | B 的节点组和材质记录一致，8 张 PNG 解码数据逐字节一致；其中 3,749 个有效粗糙度像素仍为 0.226 |
| 改前与改后冷开 | `67adbac0219844f3acf717409da33cbd`；`b3878fb904984d4c93c4f3d8b1034563` | 两份作者件独立进程打开通过，无外部路径 |
| 在槽 A 请求 B 的 ID | `6acd80ace65a4f0b9da37d24fe445fde` | `CONFLICT`（Material binding was changed），无正式候选，输入未改 |

B 两份 Roughness PNG 文件 SHA 均为 `a80b510d28eb5a72e00fd661acdf334a95b8e9e34eba375b720aa661cf16ba50`。这项覆盖同一接收工程程序配方的通道隔离；Height EXR、原生画笔、真实素材库 Append 和共享图像原位编辑不在本轮结论内。

下一条单测要区分两种接收方式：[File Append 默认不复用](https://github.com/blender/blender/blob/02f0899d78e374b63e7181d9061e1f7ab03419cc/source/blender/windowmanager/intern/wm_files_link.cc#L428-L435)，[Asset Browser 的复用选项](https://github.com/blender/blender/blob/02f0899d78e374b63e7181d9061e1f7ab03419cc/source/blender/editors/asset/intern/asset_import.cc#L76-L101)额外设置复用标志。但[一次导入共用的源依赖按同一 ID 登记](https://github.com/blender/blender/blob/02f0899d78e374b63e7181d9061e1f7ab03419cc/source/blender/blenkernel/intern/blendfile_link_append.cc#L1174-L1190)，所以关掉复用也不能代替图像独立性验证。用两次不复用追加和一次两根材质共享原始遮罩的追加分别作对照，到实际支持该动作的受管入口再跑。

## 同路径发布新版本：接收回执核对到活跃遮罩

**证据：Blender 5.3 固定源码与合成回执，不是原生 Append 实测。** [弱引用查找](https://github.com/blender/blender/blob/02f0899d78e374b63e7181d9061e1f7ab03419cc/source/blender/blenkernel/intern/blendfile_link_append.cc#L1317-L1329)按源库路径和 ID 名称匹配，不比对版本或文件哈希。[依赖检查](https://github.com/blender/blender/blob/02f0899d78e374b63e7181d9061e1f7ab03419cc/source/blender/blenkernel/intern/blendfile_link_append.cc#L1377-L1415)会向上撤销不满足依赖条件的复用候选；[最终分支](https://github.com/blender/blender/blob/02f0899d78e374b63e7181d9061e1f7ab03419cc/source/blender/blenkernel/intern/blendfile_link_append.cc#L1428-L1437)仍可能选已匹配的本地 ID。由此把「打开的是新版源库」和「新槽实际接入的是新版图像」作为两个独立检查。

**来源回执在每次导入时取。** Blender 5.3 的[固定回归用例](https://github.com/blender/blender/blob/02f0899d78e374b63e7181d9061e1f7ab03419cc/tests/python/bl_blendfile_liblink.py#L437-L483)对同一 Object 做普通追加 → 复用追加 → 普通追加，Mesh 数为 1 → 1 → 2；最后一步将源路径／ID 的弱引用留在新 Mesh，先前 Mesh 的弱引用被清除。两份数据都可本地编辑，旧弱引用消失不等于旧数据没导入。接收时逐笔记录真实源 SHA、源资产 ID 和实际接入的目标；后续依靠这些回执、绑定及像素来判定，不要求冷重开时旧副本仍带同一弱引用。上游案例覆盖 Mesh，不替代 Material、嵌套组或 Image 的原生测试；2026-12-09 核读，未执行。

用原创小样制作 v1/v2：Material、节点组、packed 遮罩名称全部相同，v2 只改一个非对称遮罩像素，分别固定两版源库 SHA 和解码基准。隔离接收工程先追加 v1 到旧槽，再把临时发布路径指向 v2，并将 v2 追加到新槽。分别运行两组（关闭复用／开启复用），每组从同一个仅有 v1 的冷开接收件起步。检查实际打开的 SHA；按新槽 → 根节点 → 嵌套组 → 遮罩输入取解码像素；移动发布库后冷开再检查。新槽要看到 v2，旧槽仍要看到 v1，源文件保持不变。对生产分发优先采用不可变的版本路径；开启复用时同样验活跃绑定，不把路径、材质名或自定义版本标签当作验收凭证。

以下探针交给 Node.js，核对回执判定。合成的 A/B/C 代表不同源库摘要；真实采集使用 SHA-256 和按绑定读取的贴图数据。结果：1 个正例通过，6 个注入反例全部检出。受管原生接收入口可用后补真实热态、冷开和像素证据。

```javascript
const expected={asset:"PaintedSteel",version:"v2",file:"B",image:[4,23,11,8]};
const before=[4,7,11,8];
const good={request:{asset:"PaintedSteel",version:"v2",file:"B"},
  opened:"B", hot:[...expected.image], cold:[...expected.image],
  previous:[...before], sourceAfter:"B"};
const same=(a,b)=>JSON.stringify(a)===JSON.stringify(b);
function accept(r){
  const {image,...identity}=expected;
  return same(r.request,identity) && r.opened===expected.file &&
    same(r.hot,image) && same(r.cold,image) &&
    same(r.previous,before) && r.sourceAfter===expected.file;
}
const probes={
  staleOpen:r=>{r.opened="A";},
  reusedDependency:r=>{r.hot=[...before]; r.cold=[...before];},
  silentRefreshOfPrevious:r=>{r.previous=[...expected.image];},
  metadataOnly:r=>{r.request.version="v1";},
  warmOnly:r=>{r.cold=[...before];},
  changedSource:r=>{r.sourceAfter="C";}
};
if(!accept(good)) throw Error("positive rejected");
for(const [name,inject] of Object.entries(probes)){
  const trace=JSON.parse(JSON.stringify(good)); inject(trace);
  if(accept(trace)) throw Error(name);
}
console.log("PASS 1 positive / 6 planted negatives");
```

## Linux 接收入口审计：区分取出资产、重建配方和原生追加

**2026-12-07，Linux 宿主实测 CLI 契约。** 固定 [blenderctl 0.64.0 / 4046c7a8](https://github.com/tsist/blenderctl/tree/4046c7a8677514e45b2490a12133b9e587ec279f)，隔离源码快照、配置和作业目录。使用裸 CLI 检查，不修改插件或生产安装。

| 检查 | 实测结果 | 可以证明什么 |
| --- | --- | --- |
| `asset --help`；再请求 `use-asset`、`find-assets`、`place-collection` 的帮助 | 仅列 `preview/plan/prepare/index`；这三个历史文档动作全部返回 `INVALID_REQUEST`，无作业 | 不能把历史的素材库取用命令当成该构建已经提供的入口 |
| `project link prepare`，manifest 仅选 `Material` | `$/selections/0/type: invalid enum`，无作业、无候选 | 本动作连材质根都不接收；[固定 Schema](https://github.com/tsist/blenderctl/blob/4046c7a8677514e45b2490a12133b9e587ec279f/docs/cli/schemas/link-manifest.schema.json)仅允许 Object / Collection |
| 将上例唯一选择类型改为 `Object`，其余输入保持一致，显式指定 Linux Blender | 通过类型校验，宿主返回 `UNSUPPORTED: Transactions currently require Windows`（作业 `2afc92824504450e81531bbe70ee84e4`，无 `.blend`） | `Object` 是类型对照，不是成功导入；这条 Linux 路不能作为包裹材质绕行的证据 |
| `material describe --operation template-save --schema` | 有 `material.template-save`，说明输出受管配方与独立绑定 | 是配方交接合同，不是把原始 Material、节点树、图像依赖追加到另一份工程 |

复测顺序：运行 `blenderctl --version` 与 `blenderctl asset --help`，再跑子动作 `--help`；只有命令和 Schema 都能读到时才准备真实工程。上表 Link 对照用同一份无资产测试清单：`version: 1.0`（字符串）、`adapter: LIBRARY_OVERRIDE_5_2_V1`、`context` 为 `Scene/ViewLayer`、`library` 为不存在的绝对路径及 64 位零校验串、`placement: ATTACH`、`selections` 为单个 `{type, name: ResearchProbe}`。负例先验类型，不需要真实内容。正式接收测试必须同时满足：可指定冻结源库 SHA、接收工程 SHA、材质 ID 与目标槽；保留原生依赖和接收回执；副本冷开；改 A 的实际图像或嵌套组不影响 B。不用已经跑通的提取或配方重建替代这项验收。

## 双形体配方重建：搬工程时一起搬 9 张贴图

**2026-12-07，Blender 原生 Linux 实测。** Blender 5.3.0 `02f0899d78e3`、CLI 0.64.0 `4046c7a8`、材质 PR #3 `0f39fcf0`。仅使用已核验的 R11 隔离兼容补丁；冷开验证复用此前仅接到 `project.verify` 的 Linux 文件保护，运行后恢复该编辑。两份原工程校验值未变。

1. 从 R11 的原生 Cube（SHA-256 `54aaeece9f3bbf760c27c8510b087151caa61abd1f26c7789b74ae6bc9e2aeb5`）和 R41 的 CarryToolbox 白模（`537214fbf4c462c2dc3e20f0eac16c94307eef46afed929cd36818319d8efaa5`）各起一个作业目录。将 R11 `manifest-w0.json` 的 Grip 常量改为 0.63。两份输入 JSON 仅改目标对象、接收材质 ID 与显示名；保留相同遮罩、层、槽 0 和 UVMap。用 `material procedural-run --expected-sha256 … --manifest … --resources … --export …`，空资源清单，烘焙 64²、16-bit，作业内从磁盘贴图重建。作者作业 `4a8c171cb50b46e8aedca7fc54ad7352`，接收作业 `72acea18822d416f853374a0a3a01c40`。
2. 粗糙度按线性计算：0.34 × 0.37 + 0.15 × 0.63 = **0.2203**。用 FFmpeg 以 `rgb48le` 独立解码，方块 3,743 个有效像素与工具箱 4,096 个有效像素均为 16-bit 值 **14,437**。UV 覆盖不同，所以不能要求两张图整文件哈希相同；验通道值、覆盖范围和源未改。
3. 单独复制接收端 `reconstructed.blend` 到新目录（SHA-256 `fce445807f1f66368488b5fbd56ed18573df46d4810e69148e1d749a9bccdb06`），临时移开作者工程和两端原作业目录。只带 `.blend` 时，`project verify` 仍报工程能打开，但列出 **9 条未声明的贴图路径**（`34696f5bf04e4f7184fbd1510b63c645`）。这次不能判为交付通过。
4. 在接收目录保持相对路径 `baked/bake-…/`，复制全部 9 张贴图；逐张比对新文件 SHA 与原烘焙回执，在 `--resources` 清单声明接收目录中的绝对路径和实际 SHA。再开独立 Blender 进程：**打开通过、9 条已声明贴图、0 条未声明路径**（`012bd0226cfc41a59a52bb2279d7901b`）。保留同一清单但拿掉 Roughness，文件保护报 `NOT_FOUND`，不发通过回执（`31b3cc1345bf4b14aa14aa7b5412b078`）。恢复贴图。

**可交付边界：** 这是同配方在另一形体上重建、烘焙通道数值一致、以及包内贴图路径的独立冷开。它不证明 2K 视觉质量、换光表现、原生追加、原位画笔或第二目录终端渲染。交接时分别保留 `author.blend`（可编辑层）与 `reconstructed.blend` 加烘焙目录（纯贴图复现），不要用「能打开」替代缺图检测。

## 2K 空间粗糙度：同机位柔光与掠射光对照

**2026-12-07，Blender 原生 Linux 实测。** 沿用上节隔离构建与两个同 SHA 的输入。遮罩改为物体局部坐标 Noise（scale 4.5、detail 2、seed 19、坐标比例 `[1, 1, 0.4]`），再用 Smoothstep 把 0.25–0.75 映射到 0–1；只驱动粗糙度 0.34 到 0.15 的混合。空间遮罩随物体坐标采样，两个形体应比较变化范围和光下的表现，不要求两张 UV 图像完全相同。

- 用低分辨率 256² 烘焙先验流程，再为方块和工具箱各烘焙 2048²、16-bit（Height 为 EXR）、0 px 扩边、4 samples，共 9 张输出；各自用磁盘贴图重建并重开。2K 方块作业 `d381a6baeeae4562b72491df6ed70108`，工具箱 `9ae8b3fa96c44d4882f9d10b73d2fd2c`。方块 1,575,936 个有效粗糙度像素，范围 **0.150–0.340**；工具箱 1,661,887 个，范围 **0.161–0.313**。
- 预览固定同一方位 45°、仰角 20°，柔光与掠射光各拍作者材质和重建材质。用 256² PNG、Cycles CPU、32 samples 比。比较全图 RGB 三通道平均绝对差（0–255），另数任一 RGB 通道相差 ≥16 的像素；95% 分位四对在这个全图口径下均为 0，所以须并列检查尾部，不能只看均值或分位数。

| 形体 | 柔光作者→重建 | 掠射作者→重建 | 柔光→掠射，作者／重建平均差 |
| --- | ---: | ---: | ---: |
| 方块 | 0.0185；0 像素 ≥16 | 0.0150；2 像素 ≥16 | 37.5033 / 37.5108 |
| 工具箱 | 0.1029；66 像素 ≥16 | 0.0521；12 像素 ≥16 | 38.6354 / 38.6062 |

看图：方块顶面粗糙度斑驳、工具箱盖面和把手高光在换光后保留同样的主要走向；柔光工具箱残差最大，全图均值低不能替代局部检查。下一次对该对照在把手、接缝与 UV 岛边做局部差图和有归属保护的扩边比较。这个测试通过的是一套粗糙度遮罩在两形体与两套灯光中的重建对照；它不验证完整喷漆层、光照响应的其他通道、正式成品外观或原生追加与画笔。

## 工具箱 2K：把 EXTEND 从 0 改成 8 px

**2026-12-07，原生 Linux 对照。** 用上节同一工具箱白模 SHA、空间粗糙度配方、Blender 5.3.0/CLI 0.64.0 与相同 Cycles CPU 灯光和机位。烘焙 2048²、4 samples，预览 256²、32 samples；只改导出配置的 `margin` 从 0 到 8。固定插件的[烘焙源码](https://github.com/tsist/blender-material-workflow/blob/0f39fcf0c62ee71f8264e807b52d18722ed20388/procedural_bake.py#L690-L695)将模式设为 `EXTEND`；受管请求没有 `margin_type` 选项。0 px 重跑作业 `e073da6743c841fcaf370200b6d91c8c`，8 px 作业 `b3a0572538ec4fe9ac397ab264627beb`。

| 区域 / 灯光 | 0 px | 8 px |
| --- | ---: | ---: |
| 柔光全图，任一 RGB 通道差 ≥16 的像素 | 66 | 1 |
| 柔光把手区域，同门槛（手动画面区域 3,823 px） | 29 | 1 |
| 柔光接缝区域，同门槛（手动画面区域 3,038 px） | 4 | 0 |
| 掠射全图，同门槛 | 12 | 0 |
| 柔光全图 RGB 平均绝对差 / 255 | 0.10292 | 0.00196 |
| 掠射全图 RGB 平均绝对差 / 255 | 0.05212 | 0.00117 |

两组作者渲染的解码 RGB 在同灯光下逐像素一致。8 px 后只剩把手区域 `(x=114, y=111)` 一处超过阈值，最大通道差 17，坐标从左上角零起。16-bit Roughness 用 FFmpeg 解码：0 px 的 **1,661,887** 个非零原覆盖像素逐值不变、无丢失，8 px 新增 **645,736** 个非零像素。该数是单张线性 Roughness 的既有覆盖与新增对照，不是对全部纹理的通用 UV 岛判定。

**判断：** 8 px 外扩在这份单工具箱样件中消除了绝大多数重建残差，并保留了原有粗糙度值。9 张文件的编码 SHA 都变了，不能把改善独归于 Roughness，屏幕差像素也没有反查到确切 UV texel。此处只验证同样件、同镜头；不把 8 px 推作其他 UV 密度的默认值。下一关用两种相邻表面分别标记，检验 8 px 是否跨岛串色，再在可用的受管重建入口只替换一张 Roughness 精确复核。

## 相邻材质槽：8 px 可以盖住另一槽的有效区域

**2026-12-07，原生烘焙 + 独立像素合并探针。** 沿用 R41 双槽工具箱候选 SHA-256 `6407253d0d598e404ae53ce4b57474c1fa6260724365f8d19722ab89843419cf` 和上节隔离构建。槽 0（A）用红色与恒定 Roughness 0.8；槽 1（B）用蓝色与恒定 Roughness 0.2。用 `material procedural-run` 分别换绑，保留两套面归属；从同一已校验作者件 `ddfca2be854a84d14bd28b293cf3a25de99a4137177bbfa358bdaccf0a2e79ab` 用 `material procedural-export` 单槽单次烘焙，分 256² 和 2048²，各跑 `EXTEND` 0/8 px、4 samples、16-bit。固定 Context Scene/ViewLayer/frame 1、CarryToolbox、UVMap；只改槽位或扩边/分辨率，起始工程不改。逐作业确认 `source.material_slots` 只有指定槽。

用 FFmpeg 解码粗糙度为 `rgb48le`。本探针两个常量都非零，故可用单槽 0 px 图的非零集合确认该槽的**烘焙输出占位**；一般材质不可用“非零”代替面归属遮罩。令 `A0`/`B0` 为两个 0 px 占位、`A8`/`B8` 为两个 8 px 占位。把 `(A8 - A0) ∩ B0` 计为 A 扩边进到 B 的原有效像素，反向同理。原有两槽共同占位单列为冲突，不按覆盖次序分配。

| 分辨率 | 0 px 共同占位 | A 扩边进入 B | B 扩边进入 A | 两槽各自原有效值变动 |
| --- | ---: | ---: | ---: | ---: |
| 256² | 207 | 3,544 | 3,687 | 0 |
| 2048² | 1,433 | 11,424 | 6,934 | 0 |

2K A0/A8 作业 `4c5eddb81891435589176fe6cb5b52af` / `e8e176c232f740a79d65a3db2ee9f67f`；B0/B8 `a97874742c864151bf76123b44b024c9` / `4bef68afa15f43b5a19607adf3db30b2`。用原生烘焙输出做像素合并对照：后写覆盖会把上述数量的对方独占有效像素变成自己的粗糙度；先固定原有效归属则两边独占像素都无误改，共享占位仍必须单独解决。0 px 的共同占位是位图证据，不等价于 UV 几何重叠。

**用法：** 同一张图集不能盲叠各槽扩边图。保留各槽独立贴图，或在图集合并前冻结每个 texel 的面/材质归属：原有效区优先、有争抢的像素单列、填充仅进入可归属的空白区域，再验 mip 缩小。此处没有对合并图做正式渲染；它证明的是已有真实烘焙图的覆盖风险，不推断独立贴图会在渲染时串色。

## 2K 归属锁定通过后，仍需复查 mip

**2026-12-07，原生输出 + 离线降采样。** 从同一 R41 候选复跑四张 Roughness：A0 `811e5254ed474d0faf739e2f39955e4a`、B0 `f075ff52ac694008a01ddd1f77a43137`、A8 `3e73244d79b04ccea199d9276dba0f91`、B8 `70af780e216f466cb909693f6f3973d2`。通过作业校验值核对贴图，再解码 16-bit 线性值；两个已知常量分别为 0.8 和 0.2。

1. `B_last`：直接用 B 的有值图区覆盖 A。 `owner_core_first`：先存 A/B 各自独占有效区；两者零扩边都占的 1,433 个像素标作不明确；只有剩余空白可用单一扩边候选填，双扩边争抢处留空。对照组保留每槽自己的贴图。
2. 对齐原图坐标，用边长 `2^LOD` 的正方形格取有效 texel 的线性均值，不把未知空位当黑色。只评分含一槽原有效像素、无争议像素的块，两槽同时占的块分开报告。线性绝对偏差大于 0.02 记为一项。此为离线检查口径，不代表 GPU、引擎滤波或无效值在着色器中的实际行为。

| LOD | 可判定仅一槽的块 | B 后写的偏差块 | 原归属优先的偏差块 | 独立贴图的偏差块 |
| --- | ---: | ---: | ---: | ---: |
| 0 | 1,660,454 | 6,934 | 0 | 0 |
| 1 | 425,397 | 1,718 | 0 | 0 |
| 3 | 30,608 | 121 | 0 | 0 |
| 4 | 8,737 | 34 | 1 | 0 |
| 5 | 2,913 | 7 | 0 | 0 |
| 6 | 910 | 124 | 118 | 0 |
| 7 | 166 | 20 | 19 | 0 |

LOD4 的异常在 LOD5 又低于阈值，说明**不能只挑一档或假定偏差随 LOD 单调变化**。到 LOD6，还有 47 个无争议块实际含两槽原有效像素，另 39 个块含原始争议 texel，未混入表中。保留原始归属只解决全分辨率的覆盖冲突。将要在远景使用而两种表面不能互染时，优先独立贴图；必须共享图集就用实际目标采样器按预期足迹验边界，必要时改变岛间距、LOD 合同或分配方式。该样件的单槽独立贴图结果是常量粗糙度对照，不作为其他 PBR 通道验收。

### 16 位容器、有效码值与颜色解释分开验

证据：归档中原生烘焙 PNG 的字节与像素实测；颜色解释对照是数学计算和固定源码核对，未在 Blender 中重建错误声明。

1. 先对照归档回执查文件 SHA。读 [PNG IHDR](https://www.w3.org/TR/png-3/#11IHDR)，再按存储样本整数解码；不要把 FFmpeg 强制输出 `rgb48le` 当成原文件位深。数据贴图另核项目对该通道声明的色彩空间。
2. 对已知覆盖的像素查 `value % 257`，因为 8 位码值整数扩到 16 位等于乘 257。双槽 2K 四张 Roughness 原图均是 16 位 RGBA；与回执 SHA 一致，槽 0 非零样本全是 52428，槽 1 全是 13107。0.8、0.2 恰好等于 204、51 乘 257，适合查槽位身份，不能发现 8 位扩宽。
3. 用 R41 的 256² 实际 Roughness 做精度对照（原文件 SHA-256 `6eee95eae117e65466ba1f70cb00d02d2c1c7889473aa95008547a4d99ea9aba`）。直接校验 PNG 块 CRC、解压 IDAT 并反滤波，与独立解码的整数统计一致：13,922 个非零样本、3,845 种码值、13,894 个不落在 257 的格点上；人工先降 8 位再乘回去，只剩 111 种码值，离格数为 0。该结果排除了这张原图是精确 8 位扩宽；不是对整个管线有效位深的证明，也没有测到 2K 空间变化样件。
4. 原始 PNG 的色彩块不等于 Blender 的使用方式：双槽 Roughness 四张都带 `sRGB`、`gAMA` 与 `cHRM`；[固定重建源码](https://github.com/tsist/blender-material-workflow/blob/0f39fcf0c62ee71f8264e807b52d18722ed20388/procedural_bake.py#L865-L890)使用回执的 `color_space` 设置 Image。Roughness 应按数值数据读取；同一文件如果被当作 sRGB 解码，0.2/0.8 将变成约 0.0331/0.6038，SHA 却不会变。交接同时核查通道声明与实际 Image 绑定；下一次原生重建负例用同一 PNG，仅切换该通道声明，在固定机位检查受管验证能否拦截，再测实际着色结果。

#### 接收方须持有独立的材质回执

[已测构建的受管导出](https://github.com/tsist/blenderctl/blob/4046c7a8677514e45b2490a12133b9e587ec279f/tools/blenderctl/material_procedural.py#L316-L352)在一次作业内先烘焙，再把刚生成的报告交给重建函数；[较新共享入口](https://github.com/tsist/blenderctl/blob/c4c9ed143dc51c1503b6af74ff9e98a6e6c95c17/tools/blenderctl/material_procedural.py#L324-L364)同样如此。两条路径都不是把外部烘焙报告直接当作输入的接收命令。其重开检查证明图像来自本次磁盘贴图，不能用来宣称外部改错颜色的报告已被实测拒收。

拿 R41 的真实归档分开核对两层：先验内容与报告一致，再用接收方已钉的原始作业 ID、逐通道 SHA、用途和尺寸核对。首份作业实际有九张图（八张 PNG、一张 Height EXR），另两份作业各只有 Roughness 文件可供回读。11 张均与各自报告相符；Height 从 EXR 的 `dataWindow` 与 `displayWindow` 直接核对 256×256，未用 FFprobe 的管道探测结果代替。

在报告副本上执行六组负例，文件原件未改：Roughness 声明成 sRGB、Base Color 声明成 Non-Color、通道字段换成 Metallic、报告宽度改 128、文件字节改变、用同对象的另一份真实作业贴图连同其 SHA 整项替换。前五种分别被角色、通道名、尺寸或 SHA 检查拒收。最后一种的文件 SHA、用途和尺寸全与替换后的报告一致，只有接收方独立钉住的原始作业与图像 SHA 才能拒收。保留原始回执作为对照；供重建的副本可以改相对位置，不能连同来源身份一起换掉。此轮为归档真文件与离线检查实测，未在 Blender 运行这些改动报告。

### Height 和 Normal 同包，只让一条路径驱动凹凸

Blender 5.3.0 `02f0899d78e3`、blenderctl 0.64.0 `4046c7a` 与材质 PR #3 `0f39fcf` 的隔离 Linux 原生实测。从同一 R41 工具箱作者副本（SHA-256 `1f8d3a024c53a81c23da3375fff22308fd2c86fd1209f57583fdb6e77d1e711b`）选槽 1，256²、16 位 PNG、Height 为 32 位 EXR、0 px 边距、8 样本。只换 `channels` 参数，其余固定；八项共用基础通道由导出合同补齐。

| 请求 | 作业 | 重开后检查点的图像数据块 |
| --- | --- | --- |
| Height | `672386db790a4fbda06773bc32744a52` | 有 Height、无 Normal |
| Normal | `85fc4aa3e8bd48998b4c0f5d94373559` | 有 Normal、无 Height |
| Normal + Height | `f208647be8e740578349905e313e0d87` | 两张均在磁盘；重建件只保留 Normal |

两份 Normal PNG 同 SHA；两份 Height EXR 同 SHA，最低 −0.053、最高 0，仍以零为基线，有符号值未裁掉。Normal＋Height 和仅 Normal 两个重建件的 192² 柔光预览逐 RGB 像素完全一致。仅 Height 与仅 Normal 相比，358 个像素的最大通道差为 1/255，其余一致。两种重建都不是作者原图的逐像素替代：作者对 Normal＋Height 重建有 77 像素至少一个通道差 ≥16/255。均已按作业内的独立 Blender 进程保存、重开并解码预览，源 SHA 不变；不把单机位、柔光、弱凹凸样件当全场景等价。

[固定重建代码](https://github.com/tsist/blender-material-workflow/blob/0f39fcf0c62ee71f8264e807b52d18722ed20388/procedural_bake.py#L893-L923)在 Normal 已含最终 Height 凹凸时，把 Height 留作辅助贴图；只有不含 Normal 时才向 Bump 接入 Height。验收时把「文件都齐」和「有几条信号驱动材质法线」分开查。自制强对照下一步用有方向的沟槽和掠射光，把凹凸对反射的影响放大，再查只接 Normal 与重复叠加的差别。

### 放大工具箱起伏，再用掠射光核对重建

**证据：三次原生 Blender 冷重开和同机位像素对照，另有独立的离线法线负例。** 同版 Linux 运行时与 CLI，从 R41 双槽固定候选（SHA-256 `6407253d0d598e404ae53ce4b57474c1fa6260724365f8d19722ab89843419cf`）重放槽 1 的同一分层配方，将 Bump Distance 从弱样的 0.001 调到压力测试的 0.025。高度信号没有随之放大：两次高度文件都与弱样的原始 EXR 字节一致。**交接 Height 时还要交 Distance、Strength、Invert；只留 EXR 不足以重现表面响应。** 三路均 256²、0 px、8 样本、16 位 PNG／32 位 Height EXR；同机位 192² 柔光和掠射光各一张。与旧的柔光弱样相比，本轮不把距离改大当作艺术定稿。

| 导出通道 | 原生作业 ID | 保存、独立重开与源文件保护 |
| --- | --- | --- |
| Height | `9d5a6ac005bb4e88b077b4678fbeb87c` | 通过 |
| Normal | `fe9936d3fbb24f73b6f82aef1548fdf6` | 通过 |
| Normal＋Height | `37f72b5ba0764de8af30dd58e9e9384c` | 通过 |

两组灯光里，三次作者图各自逐像素相同；双图重建与只接 Normal 也分别逐 RGB 像素相同。仅 Height 与双图重建相差 ≥4/255 的像素，柔光 9、掠射 20，最大单通道差分别 6/255、12/255。双图重建相对作者仍有 74（柔光）和 65（掠射）个像素差 ≥16/255；差异不能全归因于法线。重建 Normal PNG SHA-256 `8ecb3be1bec768e6e3136257332368537bcdeaf6b6d02b8432be5b13baa7c28e`，两路一致。

**区分绿通道翻转与镜像切线错误。** 用同一实烘 Normal PNG，按 [glTF 的线性切线法线约定](https://registry.khronos.org/glTF/specs/2.0/glTF-2.0.html#material-normaltexture) 解码，以 `max(dot(n,L),0)` 离线模拟法线响应。选沿 +V、仰角 5° 的方向光，反转 G 后压力样 65,536 个图集像素里有 942 个相差 >0.02，弱样只有 11 个；正对法线的平光两组均为 0 个。PNG alpha 全不透明，数字按全图集计，不将其当作 UV 覆盖数。这是离线诊断，不是 Blender 反转 G 的实测，也不是实际渲染器的色调映射。

补一个解析形状对照：96 个样本按段取高度斜率 0、+0.28、−0.14、0（段长 16／24／32／24），另设正、镜像切线两片。用对应轴的双向 5° 光比较每片 192 个采样，其中 V 方向仅翻转 G 时两片分别 112／112 个超出 0.02；只漏掉 [tangent.w](https://registry.khronos.org/glTF/specs/2.0/glTF-2.0.html#meshes) 为 0／112；斜率翻倍作为重复起伏的解析代理为 56／56。U 方向负控下，G 翻转与只漏 tangent.w 均为 0／0。验收设计用方向已知的沟槽、正常与镜像 UV 各一片，再用成对侧光；只有镜像片错误，优先查切线符号，两片都反向再查 G。解析代理不证明 Blender 会以二倍斜率叠加，实际接收动作与引擎截图仍另验。

## 接收方保留发布时的清单，别按收到的贴图重算哈希

**证据：四组独立目录的受保护 Linux 冷开，三组实际进入 Blender。** Blender 5.3.0 `02f0899d78e3`、blenderctl 0.64.0 `4046c7a` 与既有 R11 保护路线。四份 `reconstructed.blend` 的 SHA-256 都是 `2ea2275980bac49dc9abf2e07ab402dda006643cc97f61bffb3be8219abce7a1`。保留原目录布局；只换 256² RGBA16 的 Roughness PNG 或它在接收清单里的条目。原实烘图 `6eee95eae117e65466ba1f70cb00d02d2c1c7889473aa95008547a4d99ea9aba`；替代图是 0.9 常量，SHA-256 `6027af136e8434a17d01a5a3ccf6dae273b5f776531c09a47479277b820dadfc`。原工程、实烘贴图和原回执均未改。

| `project verify` 输入 | 作业 ID | 实际结果 |
| --- | --- | --- |
| 原图＋原哈希、全部声明 | `b85bc837197b41329878acaf5794c7c9` | `validation.open = pass`，9 条实际引用，0 条未声明 |
| 换图，申报仍用发布哈希 | `d53f85e2572f41e59ce89225df9e2f9c` | 主控报 `CONFLICT: Index/Catalog input hash changed`，未启动 Blender worker |
| 同一替代图，同时用收到的文件重算申报哈希 | `a5a9637f59c74c068f29f66ec8e76a8a` | `open = pass`，9 条实际引用，0 条未声明；依发布回执仍须拒收 |
| 原图在磁盘上，只从资源清单漏掉该项 | `f1d32ddd98f54c7997088f448939db9b` | `open = pass`，9 条实际引用，`undeclared_paths` 正好列出 Roughness 一条 |

**放行顺序：** 从发布人独立取得冻结清单，把批准哈希绑定到各通道的接收位置；先对 SHA，再冷开，最后查 `undeclared_paths` 为空、实际引用集合与预期一致。位置迁移后可改路径，不能把重新计算的值填回“预期哈希”。区分两份清单：本包有 10 张交付图，其中 Height 是辅助图；接收件只有 9 条着色引用，不因图像数目不同误报。显式声明后，辅助图也要验哈希。

该命令自己的报告保留 `dependency_closure = not_claimed`，不能靠顶层 `ok` 放行。本轮尝试用 `material preview` 作原图/换图的视觉对照，但当前 Linux worker 仍要求 Windows 事务，两组均未产生图像；保留为未验，未改 worker 或使用旁路。本次证明冷开与声明的边界，不证明视觉结果、原位笔刷或 Native Append。

## 从外链重建件提取 Material，旁边的贴图不会自动接回

**2026-12-07，Linux 原生实测。** Blender 5.3.0 `02f0899d78e3`、blenderctl 0.64.0 `4046c7a`，复用隔离 R11 文件保护的 `asset.prepare`、`project.verify`；测试后还原 runner，未发布。源为上一段原始清单通过的重建件，SHA-256 `2ea2275980bac49dc9abf2e07ab402dda006643cc97f61bffb3be8219abce7a1`，保留并逐字节核对。只提取 `Painted Steel Weathering Study_Reconstructed`，不纳入对象、网格或整个场景。

| 步骤 | 原生作业 | 实际结果 |
| --- | --- | --- |
| `asset prepare`，`operation: extract`、`selector.type: Material` | `6ff73fc591c545fcb2bfa6c20ef42241` | 成功；一个标记材质、九个外部 Image，零内嵌图像。原本的 `//baked/…/roughness.png` 在候选里成为指向源工作目录的绝对路径；九条均如此 |
| 另目录冷开提取件，移走受控源工作目录的贴图路径，接收件旁仍有同结构贴图；资源清单为空 | `eb537448568a435b81da36a7883dee10` | `open = pass`；实际依赖九条、九条未声明。依赖快照均指向原目录，九条状态均为 `missing` |
| 对接收端九张图逐一核对发布哈希，再把这些实际存在的接收路径写入资源清单冷开 | `db44c218f59a422d8889967e8de78ca8` | 同样是九条未声明且九条缺失；绝对引用未重定向。不是接收贴图字节错误 |

提取候选 SHA-256：`35fae3bf73c2e95830cffcdf42ec75d1d94ba83abf66e4fdda5c772ec658a119`。两次搬移冷开均用同一哈希。可回到已验的**原重建件＋相对贴图目录**交接；若必须交一个可追加的 Material，需先实际打包图像或重绑路径，之后移开源目录，再核对九条绑定确实命中接收位置。[固定源码](https://github.com/tsist/blenderctl/blob/4046c7a8677514e45b2490a12133b9e587ec279f/tools/blenderctl/assets.py#L149-L168)在提取时使用 `path_remap="ABSOLUTE"`。该结果与前文已内嵌三张图的提取正例不冲突：**提取会保留已有图像依赖，不等于将外链变为内嵌。** 本轮没有重链接、渲染或 Native Append。

## 受管材质标记入库后，用新配方 ID 做工作分支

**2026-12-08、Linux 原生实测。** Blender 5.3.0 `02f0899d78e3`、blenderctl 0.64.0 `4046c7a`、材质 PR #3 `0f39fcf0`，复用隔离 R11 保护。源工具箱作者件 SHA-256 `1838ba4c8426c91ceaac96b608a9249dc5a532be76ecd4012c8e546ed9733aee`，槽 1 的配方 ID 是 `SteelWeatherStudy`，底漆 Roughness 为 0.39。用 `asset prepare` 的 `operation: edit` 从副本标记该材质（作业 `957cb6fba8b54f8dbbef166bde646d46`），得到有资产标记、原生 `asset_id` 及 Fake User 的候选，SHA-256 `2e17177e3ec2bd9d73a73d2f14462fb04232fe6dada8907bb10ff3a1ac3710eb`。未发布或登记 Catalog。

| 同样把底漆 Roughness 调至 0.61 | 作业 | 实际结果 |
| --- | --- | --- |
| 未标记的作者件，沿用原配方 ID | `2efad46c776c4e779541b492e0ffa9f1` | 成功；另存并冷开 |
| 标记候选，沿用原配方 ID | `623fd85f4c83490ebe1857f946a776e7` | 拒绝，回执明确提示 `Retained material has Fake User; use a new recipe material ID for a new version`；没有作者候选 |
| 同一个标记候选，给工作副本新配方 ID 和明确新名字 | `d1c09baf48be4016ba91e9f2141a03c0` | 成功；工具箱改绑新材质，另一个原有材质引用不变，旧材质仍保留为资产 |
| 新工作件复制到别处、空资源清单，另进程冷开 | `57a3c4ffe2904d6a89ca807a2772aaf2` | 成功，0 外链；旧材质节点记录、自定义属性、资产标记和 Fake User 与改绑前一致 |

两条成功路线的 128² 柔光预览 RGB 逐像素相同，尽管 PNG 文件摘要不同。冷开的工作件同时保留旧配方 0.39 和新配方 0.61；旧资产的原生 ID 不变，新工作材质没有原生 `asset_id`。两个输入 .blend 的 SHA 都未改变。按[固定源码](https://github.com/tsist/blender-material-workflow/blob/0f39fcf0c62ee71f8264e807b52d18722ed20388/procedural_core.py#L502-L521)，拦截条件是 Fake User，不能归因于重名，也不要靠取消保留来绕过。**工作副本用新配方 ID；复核原资产仍保留，再决定何时另行标记新版。** 这项覆盖同工程的资产源保护和改绑，不代表外部素材库追加、两对象共享图像的原位编辑或笔刷验收。

### 改工作分支的遮罩，沿实际引用验原资产图像未动

**2026-12-08，原生 Blender 冷开与贴图整数对照。** 同一源工作件 SHA-256 `4cc9a9dadf2a03e48442b01128b36f1cb202d688d069d805a1b227d7165132e8` 同时保留旧资产 `SteelWeatherStudy` 和工作分支 `SteelWeatherStudyNext`。更换前两组各引用三个 packed Image。三对贴图各自的字节一致，但实际是六个不同 Image 数据块，各自有对应配方属主。

保持对象、槽 1、UVMap、灯光和配方参数，生成一张测试用的 64² 反相灰度图。只把工作分支 `atlasWitness` 的文件和摘要指向反相图（原 SHA-256 `4262b8175c15c452029f842d332fab02a92da363bee19c36d8aa40d4a1b4a4a7`，反相图 `5d6e79367b92724007dddd63a3eb4c707da3ac9fa8ecfe1501a78b942993e038`）。相同 128²、16-bit、0 px、8 样本；更换前导出 `4a679fd65bd34e3eb3287f99b5b06a3b`，重绑并导出 `5c2b378cc26845ce9afe5fbd6effb4d6`。

- 更换后作者件另目录空资源冷开（`68ca2bdbc70e4c1b88a69979ac291c09`），作者 SHA-256 `bef11f704d703f593c03a4841514684f4b32e6391cc9125e4d5221d09aae5b6c`。沿 Material → Node Group → Image 引用核对：旧资产三张图的记录、属主和内嵌 SHA 不动；新分支实际引用反相图，新生成的两个辅助网格图仍与原来字节一致。两组的 Image 数据块不相交。重建时工作节点组改名为 `.001` 后缀，但配方 ID 不变；只查旧显示名会漏检，所以先按配方 ID 找材质，再沿图查引用。
- 以 16-bit 原始码值解码：两份 Roughness 和 Coat Roughness **在同样的 193 个像素发生变化**；另六张 PNG 和独立 Height EXR 的文件 SHA 均相同。两次作业的源和申报资源校验通过。此处是把受管配方的图像源换绑并重建，不是在同一 Image 数据块上做原位像素修改。原生画笔、撤销与重做仍单独验收。

操作准则：材质名、图像名和贴图 SHA 分开记。**相同字节可以是两个独立 Image；不同显示名也不能证明编辑隔离。** 按实际引用检查目标属主，再用一次受控编辑和冷开证明只动应该动的地方。

### Base Color 缩图：先转线性光，再平均

**用法。** 渲染距离一变，喷漆与露底交界不该因为贴图缩小而额外发暗。离线生成颜色 mip 时，将 sRGB 码值解码到线性光，按指定核滤波，再编码成 sRGB。Roughness、Metallic 与遮罩等线性数据走各自的数据规则，不套这条 sRGB 转换。透明或空白边、图集像素归属是另一个检查项。

**证据：实际烘焙贴图，离线箱式滤波。** 2026-12-08。R41 CarryToolbox，256² RGBA16，源 PNG SHA-256 `5587e2a98f7b736662fca9f212e37966c4f089c739c0a917cd07268770f12181`。FFmpeg `rgba64le` 取原始 16 位码值，NumPy 按 sRGB 解码式比较 `mean(decode(code))` 与 `decode(mean(code))`，不比较显示截图。两份目录里的候选文件同 SHA，只计一张。报告全块和全不透明块两组，避免把透明边混进交界结论。全不透明指测试块内所有 Alpha=65535，不是 UV 所有权验证。

| 原图采样块 | 全不透明块 | 最大单通道线性差 | 差 > 0.01 的不透明块 |
|---|---:|---:|---:|
| 2×2 | 3219 | 0.024556 | 9 |
| 4×4 | 679 | 0.018243 | 2 |
| 8×8 | 149 | 0.006079 | 0 |
| 16×16 | 24 | 0.002648 | 0 |

**检查点。** 4×4 块左上为原图零基 `(x=164, y=204)`。线性亮度（0.2126R+0.7152G+0.0722B）正确为 0.125109，错用码值平均为 0.118669（低 5.15%）。重新编码后的 RGB16 正例为 `[20141,26547,28153]`，反例为 `[17608,26237,27953]`。同一测试也发现含透明块的最大单通道差 0.075857；这个数不能代表材质内部，不据此判断边缘扩张或引擎采样器。

```bash
# 输入须与上方 SHA 一致；输入宽度固定为这张贴图的 256。
ffmpeg -v error -i base_color.png -frames:v 1 -pix_fmt rgba64le -f rawvideo base.rgba
python - <<'PY'
import numpy as np
p=np.fromfile("base.rgba",dtype="<u2").reshape(256,256,4)[204:208,164:168]
assert (p[...,3] == 65535).all()
c=p[...,:3]/65535
d=lambda x: np.where(x<=.04045,x/12.92,((x+.055)/1.055)**2.4)
e=lambda x: np.where(x<=.0031308,12.92*x,1.055*x**(1/2.4)-.055)
for v in [d(c).mean((0,1)), d(c.mean((0,1)))]:
    print(np.rint(e(v)*65535).astype(int),v @ [.2126,.7152,.0722])
PY
```

**验收边界。** 本例固定正方对齐箱式核，不含预乘 Alpha、纹理压缩、GPU 或任一引擎实测。0.01 是本次统计阈值，不是色差或量产合格线。要验正式接收，用接收端实际生成的 mip 或采样读回，在相同位置核对线性参考，并用独立覆盖证据检查透明边。规范参考：[W3C sRGB 与线性转换代码](https://www.w3.org/TR/2026/CRD-css-color-4-20261207/#color-conversion-code)、[Khronos glTF 2.0 的 Base Color 编码和滤波](https://registry.khronos.org/glTF/specs/2.0/glTF-2.0.html#metallic-roughness-material)；本例 16 位 PNG 是 Blender 导出源，不是 glTF 交付测试。

### Linux 冷开：清单哈希通过，也要对到工程实际路径

**实测，2026-12-08。** Blender 5.3.0 `02f0899d78e3`，blenderctl 0.64.0，隔离副本的 Linux 读保护适配仅加 `project.verify` 到现有受保护分支；未改生产入口。四次都是同一只 R41 工具箱纯贴图重建件，工程 SHA `2ea2275980bac49dc9abf2e07ab402dda006643cc97f61bffb3be8219abce7a1`。每次受保护输入均为一份工程和十张真实同 SHA 贴图，包含未接入的 Height。变量只有 Roughness 文件的位置或大小写。独立进程开启时，CLI 启动目录与工程目录分开。

| 候选 | 开启 | 工程实际外链 | 粗糙度 | 作业 |
|---|---|---|---|---|
| 工程旁的原相对路径 | pass | 9 存在，0 缺失，0 未声明 | exists | `ddc388ad552a47b7926244a11bea6077` |
| 贴图只在 CLI 启动目录的同一相对子路径 | pass | 8 存在，1 缺失，1 未声明 | missing | `fd9c068c31e04fa6a6643b66b879d630` |
| 工程旁改成 `Roughness.png`，清单记录大写新名 | pass | 8 存在，1 缺失，1 未声明 | missing | `28324d7c8e0e403c8754f5f15261b782` |
| 第三组另存目录，仅恢复小写与对应清单 | pass | 9 存在，0 缺失，0 未声明 | exists | `cbd70f7d9c3949d1b4af0d0bbda3ea87` |

**复跑。** 在独立副本构造上面的四个目录。每份 `resources.json` 的 `file` 填真实已摆放的绝对文件位置，`expected_sha256` 沿用发布值。切到独立启动目录，运行已核实的 Linux 受保护入口：

```bash
blenderctl --blender "$BLENDER" --jobs-dir "$JOBS" project verify "$BLEND" \
  --expected-sha256 "$BLEND_SHA" --resources "$RESOURCES"
jq '{open:.validation.open, undeclared_paths}' "$JOB/project-report.json"
jq '.dependencies | {counts, rough:[.items[]|select(.raw_path|strings|endswith("/roughness.png"))]}' \
  "$JOB/project-snapshot.json"
```

**放行条件。** 对完发布哈希，还要拿快照里的精确 `raw_path`、`resolved_path`、`status` 与清单逐条对应。工作目录有同名文件、同目录有大小写近似文件，都不能为工程真正引用的文件作证。此例 `ok=true` 和 `open=pass` 四组都一样；快照的整体覆盖仍是 `partial`。这是 Linux 上外部贴图的结构读取与修复复验，不是原生 Append、贴图像素渲染或整个依赖闭包的验收。

### 接收验收：把图像一路对到实际插口

**应用。** 交付包有 `roughness.png` 和 `coat_roughness.png`，不等于二者各司其职。沿重建材质的活动 `Material Output.Surface` 往回检查 Principled 插口、这条线实际引用的 Image、色彩空间、UV 和发布清单。Blender 的[基材粗糙度与涂层粗糙度](https://docs.blender.org/manual/en/latest/render/shader_nodes/shader/principled.html#coat)分属两个插口，不能互换。

**真实快照回读，2026-12-08。** 工具箱纯贴图重建的九张图均接到预期路由：底色为 sRGB；八张数据图为 Non-Color；Normal 通过同一个 `TANGENT/UVMap` Normal Map 节点到 Normal 与 Coat Normal；IOR 经两个 Math 节点到 IOR。包中的 Height 没有作为重建节点输入。对旧的三个原生冷开作业做同一检查，三份都是 23 条连接、12 个工程级 Image；这个计数包括非该重建材质的图。

| 冷开作业 | 材质连接和图像属性 | 实际 Roughness 匹配发布 SHA | 该路径在清单中 |
|---|---|---|---|
| 正例 `b85bc837197b41329878acaf5794c7c9` | 通过 | 是 | 是 |
| 错图后重算清单 `a5a9637f59c74c068f29f66ec8e76a8a` | 通过 | 否 | 是 |
| 实际贴图正确、清单漏记 `f1d32ddd98f54c7997088f448939db9b` | 通过 | 是 | 否 |

**验收脚本反例。** 另在正例报告的内存副本中，实现六个改动：只交换目标插口、只交换节点引用的图像、静音连线、错色彩空间、换法线基底、将输出设为不活动。各组均仍是 23 条连接和 12 个图像，六类都被对应断言检出。反例是改报告验证判定，不是改 Blender 工程。该快照验证一个已知重建图的走线，不覆盖被绑到错误材质槽、其他输出引擎、多套 UV、数学节点运算精度或最终渲染；这些是分开的验收。

<details>
<summary>复跑：三份真实快照与六个报告反例</summary>

执行 `python probe.py control/project-snapshot.json rehash/project-snapshot.json underdeclared/project-snapshot.json`，按三个作业的实际目录替换参数。脚本读取快照和接收件旁的 `resources.json` 与图像，不写工程。

```python
import copy,json,pathlib,sys
expected={
 'alpha':('Principled BSDF','Alpha'),
 'base_color':('Principled BSDF','Base Color'),
 'coat_roughness':('Principled BSDF','Coat Roughness'),
 'coat_weight':('Principled BSDF','Coat Weight'),
 'ior':('Math','Value'),
 'metallic':('Principled BSDF','Metallic'),
 'normal':('Normal Map','Color'),
 'roughness':('Principled BSDF','Roughness'),
 'transmission':('Principled BSDF','Transmission Weight')}
trunk=[
 ('Principled BSDF','BSDF','Material Output','Surface'),
 ('Normal Map','Normal','Principled BSDF','Normal'),
 ('Normal Map','Normal','Principled BSDF','Coat Normal'),
 ('Math','Value','Math.001','Value'),
 ('Math.001','Value','Principled BSDF','IOR')]
def graph(s):
    return next(m for m in s['datablocks'] if m['type']=='Material' and m['name'].endswith('_Reconstructed'))['nodes']
def key(l):
    return tuple(l[k] for k in ('from_node','from_socket','to_node','to_socket'))
def check(s):
    g=graph(s); n={x['name']:x for x in g['nodes']}
    images={(x['name'],x['library']):x for x in s['datablocks'] if x['type']=='Image'}
    deps={(d['owner']['name'],d['owner']['library']):d for d in s['dependencies']['items'] if d['kind']=='image'}
    links={key(l) for l in g['links'] if not l['muted']}
    problems=[]
    for k,(m,i) in expected.items():
        src='Baked '+k
        assert n[src]['type']=='ShaderNodeTexImage'
        ref=n[src]['properties']['image']; ri=(ref['name'],ref['library'])
        img=images[ri]; dep=deps[ri]
        if pathlib.PurePosixPath(dep['raw_path']).name!=k+'.png': problems.append('image:'+k)
        if dep['status']!='exists': problems.append('path:'+k)
        if img['resource_settings']['colorspace']!=('sRGB' if k=='base_color' else 'Non-Color'): problems.append('colorspace:'+k)
        if (src,'Color',m,i) not in links: problems.append('socket:'+k)
        if ('UV Map','UV',src,'Vector') not in links: problems.append('uv:'+k)
    if not n['Material Output']['properties']['is_active_output']:
        problems.append('inactive-output')
    for e in trunk:
        if e not in links: problems.append('link:'+e[3])
    if n['UV Map']['properties']['uv_map']!='UVMap' or n['Normal Map']['properties']['uv_map']!='UVMap' or n['Normal Map']['properties']['space']!='TANGENT':
        problems.append('uv-basis')
    return problems
def run(label,s,want):
    problems=check(s)
    assert set(problems)==set(want),(label,problems,want)
    print(json.dumps(dict(case=label,errors=problems,links=len(graph(s)['links']),images=sum(x['type']=='Image' for x in s['datablocks']))))
def load(p):
    return json.loads(pathlib.Path(p).read_text())
base,rehash,underdeclared=map(load,sys.argv[1:])
for label,s in [('real-control',base),('real-rehashed',rehash),('real-underdeclared',underdeclared)]:
    run(label,s,[])
    base_dir=pathlib.Path(s['file']).parent
    dep=next(d for d in s['dependencies']['items'] if (d.get('raw_path') or '').endswith('/roughness.png') and d['status']=='exists')
    actual=pathlib.Path(dep['resolved_path'])
    assert actual.is_relative_to(base_dir)
    import hashlib
    digest=hashlib.sha256(actual.read_bytes()).hexdigest()
    frozen='6eee95eae117e65466ba1f70cb00d02d2c1c7889473aa95008547a4d99ea9aba'
    r=json.loads((base_dir/'resources.json').read_text())
    declared=any(x['file']==str(actual) for x in r)
    assert (digest==frozen,declared)=={'real-control':(True,True),'real-rehashed':(False,True),'real-underdeclared':(True,False)}[label]
    print(json.dumps(dict(case=label,frozen_hash_match=digest==frozen,declared_path=declared,hash=digest)))

for mode,want in [('swap-targets',['socket:roughness','socket:coat_roughness']),('swap-images',['image:roughness','image:coat_roughness']),('mute',['socket:roughness']),('wrong-color',['colorspace:roughness']),('wrong-basis',['uv-basis']),('no-active-output',['inactive-output'])]:
    s=copy.deepcopy(base); g=graph(s); n={x['name']:x for x in g['nodes']}
    if mode=='swap-targets':
        a,b=(next(l for l in g['links'] if l['to_socket']==k) for k in ['Roughness','Coat Roughness'])
        a['to_socket'],b['to_socket']=b['to_socket'],a['to_socket']
    if mode=='swap-images':
        a,b=(n[x]['properties'] for x in ['Baked roughness','Baked coat_roughness'])
        a['image'],b['image']=b['image'],a['image']
    if mode=='mute': next(l for l in g['links'] if l['to_socket']=='Roughness')['muted']=True
    if mode=='wrong-color': next(x for x in s['datablocks'] if x['type']=='Image' and x['name']=='roughness.png')['resource_settings']['colorspace']='sRGB'
    if mode=='wrong-basis': n['Normal Map']['properties']['space']='OBJECT'
    if mode=='no-active-output': n['Material Output']['properties']['is_active_output']=False
    run('edited-report-'+mode,s,want)
```
</details>

### 接收验收：材质槽与具体面分开核对

**结论。** 有正确的节点树，还得证明它绑在目标对象的正确槽位，并且那一槽只覆盖预定的面。三条证据分开出：材质节点、对象槽的 `OBJECT/DATA` 绑定、每个面的槽号。

**真实文件与报告，2026-12-08。** 工具箱重建件 SHA `2ea2275980bac49dc9abf2e07ab402dda006643cc97f61bffb3be8219abce7a1`。R41 分面作业 `0f82eec61a064d1982ccfdd1f661b065` 冻结了槽 1 的 32 个面；其余 590 个面留给槽 0。Blender 5.3.0 / blenderctl 0.64.0 的三份接收端冷开快照（上表）均无此对象的修改器，把 622 个面按冻结列表组装为小端 int32 数组后，算出完全相同的 `material_index` SHA。把面 222 换成面 0 后，目标仍有 32 个面，哈希却不同；这是离线反例，未改工程。

```bash
python - "$BATCH_REPORT" "$PROJECT_SNAPSHOT" <<'PY'
import hashlib, json, struct, sys
batch, snap = [json.load(open(p, encoding='utf-8')) for p in sys.argv[1:]]
row = next(x for x in batch['assignments'] if x['request']['target']['object']=='CarryToolbox' and x['request']['target']['material_slot']==1)
wanted = set(row['request']['faces'])
mesh = next(x['mesh'] for x in snap['datablocks'] if x['type']=='Mesh' and x['name']=='CarryToolbox.Mesh' and x['library'] is None)
count = mesh['counts']['polygons']
assert count == 622 and len(wanted) == 32 and wanted <= set(range(count))
def digest(faces):
    return hashlib.sha256(struct.pack(f'<{count}i', *(int(i in faces) for i in range(count)))).hexdigest()
wrong = wanted - {222} | {0}
assert len(wrong) == len(wanted) and digest(wrong) != digest(wanted)
assert digest(wanted) == mesh['hashes']['material_index']
print(digest(wanted), digest(wrong))
PY
```

正例 `7eac70be4da364911bce8ed43ff928133ba6f6e4fb0f6ae5a76a8df29029a08b`；等数量错面 `e4697fc0e490deeb160458adfb173aabcf64378b61617384b006f9bc8018662f`。读取依赖 [固定 CLI 的 Mesh 摘要实现](https://github.com/tsist/blenderctl/blob/4046c7a/tools/blenderctl/inspection.py#L117-L154)，复跑前核对字节序和多边形索引；有修改器或面次序变化，另外验最终求值域。

**第 2 条证据的边界。** 三份通用快照的 Mesh 材质项都是 `[null, null]`，不能据此判定对象槽为空；快照也没给出对象槽的编号到材质的映射。同 SHA 的生成作业 `37f72b5ba0764de8af30dd58e9e9384c` 在自身保存重开后从槽 1 读取到 `Painted Steel Weathering Study_Reconstructed` 并验证贴图（[worker 实现](https://github.com/tsist/blenderctl/blob/4046c7a/tools/blenderctl/material_procedural.py#L348-L362)）。这是作者端证据，不是独立接收端的槽位读回。固定版 [`node inspect` 报告](https://github.com/tsist/blenderctl/blob/4046c7a/tools/blenderctl/nodes.py#L307-L320)提供所缺的 `material_bindings`；本轮在同 SHA 副本实调，Linux 作业 `e9e562b531fc4e529500ea237520cce3` 在启动 Blender 前返回 `UNSUPPORTED`（`Transactions currently require Windows`）。正式接收仍须从可用的只读入口回读槽 0/1 各自的材质和来源；不得用槽数、面数或图像哈希代替。

### 移交材质包：相对路径和清单合格，还要确认贴图真在包内

**2026-12-08，Blender 5.3.0／blenderctl 0.64.0 实测。** 延用同一只 256² 工具箱重建工程，SHA-256 为 `2ea2275980bac49dc9abf2e07ab402dda006643cc97f61bffb3be8219abce7a1`，Roughness 的冻结 SHA-256 为 `6eee95eae117e65466ba1f70cb00d02d2c1c7889473aa95008547a4d99ea9aba`。三个成功冷开的工程都读同一串 `//baked/…/roughness.png`；只有对照包实物包含这张图。另一份的相对位置是软链接，指向另一个模拟作者目录下同哈希的贴图。只移动本轮临时目录，没动项目源件。

| Linux 独立作业 | 冷开和声明 | 物理位置 |
| --- | --- | --- |
| `955bcd2a4fb04eb2bb044eb2e86bb520`，正常副本 | 通过，9 条引用均声明 | 全在包内 |
| `9f818db53a5e4a6784102169d25bbff2`，Roughness 是软链接，模拟作者目录仍在 | 通过，9 条引用均声明，冻结 SHA 未变；快照表面路径也在包内 | `project-report.json` 的 `external_paths` 有 1 条实际位于包外，独立交付拒收 |
| `630b212269094bb0977808cbb2715d31`，移开模拟作者目录，改名搬走正常副本 | 通过，9 条引用均声明 | 全在新包内 |
| `6ff2ed397588432f80e292b44f61b840`，移开作者目录后再查软链接副本 | 进入 Blender 前即 `NOT_FOUND`，没有冷开报告 | 确认依赖作者目录 |

**执行。** 收到包先按发布回执校验字节，保留所有相对路径；将整个包放在新目录，移开临时解包源，再走受保护的 `project verify`。看 `project-report.json` 的物理引用集合，别只看 `project-snapshot.json` 的表面路径或 `undeclared_paths=[]`。正式打包把获准的贴图字节落到包内普通文件，再比对原来的 SHA。辅助 Height 是第 10 张交付图，不是这里的 9 条着色引用；另按冻结清单检查它。对本样件，以下脚本接受搬移后的实文件包并拒绝软链接报告：

```python
import json, sys
from pathlib import Path

root = Path(sys.argv[1]).resolve(strict=True)
report = json.loads(Path(sys.argv[2]).read_text())
if report["validation"]["open"] != "pass" or report["undeclared_paths"]:
    raise SystemExit("reject: cold open or declarations")
paths = [Path(p).resolve() for p in report["external_paths"]]
outside = [p for p in paths if not p.is_relative_to(root)]
if outside:
    raise SystemExit("reject: dependencies outside package: " + ", ".join(map(str, outside)))
if len(paths) != 9 or len(set(paths)) != 9 or not all(p.is_file() for p in paths):
    raise SystemExit("reject: this fixture expects nine distinct regular dependency files")
print("accept: nine dependencies physically inside the package")
```

调用：`python physical-closure.py "$RECEIVER" "$JOB/project-report.json"`。数字 9 只适用于本样件；通用验收应比较发布时给出的着色引用逐项集合。此检查只补包内路径闭包，不替代图像解码、节点插口、渲染对照或另一个工程的 Material Append。CLI 使用已核验 Linux 只读入口和独立作业目录，适配 runner 在试验后原样恢复。

### 九图回执只覆盖当前涂层法线路由

九图样件的 Normal 同时接到底材与涂层，是**共享法线**，不是独立涂层法线图。[主线烘焙](https://github.com/tsist/blender-material-workflow/blob/41e5130083d7d4ff960e245697a8f8b2c542c5ec/procedural_bake.py#L214-L235)允许涂层不接，或两者共用同一输出插口；不同输出插口（包括同一节点的不同插口）会被拒绝。[纯贴图重建](https://github.com/tsist/blender-material-workflow/blob/41e5130083d7d4ff960e245697a8f8b2c542c5ec/procedural_bake.py#L909-L921)只在回执 `coat_normal_follows_base` 为真时恢复共享连线。接收方要对照发布回执的字段与实际插口；仅验证九张图哈希或冷开并不能证明涂层连线未变。把这个字段缺失与显式为假分开记录，不能用默认值覆盖已签发的共享配置。

独立涂层法线另验：原创两方向纹理配半宽涂层遮罩，在同一斜光下对比平滑涂层、共享法线和独立涂层法线，分别盯住底材与涂层的高光方向。[Khronos ClearCoatTest](https://github.com/KhronosGroup/glTF-Sample-Assets/blob/e124e8d8d7330a5372bc2b4d00d39a4a9d7997ea/Models/ClearCoatTest/README.md#L64-L87)有对应参考（Ed Mackey / AGI，CC BY 4.0）。本条是源码核读与合成范围检查，不是独立涂层法线烘焙或渲染通过。

## 四点验 IOR 编码与重建数值

**证据：固定源码＋离线数值探针，2026-12-08。** 当前插件以 `(IOR - 1) / 3` 把变化的 IOR 编入 PNG，再用 Non-Color 读取并按 `IOR = 3 × 样本 + 1` 接回 Principled IOR。常数范围是 1–4；这是本插件的交换约定，不是 PBR 通用格式。见 [烘焙算式与色彩角色](https://github.com/tsist/blender-material-workflow/blob/41e5130083d7d4ff960e245697a8f8b2c542c5ec/procedural_bake.py#L764-L775)及[重建算式](https://github.com/tsist/blender-material-workflow/blob/41e5130083d7d4ff960e245697a8f8b2c542c5ec/procedural_bake.py#L882-L905)。

**复验。** 用四块固定 UV 色样按位置取样：IOR 1、1.5、2.5、4 对应 16 位整数 0、10923、32768、65535。以 `1+3*q/65535` 读回，理论最近取整最大误差 `1.5/65535 ≈ 0.00002289`；该误差只用于离线量化。实测探针检出漏加 1、漏乘 3、乘法节点意外 Clamp、误用 sRGB、取样位置颠倒。误用 sRGB 时端点仍是 1、4，中间两点约变成 1.071、1.642，因此只查范围、文件 SHA 或节点数量不够。

原生验收时检查从实际 Image 到活动 Principled IOR 的两个 Math 节点的运算、常数和 Clamp，再比较四块 UV 的值。本轮未执行 Blender 烘焙、接收工程冷开或渲染。

## 独立接收：逐 UDIM 验内嵌，不数 Image

**固定 Blender 5.3.0 源码。** [打包器](https://github.com/blender/blender/blob/02f0899d78e374b63e7181d9061e1f7ab03419cc/source/blender/blenkernel/intern/image.cc#L1721-L1763)逐视图、逐 tile 从磁盘打包，读取失败只移除该条，不能从其他 tile 成功推出全图完整；从原始内存数据直接打包多视图／分块图是另一条受限路径。[是否已打包](https://github.com/blender/blender/blob/02f0899d78e374b63e7181d9061e1f7ab03419cc/source/blender/blenkernel/intern/image.cc#L5671-L5674)只判断列表非空；[全局打包](https://github.com/blender/blender/blob/02f0899d78e374b63e7181d9061e1f7ab03419cc/source/blender/blenkernel/intern/packedFile.cc#L273-L294)会跳过已经具备任一打包条目的 Image，重复点击不构成补全证据。

**复验。** 给同一张 Roughness 的 1001、1002 两块指定不同非对称像素，从冻结来源清单核对 `Image 角色 + tile 编号 + view + 内容校验值`，再独立重开并读每块实际像素。内嵌路线先移开所有源图，外链路线只保留接收包内相对依赖；不能留源路径替测试兜底。两份独立接收件分别读完，再只改 A 的 1002，核对 A 的 1001、B 的两块与未改通道保持原值。此项用于采用 UDIM 的资产，不把现有单图工具箱改成 UDIM。

**离线核对。** 双 tile 清单 1 个正例，识别 5 个反例：缺第二块、重复块、有效编号却配错像素、仍靠旧根路径、视图编号错误。未运行 Blender 打包、冷开或原生 Append。


## 只交材质时，也要核对参与着色的定位物体

**固定 Blender 5.3.0 GPU 节点源码。** [Texture Coordinate 节点](https://github.com/blender/blender/blob/02f0899d78e374b63e7181d9061e1f7ab03419cc/source/blender/nodes/shader/nodes/node_shader_tex_coord.cc#L37-L62)有指定 Object 时读取其世界到物体变换，引用为空时走受着色物体坐标。一个材质的节点、贴图、通道名都正确，仍可能因为定位 Empty 丢失或串绑而让磨损移位。这个约束只适用于实际走该 Object 输出的节点，不要求所有材质附带 Empty。

**复验。** 递归核对着色链真正使用的定位对象及变换，作为接收依赖；只交无外部对象的材质时，先把依赖改成接收端定义的本地映射，或改走已经验过的固定 UV 贴图。冷开用同一表面两处不对称样点比位置，再只移动 A 的定位物体并重开，确认 B 不跟着动。核对对象身份、局部／世界变换与采样值，不能用同名、节点数量、像素直方图或依赖在列表中代替。

**离线探针。** 对世界坐标 4、6 用 `clamp((x−原点)/(2×缩放),0,1)` 模拟固定渐变。正确定位读 0.25/0.75，丢引用改用物体坐标读 0/0.5，同名错绑读 0/0.25，反向定位读 0.75/0.25（平均值相同）。另一个反例是 A 改参后 B 同步漂移。未运行 Blender 着色、Append 或冷开。


## 同文件不能按路径合并色彩角色

**固定源码。** Blender 的 [既有 Image 查找](https://github.com/blender/blender/blob/02f0899d78e374b63e7181d9061e1f7ab03419cc/source/blender/blenkernel/intern/image.cc#L1249-L1292)匹配解析后的文件路径与所属库，不用材质通道或色彩角色作键。[材质插件固定重建](https://github.com/tsist/blender-material-workflow/blob/41e5130083d7d4ff960e245697a8f8b2c542c5ec/procedural_bake.py#L879-L893)显式使用 `check_existing=False`，再逐图写 `color_space`。接收端做去重时，文件哈希可用于确认字节，但不能代替 Image 的使用角色；不是说当前重建代码会串色。

**复验。** 用同一灰阶 PNG 作为两处合成测试输入（Base Color 设 sRGB、Roughness 设 Non-Color）。先后交换加载顺序再冷开，核对实际节点指向及两个固定像素。样本 64/192 的线性数据约 0.250980/0.752941，sRGB 解码约 0.051269/0.527115。离线测试正确分离、后写数据角色覆盖、后写色彩角色覆盖、通道对调四组，错点数分别 0/2/2/4。此为去重负例，不是资产贴图布局建议；未运行 Blender 导入、着色或冷开。


## 重开要认接收端实际加载的色彩配置

**固定 Blender 5.3.0 源码。** [候选顺序](https://github.com/blender/blender/blob/02f0899d78e374b63e7181d9061e1f7ab03419cc/source/blender/imbuf/intern/colormanagement.cc#L397-L445)先看启动时 `BLENDER_OCIO` 或 `OCIO`，再看项目、Blender 内置、fallback。显式存在但为空的 `BLENDER_OCIO` 会压住 `OCIO` 候选；[加载器](https://github.com/blender/blender/blob/02f0899d78e374b63e7181d9061e1f7ab03419cc/source/blender/imbuf/intern/colormanagement.cc#L469-L528)会跳过不可用或失效的候选，再用后续配置。工程打开、图像存在与加载了原色彩配置是三件事。

**复验。** 自定义色彩配置跟随项目相对路径交接，按[官方项目说明](https://docs.blender.org/manual/en/latest/projects/project_ocio_config.html)重载才应用。独立进程读回实际配置来源和版本/摘要，连同被引用的 LUT 对照；同名角色和 `config.ocio` 单文件未变，都不能替代依赖内容。对同一个非对称样点，分别读颜色线性转换及 Non-Color 数据；读取时记录有效配置，显示变换与原始通道另测。不要为了验收更改全局配置。

**离线对照。** 模拟 6 种候选：项目正确与显式空覆盖变量压住 `OCIO` 两种命中预期；非空环境覆盖两种、项目失效回退、同配置文本但 LUT 被换四种拒收。候选演算未执行 Blender 重开或 OCIO 实际转换。

## 空对象覆盖可在求值时露出网格材质

**固定 Blender 5.3.0 源码。** [原始查槽](https://github.com/blender/blender/blob/02f0899d78e374b63e7181d9061e1f7ab03419cc/source/blender/blenkernel/intern/material.cc#L718-L761)按 `OBJECT/DATA` 位读取对应记录。相同对象如果在该槽选择 `OBJECT` 却存的是空值，[求值查槽](https://github.com/blender/blender/blob/02f0899d78e374b63e7181d9061e1f7ab03419cc/source/blender/blenkernel/intern/material.cc#L793-L829)会尝试从求值数据补取。两条路径都可能把越界槽号夹到有效范围：看到正确材质，不能证明原请求的槽号有效。

**验收。** A、B 共用一网格，槽 1 网格材质 D1；A 单独覆盖 A1，B 使用 DATA。接收时同时记请求槽是否有效、原始归属与值、求值后的材质身份。A 清空对象覆盖时，单独检查原记录为空但求值可能显示 D1，不能把 D1 看成 A1 已成功交接；A 改配方后 B 应仍显示 D1。检查槽编号前统一索引基准，不让查槽 API 自动纠正输入。离线四组：A 为 A1/A1，B 为 D1/D1，A 空覆盖为 null/D1，A 的越界请求仍可得到 A1/A1 但回执须拒绝。未运行 Blender 求值、渲染或 Append。


## Linux 独立接收端已能只读槽位（CLI PR #14 候选）

**真实 Linux / Blender，2026-12-08。** 只用 [blenderctl 1.0.0 PR #14 固定候选](https://github.com/tsist/blenderctl/tree/1eb030063d4bb5925be3101984d6f044f994f247) 和 Blender 5.3.0 `02f0899d78e3`。先核对下载源码的 runner、nodes 文件 Git blob 与 GitHub 固定提交一致，再在空接收目录用公开子命令 `node inspect --expected-sha256` 启动各自的新 Blender 进程。必须用这一候选；前文 0.64.0 的 `UNSUPPORTED` 仍是那套版本的真实结果。此候选的 `discover --action node.inspect` 返回 `NOT_FOUND`，直接子命令已验证，不能混写为目录注册通过。

| 固定输入（副本） | 作业 | 槽 0 | 槽 1 |
| --- | --- | --- | --- |
| 标记源件 `2e17177e3ec2bd9d73a73d2f14462fb04232fe6dada8907bb10ff3a1ac3710eb` | `39ee0617f6ef47c78c641d34a30aca2f` | OBJECT / ControlSeat witness | OBJECT / Painted Steel Weathering Study |
| 同项目分叉件 `4cc9a9dadf2a03e48442b01128b36f1cb202d688d069d805a1b227d7165132e8` | `9f159599dd1246aead4b198f92d5cde8` | OBJECT / ControlSeat witness | OBJECT / Painted Steel Weathering Study Next |

两件 `CarryToolbox` 均回读 622 个面，槽 0/1 分别 590/32；按面序列化的 SHA-256 都为 `7eac70be4da364911bce8ed43ff928133ba6f6e4fb0f6ae5a76a8df29029a08b`。输入哈希不变，作业目录无新工程。外链版 `2ea22759…` 被拒为 `UNSUPPORTED`（`2db0fc4708cb4128b89ae90cfdc28571`），错误 SHA 返回 `CONFLICT`（`4f96f75554c344eba437440ce3a23687`）；两组均无 node 报告。

这批证明独立接收端能从**自包含的已保存项目**回读对象绑定与实际面槽，不证明已执行 Append、两份材质独立编辑或画笔；报告里的图像角色不是像素校验。CLI 仍是 PR 候选，没有改生产安装。适用边界见[固定候选文档](https://github.com/tsist/blenderctl/blob/1eb030063d4bb5925be3101984d6f044f994f247/docs/LINUX-INSPECTION.md#L17-L28)。


## 两份 Append 先对起始像素，再改单份

**固定源码＋离线探针，2026-12-08。** Blender 5.3.0 的 [Image 复制回调](https://github.com/blender/blender/blob/02f0899d78e374b63e7181d9061e1f7ab03419cc/source/blender/blenkernel/intern/image.cc#L145-L160)新建运行时，复制已打包和自动保存的记录，并不复制当前像素缓存。[官方 Image API 示例](https://docs.blender.org/api/5.2/bpy.types.Image.html)展示了直接复制已改动的生成图时，副本可能只保留改动前的内容。这个负例适用于 `Image.copy()`，不代表从已冻结文件普通 Append 会丢图，也不能把 `Image.copy()` 当 Append 的验收替代。

**复验。** 从固定 SHA 的发布文件独立读取实际遮罩的 Non-Color 通道，记录图像角色、通道、编码及固定 UV 对应的非对称像素。A、B 走两次普通 Append，编辑前都要匹配源图的解码数据；然后只改 A，冷重开核对 A 的目标位置及范围外像素、B 的原值和源文件 SHA。节点组的独立编辑另验。若容器被重新编码，把解码数据与文件 SHA 分开记录；不同 Image ID 或相同直方图都不能代替按位置比值。

**离线证据。** 固定四点 `[17,93,166,235]`，只把 A 第二点改为 `141`。1 个正例通过，6 个反例被拒：起始值旧、重开丢编辑、B 随 A 变化、编辑前同直方图错位、编辑后同直方图错位、范围外串改。尚未执行原生 Append 或画笔；不计入原生验收。

## 结构回读与贴图像素分开验

**Linux 实测，2026-12-08。** 用同一 [blenderctl PR #14 固定候选](https://github.com/tsist/blenderctl/tree/1eb030063d4bb5925be3101984d6f044f994f247) 分别冷开工具箱同项目原件副本（`4cc9a9da…`，作业 `2564a7ed35d543b88c3e630223a0bd22`）和局部遮罩改版（`bef11f70…`，作业 `5b99cf35544540f4966f8ef6b04c3f10`），两份输入 SHA 均未变化。材质槽 1 名称变成独立副本 `.001`，图像登记从 6 条增到 9 条；完整几何对象报告和节点区摘要相同。原始与求值 `UVMap` 都是同一 2,544 个面角，坐标摘要 `fe86b25a60cc6c31d19bf06f11bdcee4d10da48156e30e82845b7ffb23870632`。

**分开验。** 另读这对工程早先导出的 128×128 PNG：按 PNG 的 IHDR 与行过滤直接还原 **16 位 RGBA 样本**：Roughness 和 Coat Roughness 在同一组 **193 个像素**有变化，Alpha 均未变。只读高 8 位会分别报 185 和 182，漏掉 8 和 11 个低位变化；这解释了较早的报告差异，8 位预览不能作为贴图像素验收。两个报告可固定几何和 UV 并证实改绑，但 [Image 报告字段](https://github.com/tsist/blenderctl/blob/1eb030063d4bb5925be3101984d6f044f994f247/tools/blenderctl/nodes.py#L308-L321)没有解码像素；本次 PNG 对照不是从新冷开工程读内嵌图，也未重新烘焙。下次 Append 要分别留槽位/面角报告和同一接收件的像素证据，不用这组同项目分叉代替。

## Append 先确认二级库依赖是否本地化

**固定 Blender 5.3.0 源码＋离线探针。** [Asset Browser 的两种 Append](https://github.com/blender/blender/blob/02f0899d78e374b63e7181d9061e1f7ab03419cc/source/blender/editors/asset/intern/asset_import.cc#L77-L101)都请求递归；Reuse 另外允许复用本地数据。[Python 库加载入口](https://github.com/blender/blender/blob/02f0899d78e374b63e7181d9061e1f7ab03419cc/source/blender/python/intern/bpy_library_load.cc#L298-L307)的递归默认关闭；[非递归 Append](https://github.com/blender/blender/blob/02f0899d78e374b63e7181d9061e1f7ab03419cc/source/blender/blenkernel/intern/blendfile_link_append.cc#L1352-L1374)会保留其他库的依赖链接，仅供库覆盖使用的引用也可保留链接。因此回执要记实际入口和递归／复用方式；材质本体本地化不代表二级库里的节点组和 Image 都可编辑。Image 本地化也不等于外部 PNG 已入包。

**复验。** 做一个小的间接依赖样件：主库只有工具箱材质，实际激活链指向二级库的节点组与图像。接收后递归记录这些数据块的实际库归属、可编辑状态与图像内容；移开主库、二级库和未交接外图后重开，再改 A 的局部参数及像素，确认 B 不变。支持范围只接受完整本地、可编辑且能独立重开的链；明确设计为只读的 Pack 走另一张签收单。

**离线证据。** 1 条完整链通过，5 条拒收：非递归留链接节点组、Image 仍指向二级库、递归后仍漏外部 PNG、Pack 可开但只读、间接覆盖仍留链接。本轮未执行 Blender Append；不把这条源码证据写成 Linux 受管动作已可用。
