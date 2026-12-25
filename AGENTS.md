# AGENTS.md — AegisForge Project Navigation & Engineering Redlines

> Single-page operational guide for coding agents (`<= 120` lines). Keep details in `.agent/skills/` (progressive disclosure).

## 1. Project Identity
- **Game**: 《聊斋志异·五行铸剑》(AegisForge / Rift Echoes) — UE 5.9 Zero-C++ 2.5D Song-ink deckbuilder + offline neuro-symbolic AI balance & observability platform.
- **Hardware Envelope**: Windows 11, RTX 3060 Laptop 6GB VRAM, Python 3.12 (backend) / UE 5.9 embedded Python 3.13 (client). Always run `python` (never `python3`).

## 2. Core Directory Map (Single Source of Truth)
- `apps/liaozhai_combat_kernel/resolver.py` & `sword_forge.py` — Deterministic Wu-Xing + Four-Slot Sword Forge kernel (60FPS runtime truth; **protected**, do not break).
- `apps/forge_backend/main.py` — FastAPI server hosting `/monitor`, `/studio`, `/play`, and `/api/telemetry/*` (incl. `designer-balance`, `qa-gates`, `export/otel`).
- `apps/forge_backend/static/monitor/index.html` — Enterprise Brain Monitor SPA (6 views + 4×5 heatmap + QA gates + Compact 90s Demo Mode).
- `apps/forge_backend/agents/phase14_balance_agent.py` — `LLMBalanceReflexionRunner` + 6 static gates + Tier-2 invariants.
- `apps/forge_backend/game_data/release/` — Immutable SHA-256 `ContentReleaseManager` snapshots (`data/releases/`).
- `ue5_rift_echoes/Plugins/AegisForgeTools/Content/Python/aegis_tools/rift_table_game.py` — Native UE 5.9 PIE game & HUD runtime.
- `ue5_rift_echoes/Plugins/AegisForgeTools/Content/Python/aegis_tools/rift_game/presentation.py` — Responsive 16:9 card/plaque layout & semantic phrase wrapping.
- `ue5_rift_echoes/Content/RiftTable/Maps/L_LanruoCourtyard_VS.umap` — Main playable vertical-slice map.
- `failure_cases/` — 10 real postmortem cases (`FC-001`..`FC-010`) backed by logs/traces.

## 3. Non-Negotiable Redlines
1. **Zero-C++ & Deferred Renderer**: Never add C++ plugins and never switch UE 5.9 to Forward Renderer.
2. **6GB VRAM Discipline**: Never run `pytest` in parallel with PIE GPU sampling; never deploy >6GB local 3D/diffusion weights.
3. **Protected Assets & Zero Dirty `.umap` Saves**: Never modify frozen `.umap` files, `resolver.py`, `sword_forge.py`, `data/releases/active_release.json`, `release_manager.py`, or `runtime_release_adapter.py` without explicit authorization; verify full SHA-256 before & after.
4. **Evidence Truthfulness**: Never package offline CPython adapter tests as UE5 Runtime PASS, never package UE5 Layer C headless load as Layer D/E/F, never package Mock/Fake providers as Real Cloud LLM, and keep `HUMAN_PLAYTESTED` strictly synced with `docs/playtest/playtest_sessions.json` (currently `VERIFIED, n=3`; never claim `VERIFIED` without >=3 real participant logs).
5. **Zero Silent Failures & Zero Secret Leaks**: Never write `except: pass` on UI/audio/asset/state loads; read API keys strictly from `.env`. Never commit/merge/push or run destructive git commands without explicit user approval.
6. **Harness State & Budget Safety**: Ordinary entrypoints must never overwrite `UNKNOWN_PENDING_RECONCILIATION`; `BILLING_UNKNOWN_HELD` must never auto-release or auto-retry; CLI `run_unified_balance_loop.py` defaults to `--approval-mode pending`.

## 4. Standard Commands
```powershell
# Full regression via Context-Offloading wrapper (3-line PASS summary, full log on disk)
python scripts/run_guarded_cmd.py --tag pytest_all -- python -m pytest tests/ -q --tb=short

# Launch Brain Monitor + UE 5.9 16:9 Live Play
dist\Launch_WuXing_Demo.bat

# Re-bake 4x StudioInk UI textures (default procedural; optional --provider recraft)
python scripts/generate_d4_studio_ui_atlas.py --provider studio_procedural

# Run real cloud qwen3.7-plus pass^3 stability & Cost-per-Task eval (8 cases x 3 rounds)
python scripts/eval_pass_k_stability.py

# Headless Playwright verification of live Brain Monitor (/monitor)
python scripts/verify_monitor_playwright.py

# Run Phase D5 400-game CRN designer balance telemetry & SpireBench diagnostics
python scripts/phase_d5_balance_telemetry.py

# Run UE 5.9 Rule-Driven Asset Validator + Zero-LLM PNG QA Gate + 12-Fault SSIM Gate
& "D:\Epic Games\UE_5.9\Engine\Binaries\Win64\UnrealEditor-Cmd.exe" "ue5_rift_echoes\RiftEchoes.uproject" -run=pythonscript -script="scripts\ue_asset_validator.py" -unattended -nop4 -nosplash -nullrhi
python scripts/asset_qa_validator.py
python scripts/visual_regression_gate.py

# Read-only UE 5.9 AssetRegistry dependency snapshot (before modifying /Game/ assets)
& "D:\Epic Games\UE_5.9\Engine\Binaries\Win64\UnrealEditor-Cmd.exe" "ue5_rift_echoes\RiftEchoes.uproject" -run=pythonscript -script="scripts\dump_ue_asset_deps.py" -unattended -nop4 -nosplash -nullrhi

# Win64 packaging boundary audit / Cook check
powershell -ExecutionPolicy Bypass -File scripts/package_win64_demo.ps1 -AuditOnly
```

## 5. Progressive-Disclosure Skills (`.agent/skills/`)
Load ONLY the skill relevant to your current subtask:
- `.agent/skills/ue5-aegisforge-guardrails/SKILL.md` — UE 5.9 Read-before-Write, GameThread serialization, Canvas hygiene, UI2D texture import rules.
- `.agent/skills/aegisforge-visual-qa/SKILL.md` — True 16:9 PIE pixel/bounds QA and isolated low-token Playwright verification.

## 6. MCP & Observability Topology
- Live UE5 MCP: UE 5.9 native HTTP MCP (`http://127.0.0.1:8000/mcp`) + `aegisforge-governance-mcp` (`ue5_rift_echoes/.mcp.json`).
- Telemetry APIs: `/api/telemetry/{dashboard-summary,balance-traces,fun-metrics,designer-balance,qa-gates,releases,evolution,failure-cases,pass-k,export/otel}`.
