# Phase 8 — UE 5.9 原生 3D PIE 与专项测试证据

## 1. Phase 8 新增专项测试（严格不重复计入旧阶段数量）

- **新增测试文件**：`tests/test_phase8_game_quality_and_agent_cases.py`（**新增 4 项，4 passed, 0 failed, 0 skipped**）
  1. `test_p8_01_agent_cases_blood_mask_telegraph_fix_and_v4_sha256`：核验 Agent 三大案例、`GUARD_DURATION_OUT_OF_RANGE` 自动返工、影刃夜叉 `0.55s → 0.85s` 预警修改与 `nw_rel_v4_blood_mask` SHA-256。
  2. `test_p8_02_blood_mask_guard_reflect_lantern_shatter_and_3rd_hit_crit`：核验血灯傩面金面格挡近战反伤、镇魂灯 `[E]` 破防与三段斩必暴击。
  3. `test_p8_03_run_quality_telemetry_and_shadow_yaksha_upgraded_telegraph`：核验局内遥测计数与影刃夜叉 `0.85s` 双轨预警配置。
  4. `test_p8_04_ue5_phase8_lit_material_blood_mask_and_10_sfx_on_disk`：核验 `M_NW_LitSurface.uasset`、`T_NW_BloodMaskSheet.uasset`、10 项 `SFX_NW_*.uasset` 与 `L_NightWatch_Alley.umap` 全部落盘。
- **联合回归**：Phase 8（4 项）+ Phase 4C（5 项）+ Phase 4B（13 项）共 **`22 passed in 0.59s`**（0 failed, 0 skipped）。

## 2. UE 5.9 PBR Lit 3D 实机 GUI PIE 验收证据

- **执行模式**：`UE5_PBR_LIT_3D_NATIVE_CHARACTERS_GUI_PIE_D3D12`（事件驱动自动化验收，`human_playtest_performed = false`）
- **证据文件**：`artifacts/phase8/phase8_nightwatch_lit_3d_pie_evidence.json`
- **结果**：`status = PASSED`，耗时 `6.72s`，4/4 里程碑全绿：
  1. `pbr_lit_alley_native_hero_and_enemy_pawns_loaded`：`release_id=nw_rel_v4_blood_mask`、`hero_character=NightWatchHeroCharacter`、**`native_enemy_pawns_spawned=5`**（`AIController0..4`）、6 种妖魔、`sfx_loaded=10`。
  2. `blood_mask_guard_shatter_crit_and_gate_unlock`：`crits_landed=2`、`seal_gate_open=true`、`boss_spawned=true`。
  3. `boss_phase2_victory_and_run_telemetry`：`final_phase=VICTORY`、`soul_shards=22`、`run_telemetry` 完整记录攻击/暴击/闪避/受击来源伤害。
  4. `clean_reset_verified`：`true`。
- **纯 UE 5.9 PBR Lit 3D 实机截屏**：
  - `artifacts/phase8/screenshots/01_p8_pbr_lit_3d_alley_blood_mask.png`（标准 Lit PBR 青石板砖纹地面、暗黑古砖墙与红符、Outliner 实测 `42个Actor` 含 `AIController0..4`、新精英`血灯傩面·赤煞`登场）
  - `artifacts/phase8/screenshots/02_p8_pbr_lit_3d_boss_phase2_combat.png`（`暴击 -38!` 实机飘字、东侧结界开启、Boss 二阶段红圈预警同屏渲染）

## 3. 最终裁决：`PASS WITH LIMITATIONS`

- **已知待优化项**：
  1. 两款游戏 **`HUMAN_PLAYTESTED = NOT_VERIFIED`**，需真人键鼠试玩验证体验；
  2. `NW_AlleyNavMesh` 已摆放但首次进入编辑器提示“需要重建寻路网格体”，在编辑器执行一次 `Build Paths` 即可完成离线 NavMesh 烘焙；
  3. 中央青石板在月光叠加下略偏冷亮，真人试玩后可按体感微调 `NW_Moonlight` 强度（如 `2.2 → 1.3`）。
