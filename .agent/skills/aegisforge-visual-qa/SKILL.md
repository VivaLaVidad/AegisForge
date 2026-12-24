---
name: aegisforge-visual-qa
description: True 16:9 UE 5.9 PIE pixel/geometry QA and low-token Playwright Chromium verification for Brain Monitor (/monitor).
license: Apache-2.0 (aligns with anthropics/skills and microsoft/playwright-mcp security guidelines)
---

# AegisForge Visual & Monitor QA Skill

> Progressive-disclosure skill compliant with `agentskills.io` (`https://github.com/anthropics/skills`, Apache-2.0)
> and `https://github.com/microsoft/playwright-mcp` (Apache-2.0) low-token / isolated browser safety rules.

## 1. UE 5.9 True 16:9 Visual QA
- **Exact Aspect Lock**: Enforce floating PIE window `1600×900` (`abs(w - 1600) <= 16`, `abs(h - 900) <= 16`, `abs(w/h - 16/9) <= 0.03`). Never accept square-ish (`1606×1268`) captures as 16:9.
- **Exclusive GPU Discipline**: Never run `pytest` in parallel while collecting PIE FPS and `nvidia-smi` VRAM baselines.
- **Automated + Visual Pixel Audit**:
  1. Run `python scripts/audit_phase_d4_screenshots.py` to check `max_purple_void_ratio == 0.0`, `wave5_6card_hand_audit.zero_overlap == true`, `all_bounds_clean == true`, 3-track BGM (`max_active_bgm_count == 1`), non-empty pentatonic `sfx_log_tail`, `real_runtime_error_count == 0`, and `log_script_error_count == 0`.
  2. Visually inspect all 4 PNGs (`d4_01`–`d4_04`) for legibility, card spacing, hollow compass ring halo, and true water tidal VFX peak frame.

## 2. Playwright Brain Monitor Verification (Low-Token & Isolated)
- **Token-Safe Execution**: Prefer direct Playwright Python CLI (`python scripts/verify_monitor_playwright.py`) over mounting persistent Playwright MCP tool schemas (~3.4k+ tokens/turn).
- **MCP Safety Policy (if MCP is ever enabled)**: Require `--isolated` context and explicitly disable `browser_run_code_unsafe` to eliminate RCE surface.
- **Verification Assertions**:
  - Visit live `http://127.0.0.1:8765/monitor`.
  - Traverse all 6 platform views (`brain`, `balance`, `gates`, `releases`, `evolution`, `failures`) plus `Compact / 90s Demo Mode`.
  - Assert `console_errors == 0`, `http_4xx_5xx == 0`, and zero hardcoded mock residuals.
  - Persist `monitor_live_verified.png`, `monitor_demo_compact.png`, and `playwright_monitor_audit.json`.
