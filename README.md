# Surface Workflow 0.10.0

[中文使用说明](README.zh-CN.md) · [Material skill](skills/blender-material-authoring/SKILL.md) · [Technical scope](docs/VERIFICATION.md) · [Craft Wiki](docs/wiki/README.md)

Author editable Blender materials from registered textures, procedural fields, or a mixture of both. The CLI creates candidates in a separate job directory. It supports mask strokes, revision checks, multi-slot map exchange and paired Cycles / EEVEE review. Artists and agents choose the design, inspect real renders and decide whether to accept a candidate.

## Choose a package

| Goal | What to use |
| --- | --- |
| Create and revise materials | This repository at [surface-v0.10.0](https://github.com/tsist/blender-material-workflow/releases/tag/surface-v0.10.0). Build the Rust tools below. |
| Guide an agent | [blender-material-authoring](skills/README.md) or the separate skill ZIP. Its UV handoff card covers layout requirements and returns. |
| Inspect an existing material from Blender | The extension provides a local material browser, scalar controls, PNG export and `surface_audit`. Use your own trusted pack or build the example below. |

## Windows x64 quick start

Use PowerShell 7, Python 3.12 or 3.13 on PATH, Rust MSVC with edition 2024 support (tested with 1.100.1), Visual Studio C++ build tools and Windows SDK. Provide Blender 5.3.0 build `02f0899d78e3`. EEVEE needs a working graphics context. The first build uses Cargo's locked dependencies. Use `-Offline` with an existing cache.

```powershell
# From this checkout. Use the absolute path to your trusted Blender build.
$env:SURFACE_BLENDER = 'C:\Blender53\blender.exe'
./build.ps1 -Test
./blenderctl.ps1 discover --product surface --actions --limit 100
./blenderctl.ps1 surface describe
./blenderctl.ps1 surface inspect --help
```

The default executable location is `runtime/blender/releases/5.3.0/blender-5.3.0-windows-x64/blender.exe` relative to this checkout. Discovery shows the configured path. A Blender operation checks the actual host. Keep generated files in a fresh local directory. See the [complete synthetic example](tools/surface_workflow/README.md#从头跑一次), [inspection guide](tools/surface_workflow/inspection/README.md) and [map exchange](tools/surface_workflow/exchange/ASSEMBLY.md).

## Edit a part across a tile seam

![The selected orange disk repeats across the seam in Blender's 3 × 3 preview.](docs/images/enamel-selection.png)

Install and enable `surface_workflow-0.10.0.zip` in Blender. The extension provides the picker. For preview and generation, build the matching checkout above and select its trusted local launcher. In the same PowerShell session, run

```powershell
python -B scripts/example_author.py
& $env:SURFACE_BLENDER
```

1. Open the printed `author.blend`. In the 3D View press N and open **Surface → 当前创作材质**. Pick **Orange disk** by name or click either half of the disk in **在图上点选**. Press R for a 3 × 3 view.
2. Turn off **显示此层**. Choose a separate work folder and this checkout's `blenderctl.ps1`. Keep the same folder for subsequent edits. Click **高亮并检查范围** and **放大检查选区** to check both edges.
3. Choose **按此范围生成独立候选**. Open the new file separately. The ivory wave should run through the former disk. To restore the disk, select it by name in the new file and re-enable it. **找回最新** retrieves the latest candidate path.

Run `python -B scripts/example_author.py --exercise` for an automated hide-and-restore check in a fresh folder. Each candidate includes a complete set of maps, a manifest and `USAGE.md`. Edits affect every repeat of a part. They require registered layers and the original surface underneath. Flattened materials retain their existing controls. See the [authoring contract](tools/surface_workflow/tiling/author/README.md).

## Create a tile and try it in Blender

Run `./scripts/example_tile.ps1` from the checkout after building. This example uses NumPy, writes a new 512 × 256 synthetic filament sample, checks two renderers and makes a small local pack. It does not install the extension or change your preferences.

Install `surface_workflow-0.10.0.zip` from disk in Blender, open the 3D View sidebar with N, choose **Surface → 内置材质库**, and select the printed pack directory. Choose **只追加** to append a material or **应用到活动槽** to replace the active slot on a selected mesh. Select the material, adjust a scalar and export the current maps into a fresh directory. The extension also works with compatible packed materials appended independently. The six production assets and their references are not distributed.

For a persistent local pack, use `datafiles/surface_workflow/builtin_library` under Blender's user directory. For isolated CLI jobs set `SURFACE_BUILTIN_LIBRARY` to the trusted folder containing `index.json`. See [tile inputs](tools/surface_workflow/tiling/README.md), [material checks](skills/blender-material-authoring/references/material-evidence.md) and [editable exports and Arnold](skills/blender-material-authoring/references/finish-and-receive.md).

## Compatibility

Surface uses a new extension ID, `surface_workflow`, and its own version series. Keep old projects and job records with their matching tools. Earlier Material Workflow source is preserved at [the pre-transition commit](https://github.com/tsist/blender-material-workflow/tree/e33aea80c414f10c4270411995445d612dd472dd) and [earlier releases](https://github.com/tsist/blender-material-workflow/releases/tag/v0.7.2). The archived craft Wiki includes older command examples. Use the current skill and `surface describe` for the supported interface.

This checkout ships a Surface-only launcher and static inspection renderer. Keep it separate from a full blenderctl workspace. UV editing, external image generation, asset publication and general-purpose rendering belong to separate tools. Native materials remain editable without this extension. Standard exchange targets opaque, single-tile, supported static meshes with named UVs. Test target-engine behavior independently.

GPL-3.0-or-later. See [license](LICENSE) and [notices](THIRD_PARTY_NOTICES.md).
