# Phase 9 — 《五行铸剑》游戏品质与 UE 5.9 实机验收证据

## 1. Phase 9 新增专项测试（严格不重复计入旧阶段数量）

- **测试文件**：`tests/test_phase9_wuxing_product_refinement.py`（**新增 4 项，4 passed, 0 failed, 0 skipped**）
  1. `test_p9_01_ai_balance_analyst_and_immutable_rel_p9_premium_v1`：核验 AI Balance Analyst 诊断、`SHIELD_OUT_OF_RANGE:99` 拦截、`rel_p9_premium_v1` 全文件 SHA-256 及默认 `active_release.json` 零改动。
  2. `test_p9_02_cjk_text_wrapping_prevents_card_and_tooltip_overflow`：核验 `_wrap_cjk_lines()` 按 CJK=2/ASCII=1 视觉宽度严格断行不溢出。
  3. `test_p9_03_earth_thorns_counterplay_triggers_with_shield_threshold`：核验土系护盾 `>= 8` 触发 `+4` 荆棘反伤与遥测计数。
  4. `test_p9_04_ue5_phase9_chapter3_backdrop_and_6_audio_tracks_on_disk`：核验 `T_BG_DeepMountainMist.uasset`、`MI_BG_DeepMountainMist.uasset` 及 6 项新增音频 `.uasset` 全部落盘 UE 5.9。
- **联合回归**：Phase 9（4 项）+ Phase 4C（5 项）+ Phase 4B（13 项）共 **`22 passed in 0.59s`**（0 failed, 0 skipped）。

## 2. UE 5.9 D3D12 GUI PIE 实机验收证据

- **执行模式**：`UE5_INTERACTIVE_GUI_PIE_D3D12_EVENT_DRIVEN`（`human_playtest_performed = false`）
- **证据文件**：`artifacts/phase9/phase9_wuxing_gui_pie_evidence.json`
- **结果**：`status = PASSED`，耗时 `8.12s`，4/4 里程碑全绿：
  1. `clean_product_hud_no_dev_leaks`：`dev_overlay_enabled=false`, `phase="PLAYER_TURN"`, `hand_size=5`。
  2. `natural_card_play_and_hover_tooltip_shot`：`played_ok=true`（真实出牌并截屏）。
  3. `roguelike_map_nodes_and_earth_thorns`：`route_nodes_resolved=2`, `hero_thorns=4`。
  4. `boss_phase2_clean_hud_and_reset`：明确标注为定向跳转第 5 波检验 Boss 界面与护盾光环，不冒充完整自然通关。
- **纯 UE 5.9 D3D12 GPU 实机截屏**：
  - `artifacts/phase9/screenshots/01_p9_redesigned_clean_combat_hud.png`（重制后清爽战斗 HUD、零溢出手牌、右上工具条、隐藏违和宝箱、双敌安全区显示）
  - `artifacts/phase9/screenshots/02_p9_redesigned_boss_phase2_hud.png`（第 5 波黑山老妖战、八卦护盾光环、`玄土厚载! +4荆棘反伤` 飘字与清爽 5 卡手牌）

## 3. 诚实限制与最终裁决：`PASS WITH LIMITATIONS`

1. **真人试玩状态**：`HUMAN_PLAYTESTED = NOT_VERIFIED`（尚未组织 3 名不了解内部实现的玩家完成独立试玩记录）。
2. **完整自然 10 层无跳转 PIE**：本轮 PIE 实机验收对第 5 波 Boss 界面使用了定向跳转 `_start_wave(4)`（已明确披露），尚待后续补跑一次不跳转的完整 10 层自然通关录像。
3. **第 3 套背景来源**：因 Nano Banana 遇临时 HTTP 429 额度限制，采用原创 Nano Banana 底图调色派生，待额度恢复后可一键替换为全新原生深山妖境工笔原画。
