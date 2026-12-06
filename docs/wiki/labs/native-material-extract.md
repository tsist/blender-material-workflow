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
