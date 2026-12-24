---
name: ue5-aegisforge-guardrails
description: UE 5.9 Zero-C++ Python guardrails for AegisForge — Read-before-Write hashing & AssetRegistry dependency checks, GameThread serialization, zero silent failures, and crisp StudioInk UI texture rules.
license: MIT / Apache-2.0 (incorporates patterns from ibrews/ue5-mcp [MIT] and anthropics/skills [Apache-2.0])
---

# UE 5.9 AegisForge Engineering Guardrails

> Progressive-disclosure skill compliant with `agentskills.io` (`https://github.com/anthropics/skills`, Apache-2.0).
> Incorporates UE5 operational safety rules from `https://github.com/ibrews/ue5-mcp` (MIT License).

## 1. Read-before-Write & Dependency Safety
- **Hash Precheck**: Before any UE5 PIE run, asset import, or stage script, compute and record SHA-256 of `L_LanruoCourtyard_VS.umap` and `L_RiftTable_Main.umap`.
- **Dependency Dump First**: Before moving, renaming, or deleting any `/Game/UI/StudioInk/` or `/Game/Audio/BGM/` asset, run `scripts/dump_ue_asset_deps.py` via `UnrealEditor-Cmd.exe -nullrhi` and inspect `artifacts/phase_d4/ue_asset_deps.json` (`AssetRegistry.get_referencers` / `get_dependencies`).
- **Zero Dirty `.umap` Saves**: Never save `.umap` files during automated PIE audits (`AEGISFORGE_PIE_AUDIT=1` disables autosave). Never rewrite `map_baseline.json` to mask accidental map saves.

## 2. UE 5.9 Zero-C++ & GameThread Discipline
- **Single-Queue GameThread**: Serialize all Unreal Editor writes, asset imports, and PIE runs. Parallelize pure-Python simulation, texture baking, and offline audits only.
- **No C++ Plugins / No Forward Renderer**: Keep Zero-C++ mode (Python + Blueprint + UMG/Slate) and Deferred Renderer to avoid UE 5.9.0 Forward flickering regressions.
- **Niagara Template-First**: Clone/parameterize existing Niagara templates instead of building emitters from scratch in Python.
- **Prefer Native UE 5.9 MCP**: Route live editor introspection through UE 5.9 built-in HTTP MCP (`http://127.0.0.1:8000/mcp` in `ue5_rift_echoes/.mcp.json`) rather than deprecated third-party C++ MCP forks.

## 3. Python Runtime & Canvas Hygiene
- **Zero Silent Failures**: Never write `except Exception: pass` on UI, texture, audio, or gameplay loads; log `[REAL_RUNTIME_ERROR]` explicitly.
- **No Scale-Variable Shadowing**: Inside HUD `receive_draw_hud`, reserve `s = ui_scale(h)`. Never use `for s in range(...)` inside sub-loops (caused 17x HUD blowup in `FC-004`).
- **Canvas Rotation Discipline**: Reset or isolate `draw_texture` rotation (`0.0` for HUD elements) so rotated VFX never pollute subsequent UI draw calls.
- **No Missing-Glyph Boxes or English Bleed**: Ban `□`, raw emojis, and English `BREAK` in Chinese HUD banners; verify via automated pytest string guard.

## 4. StudioInk UI Texture Compression Standard
- Every UI PNG imported into `/Game/UI/StudioInk/` MUST enforce:
  - `compression_settings`: UI 2D lossless (`TC_EDITOR_ICON` enum value `7` in UE 5.9 Python bindings)
  - `mip_gen_settings`: `TMGS_NO_MIPMAPS` (`13`)
  - `lod_group`: `TEXTUREGROUP_UI`, `never_stream = True`, `srgb = True`
- Verify `artifacts/phase_d4/studio_ui_import.json` reports `errors == []` after every re-import.
