# Contributing to Surface

Keep the original input read-only and use a new job directory. Do not commit Blender scenes, private paths, service keys, generated binaries, caches or local receipts. Use synthetic inputs and document untested scope.

Run the following from PowerShell 7 on Windows x64 with the documented build tools. The Python test suite uses NumPy. The optional skill image checker uses Pillow.

```powershell
./build.ps1 -Test
python -B scripts/check_wiki.py
python -B scripts/build_release.py --output dist
python -B scripts/build_release.py --output dist --verify
Push-Location tools
python -B -m unittest discover -s blenderctl/tests -v
python -B -m unittest surface_workflow.tests.test_delivery surface_workflow.tests.test_evaluated surface_workflow.tests.test_inspection_pair surface_workflow.tests.test_strokes surface_workflow.exchange.tests.test_bump surface_workflow.exchange.tests.test_sheen
python -B -m unittest discover -s surface_workflow/tests -t . -p "test_ti*.py"
Pop-Location
```

Changes to the renderer or host bindings also require a real Blender run. Use [the fixture walkthrough](tools/surface_workflow/README.md#从头跑一次), open the output independently and compare the affected views. Preserve GPL-3.0-or-later notices.

For part editing, set `SURFACE_BLENDER` and run `python -B scripts/example_author.py --exercise`. Check that both edge samples change, no protected pixels change and the restored manifest matches the original. For content packs, run `./scripts/example_tile.ps1` with a working graphics context and review the paired renders.
