# Surface · 可编辑平铺材质

含分层记录的创作工程在 **Surface → 当前创作材质** 中按名称、UV 或画面点选。[分件改款](author/README.md)说明如何预演并保留原件。从仓库根目录运行 `python -B scripts/example_author.py` 即可生成跨缝小样。完整贴图导出包含 `USAGE.md`，按该版清单接线。

Surface 0.10.0 在 3D 视图的 N 侧栏提供 **Surface → 内置材质库**。大型内容包与插件代码分开存放，默认在 Blender 用户数据目录的 `datafiles/surface_workflow/builtin_library/` 查找 `index.json`。可在启动前设置 `SURFACE_BUILTIN_LIBRARY` 指向含清单的本地绝对目录。独立 CLI 的 `tile-retrieve` 使用隔离配置，请显式设置此变量。没有活动物体时可选“只追加”。“应用到活动槽”会替换当前槽，要独立改款请先取消“复用工程内同版材质”。从资产浏览器追加的同格式材质也能调节。

所有倍率范围为 0 到 8，1 保留原值，信号截断到 0 到 1。导出读取当前的倍率与已打包图像，受控的标量底图仅支持同尺寸、非彩色的灰度 PNG。改动连线、增加动画或驱动后请重新烘焙。面板导出只适用于带控制记录的材质。未安装插件时仍可编辑原生节点。

## 命令行复验

三个动作都用 `blenderctl.ps1 --jobs-dir DIR --timeout 1800 surface ACTION --request REQUEST.json --expected-sha256 SHA`。最外层摘要取自请求文件的原始字节，路径用绝对路径。每次都写独立任务目录。

| ACTION | 请求内容 | 验证范围 |
| --- | --- | --- |
| `tile-finish` | `schema` 为 `surface.finish.v1`，`manifest` 指向活动 UV 的单周期 maps 清单，`expected_sha256` 为该清单摘要。提供非零 `preview`、`studio.proof=true` 和一项 `edit`，例如 `{"roughness":1.85}`。可选 `labels` 和含两个 UUID 的 `asset`。 | 分进程构建、隔离追加、调节、复原和纯贴图重建。比对同一引擎下的原生与重建图。正式复核禁用 quick。 |
| `tile-direction` | 仅 `source` 和 `expected_sha256`，指向满足 240 × 120 mm、活动 UV 切线、原向映射及各向异性条件的独立材质和摘要。 | 两个灯位对比原版、只转映射、转活动 UV、关闭各向异性。固定试件，不能代表其他材质。 |
| `tile-retrieve` | 默认提供 `source` 与 `expected_sha256`。测试独立候选包时另加 `candidate_root` 绝对目录和 `index_sha256` 清单摘要。 | 赋槽、另存测试工程，独立重开，核验图像并试调复原。候选包与默认库、作业目录分开，找不到条目时直接报错。 |

查看任务目录的 `receipt.json`、`native`、`maps` 和 `package`。技术检查之后还要复核视觉结果和实际库中版本。拉丝钢的方向高光在本机 Blender 5.3 EEVEE 两灯位控制实验中未生效，请用 Cycles 核方向。

## 自备内容包

从仓库根运行 `./scripts/example_tile.ps1` 可生成一份真实的 index.json。清单使用 UTF-8，顶层为 `{"schema":"surface.builtin.v1","items":[]}`。每条记录填写如下字段。

| 字段 | 含义 |
| --- | --- |
| id、name、category、version | 唯一英文编号、显示名、分类和版本。编号允许字母数字开头，可带点、下划线和短横线 |
| file、material、sha256 | 包内相对 .blend 路径、准确的 Material 名称、该文件 64 位小写摘要 |
| preview、description | 可选预览相对路径及说明 |

文件用正斜线，禁止目录跳转和链接。仅使用可信、带标记、依赖完整打包的独立材质文件。请选择带 Surface 控制信息的资产试用倍率和导出。侧栏的自选路径只用于当前会话。公开工具不附生产资产。

# Surface · tile-bake

For rotationally machined stock only, `end_projection.turn_frame` can be set to `TOOL` together with `turn_radius`. The transverse tangent follows local XY and the cap keeps the measured meridian normal. Leave it unset or use `SURFACE` to reopen older graphs. Inspect the angular pattern under moving highlights and check the straight UV profile separately.

For a displaced, nearly planar end centre, `end_projection.normal_core` takes two radii in Generated XY units, for example `[0.015,0.032]`. Both must fall in 0–0.15 with an increasing gap of at least 0.001. This option needs maps mode, relief and normal strengths up to one. The central shading direction comes from the full normal and retains the true displacement. If the coating has its own residual, provide `coat_normal_full` as its separate core direction. Check the active maps and `cold.uv_consumers.core_coat`. Weaker coats interpolate from the low-frequency direction computed by four adjacent height samples in metres. Disable the end model for a pure UV receiver. For a manual full-normal comparison with displacement disconnected and the planar end retained, set `End | Core amount` → `To Min` to zero and switch each residual to its matching full map on both the UV and end samples.

With `studio.proof` enabled, `studio.proof_size` (128–2048) and `studio.proof_samples` (1–512) cap secondary views, including polar, seam and offset views. The default limits remain 768 px and 16 samples. These values cannot exceed the main request in effect. EEVEE uses 16–64 samples. Check the returned size and effective sample count. For rectangular motifs on rounded carriers, `end_projection.corner_bias` (0–1, default 0) extends the transition at the corners while keeping the planar UV lookup linear. It cannot be used with a turned end. Inspect all four corners and the side under a second light.

