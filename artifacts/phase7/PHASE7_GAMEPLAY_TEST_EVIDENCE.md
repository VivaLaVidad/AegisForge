# Phase 7 — 双游戏实机验收与专项测试证据

## 1. Phase 7 新增专项测试（不重复计入旧阶段数量）

- **测试文件**：`tests/test_phase7_native_ue5_and_gameplay.py`（**新增 4 项，4 passed, 0 failed, 0 skipped**）
  1. `test_p7_01_agent_paper_puppet_v3_trace_remediation_and_sha256`：核验 `NW_ENM_PaperPuppet` 5 节点溯源、`CURSE_RADIUS_OUT_OF_RANGE:280.0` 拦截返工、`T_NW_PaperPuppetSheet` 4 帧 QA 与 `nw_rel_v3_paper_puppet` SHA-256。
  2. `test_p7_02_nightwatch_native_character_classes_paper_puppet_curse_and_hitstop`：核验 `NightWatchHeroCharacter`/`NightWatchEnemyCharacter` 继承原生 `unreal.Character`、幽冥纸傀延迟咒阵引爆减速与伤害、近战命中 Hit Stop 与击退。
  3. `test_p7_03_wuxing_anti_snowball_metal_cap_and_telemetry`：核验《五行铸剑》金系碎甲追击每回合 2 次防滚雪球上限与流派遥测。
  4. `test_p7_04_ue5_phase7_3d_alley_assets_and_9_sfx_exist_on_disk`：核验 UE 5.9 磁盘资产（`T_NW_PaperPuppetSheet`、`T_NW_AlleyWall`、`MI_NW_AlleyWall`、`SFX_NW_CurseSeal`、共 9 项 `SFX_NW_*.uasset` 与 `L_NightWatch_Alley.umap`）。
- **联合回归**：Phase 7（4 项）+ Phase 4C（5 项）+ Phase 4B（13 项）联合复跑 **`22 passed in 0.73s`**（0 failed, 0 skipped）。

## 2. UE 5.9 D3D12 原生 3D GUI PIE 实机验收（《夜巡司：百鬼档案》）

- **执行模式**：`UE5_NATIVE_3D_ACHARACTER_GUI_PIE_D3D12`（事件驱动自动化验收，`human_playtest_performed = false`）
- **证据文件**：`artifacts/phase7/phase7_nightwatch_native_pie_evidence.json`
- **结果**：`status = PASSED`，耗时 `6.65s`，4/4 里程碑全绿：
  1. `native_ue5_characters_and_v3_assets_loaded`：`release_id=nw_rel_v3_paper_puppet`、`hero_character=NightWatchHeroCharacter`、4 名初始妖魔（含 `NW_ENM_ShadowYaksha` 与 `NW_ENM_PaperPuppet`）、`sfx_loaded=9`（诚实记录 `enemy_pawns_spawned=0`）。
  2. `native_movement_combo_puppet_curse_and_gate_unlock`：`combo_step=3`、`REL_BRONZE_BELL`、`seal_gate_open=true`、`boss_spawned=true`。
  3. `boss_phase2_summon_and_victory`：`boss_phase2=true`、`boss_summoned_guard=true`、`final_phase=VICTORY`、`soul_shards=19`。
  4. `clean_reset_verified`：`true`。
- **纯 UE 5.9 3D D3D12 GPU 截屏**：
  - `artifacts/phase7/screenshots/01_p7_native_3d_alley_hero_and_puppet.png`（29 个 3D Actor、3D 墙体/窄巷翼墙/石柱、原生 `NightWatchHeroCharacter`、透明 HUD、4 名妖魔含幽冥纸傀）
  - `artifacts/phase7/screenshots/02_p7_native_3d_boss_phase2_combat.png`（东侧结界门破除、幽冥纸傀青色咒阵与首领红色二阶段 AoE 双圈同屏实机渲染）

## 3. 最终裁决：`PASS WITH LIMITATIONS`

- **已验证**：UE 5.9 原生 3D 关卡渲染与 `NightWatchHeroCharacter`、Agent 端到端新妖魔 `nw_rel_v3_paper_puppet`、3 项非静态 AIGC 资产 + 9 项 WAV 音效、《五行铸剑》防滚雪球平衡保护。
- **未完成/限制**：1) 两款游戏 `HUMAN_PLAYTESTED = NOT_VERIFIED`；2) 3D 场景材质受自发光主材质 + 自动曝光影响偏亮，待替换标准 Lit 材质与 PostProcessVolume；3) 敌人原生 `AAIController` 寻路待补充 NavMesh 后启用。
