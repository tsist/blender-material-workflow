# Changelog

## Surface Workflow 0.9.0 · 2026-12-22

- Add single-period baking, high-to-tile projection, map reconstruction and independent material checks.
- Add the Blender sidebar for trusted packs, controlled edits and current-state texture export.
- Ship 32 Surface actions. New commands are `tile-bake`, `tile-finish`, `tile-direction` and `tile-retrieve`.
- Add a synthetic pack walkthrough, same-version checks and a portable authoring skill covering six production cases, Arnold handoff and material retrieval.

## Surface Workflow 0.8.0 · 2026-12-18

- Start the surface_workflow product line with a Rust core, editable native nodes and 28 synchronous actions.
- Add the standalone Windows launcher, locked builds, static paired inspection, public material skill and UV handoff guide.
- Preserve the craft Wiki. Earlier Material Workflow sources, skill suite and releases remain in Git history. See [migration notes](README.md#compatibility).

## Repository-only release of 0.7.0 and skills 0.2.0 — 2026-10-06

- Create a separate GitHub repository and publish existing plugin/skill packages together.
- Restore original runtime modules, Blender manifest and all skill files byte-for-byte from the existing public commit.
- Withdraw the prior submodule and version-change implementation after user clarification. No new software functionality or dependency architecture is introduced.
