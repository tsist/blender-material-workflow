# Surface Workflow 0.9.0

[中文使用说明](README.zh-CN.md) · [Material skill](skills/blender-material-authoring/SKILL.md) · [Technical scope](docs/VERIFICATION.md) · [Craft Wiki](docs/wiki/README.md)

Author editable Blender materials from registered textures, procedural fields, or a mixture of both. The CLI creates candidates in a separate job directory. It supports mask strokes, revision checks, multi-slot map exchange and paired Cycles / EEVEE review. Artists and agents choose the design, inspect real renders and decide whether to accept a candidate.

## Choose a package

| Goal | What to use |
| --- | --- |
| Create and revise materials | This repository at [surface-v0.9.0](https://github.com/tsist/blender-material-workflow/releases/tag/surface-v0.9.0). Build the Rust tools below. |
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

## Create a tile and try it in Blender

Run `./scripts/example_tile.ps1` from the checkout after building. This example uses NumPy, writes a new 512 × 256 synthetic filament sample, checks two renderers and makes a small local pack. It does not install the extension or change your preferences.

Install `surface_workflow-0.9.0.zip` from disk in Blender, open the 3D View sidebar with N, choose **Surface → 内置材质库**, and select the printed pack directory. Choose **只追加** to append a material or **应用到活动槽** to replace the active slot on a selected mesh. Select the material, adjust a scalar and export the current maps into a fresh directory. The extension also works with compatible packed materials appended independently. The six production assets and their references are not distributed.

For a persistent local pack, use `datafiles/surface_workflow/builtin_library` under Blender's user directory. For isolated CLI jobs set `SURFACE_BUILTIN_LIBRARY` to the trusted folder containing `index.json`. See [tile inputs](tools/surface_workflow/tiling/README.md), [material checks](skills/blender-material-authoring/references/material-evidence.md) and [editable exports and Arnold](skills/blender-material-authoring/references/finish-and-receive.md).

## Compatibility

Surface uses a new extension ID, `surface_workflow`, and its own version series. Keep old projects and job records with their matching tools. Earlier Material Workflow source is preserved at [the pre-transition commit](https://github.com/tsist/blender-material-workflow/tree/e33aea80c414f10c4270411995445d612dd472dd) and [earlier releases](https://github.com/tsist/blender-material-workflow/releases/tag/v0.7.2). The archived craft Wiki includes older command examples. Use the current skill and `surface describe` for the supported interface.

This checkout ships a Surface-only launcher and static inspection renderer. Keep it separate from a full blenderctl workspace. UV editing, external image generation, asset publication and general-purpose rendering belong to separate tools. Native materials remain editable without this extension. Standard exchange targets opaque, single-tile, supported static meshes with named UVs. Test target-engine behavior independently.

GPL-3.0-or-later. See [license](LICENSE) and [notices](THIRD_PARTY_NOTICES.md).

## Blender 5.3 extension on Linux x86_64

Start with `./blenderctl discover --product surface --actions`. [Public Linux commands, examples and host limits](docs/LINUX-CLI.md).

Build the same installable ZIP with `python3 scripts/build_release.py --output dist`.
Install it from disk in Blender, then use **Surface → 内置材质库** with a trusted
local content pack. Direct absolute POSIX paths work, including spaces and Unicode.
The pack stays untouched. Each appended source is copied to a temporary private
directory, verified against the index, loaded from that exact copy, and removed.
The source must be a regular file no larger than 2 GiB. Keep that much temporary
disk space available. Reusing an existing material preserves local edits.

Run `python3 -B scripts/linux_extension/test_catalog.py -v` and
`python3 -B scripts/linux_extension/smoke.py --blender /absolute/path/to/blender`
to repeat the package, operator, saved material and cold-reopen checks without a
viewport or a production file. These checks do **not** qualify the Windows-only
offline job runner, Rust authoring/build, rendering, projection baking or exchange.

The catalog index and optional thumbnails are also opened from bounded private copies on Linux (8 MiB each, at most 128 thumbnails / 64 MiB per refresh).

The separate [Linux native tools and new-material guide](scripts/linux_native/README.md)
provides locked Rust builds, a restricted new standalone material workflow, and
data-only tile variant requests. It does not enable the Windows job runner or
existing-project projection/finish/retrieve.