The studio uses `filter_width` (default 1.15 pixels) for both renderers. Set `eevee_filter_width` to override it only for EEVEE. Each accepts 0.5–2.0 pixels. Each preview reports the actual `filter_width`. These scene settings do not travel with an appended material. Inspect a fine highlight and a broad uniform region together when adjusting the pixel filter.

On multi-light EEVEE proofs, `studio.eevee_shadow_pool_mb` selects the per-scene shadow pool. It accepts Blender 5.3 integer presets 16, 32, 64, 128, 256, 512, 1024, 1536 and 2048. Without this option the host default is preserved. Check `shadow_pool_mb` and `raytracing` in the returned EEVEE views. Verify repeated contact shadows before blaming a material mismatch.

For an explicit displacement split with a separate coating residual in `coat_normal`, supply the matching tangent +Y `coat_normal_full` RGB PNG for flat viewers. It also provides the coating direction at the centre of ends with `normal_core` enabled. The flat and 3 × 3 views switch both coating and base directions and keep any terminal microheight. Check `cold.relief_check.coat` for planar recomposition error. Older recipes may lack this field. Verify their coating basis before converting.

Local production command for Blender 5.3.0. See the [material workflow and request examples](../../../skills/blender-material-authoring/references/tile-baking.md).

`blenderctl.ps1 --jobs-dir DIR --timeout 1200 surface tile-bake --request ABSOLUTE.json --expected-sha256 SHA`

The `surface.tile.v1` request supports Cycles baking of an opaque Principled material on a temporary XY tile, selected high surfaces projected to one tile, reconstruction from PNG maps, and verification of an existing package. The modes are `material`, `projection`, `maps`, and `verify`. No author file is saved. Projection does not target arbitrary receiver meshes. Use a periodic neighborhood and review both axes manually.

Only the package contains deliverable files. The Material library has packed images and no scenes or meshes. Independent append is tested using an isolated copy. Render witnesses, diagnostics and local absolute paths stay outside the package. Review all source omissions and inspect the actual images. A successful receipt never implies visual acceptance.

With nonzero preview, new packages embed a Cycles render of a factory UV sphere. Cold inspection reads it back and includes renamed-UV near/far views. The default is eight entries per engine. With `studio.proof` expect more depending on displacement, axial projections and the tangent field. Match by engine and view. Old packages can still be verified without a thumbnail.

For the parameter contract and tested commands see the [relief and reuse guide](../../../skills/blender-material-authoring/references/tile-relief.md). Keep full +Y normal and full height. For displacement supply a 16-bit low-frequency map and its residual normal via maps, or request a wrapped split with `relief.split_sigma_px` in material, projection or maps mode. Inspect `cold.relief_check` for folded or inconsistent signals. The ideal planar recomposition measures source data at unit strength. It cannot predict shading on a subdivided receiver. Meter-based displacement, optional independent coat normal, anisotropy tangent, subsurface scale, mapping and optional local XY ends are part of the material recipe. The temporary witness and lighting stay outside the library.

Run [tile_variant.py](../../../skills/blender-material-authoring/scripts/tile_variant.py) against a trusted manifest and colocated PNG files to prepare a new maps request. Profiles are saved settings, neutral active UV at physical scale, and active UV without displacement. Each variant must pass a fresh production and independent visual review. Never reuse a custom preview as evidence of the technical state of a replacement package.

Optional independent microrelief in maps mode requires relief, a roughness texture and no turned ends. Pair `maps.microheight` (a repeating 16-bit grayscale PNG) with `micro`, for example `{"resolution":[2048,1024],"repeat":9,"depth_m":0.000207,"coat_depth_m":0,"roughness":[0.14,0.54],"minimum":0.19}`. Each side is 64–4096 pixels and repeat is an integer from 1 to 64. The primary normal feeds one final Bump, with distance in metres multiplied by units_per_metre. Positive coat depth requires a coat normal path. Both paths use the base roughness to smoothstep from minimum to 1. The cap and side use the same transition as displacement. Recomposition diagnostics concern the primary field. Check the extra frequency separately at grazing incidence, near and far. Proof views retain microheight except for macro_only. The flat profile of tile_variant removes it along with displacement, while the saved and uv profiles preserve it.

Use --strict-inputs on material or projection to stop before baking when Principled inputs would be lost. With preview enabled, --rebuild-check performs a second production and cold load from the maps, writes comparison.json beside receipt.json and returns comparison.views. The comparison is per engine in RGB8. Edge and low-frequency evidence is in cold.triage. See the [worked examples](../../../skills/blender-material-authoring/references/periodic-workshop.md) for limits and controls.

The advisory joint_bands list groups multiple maps sharing an axis and dominant low frequency. This does not establish phase alignment. With nonzero preview, crops contains unfiltered 64 px patches centred across the worst local jumps. Inspect the full maps for coherent shifts and corner cases.

Supply the raw file digest for `--expected-sha256`. The receipt's `source_request_sha256` covers the sorted, compact JSON request. Compare renders within each engine. New `comparison.views` rows include the first worst RGB8 position in top-left coordinates, the affected channels, both RGB triplets and the number of pixels with any channel difference greater than eight. Texture diagnostics and the reconstruction angle report use bottom-left coordinates.

New relief recipes carry `full_precision: true`. The packed displacement image has GPU half precision disabled to preserve smooth gradients in EEVEE. Cold verification reports `displacement_gpu_half_precision`, including the actual state of older unmarked packages. File depth stays at 16 bits. For turned finishes without displacement, `end_projection.turn_radius` requires an anisotropy map and `tangent` set to `RADIAL_Z`. This option blends the same periodic images at the ends and rotates the tangent field. For directional pores, `end_projection.turn_sampling` may use `DUAL` for two complementary samples. Existing recipes default to `SINGLE`. Both modes use the UV profile for straight stock.
