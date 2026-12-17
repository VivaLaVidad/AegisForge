# Phase 6 — 双游戏与跨游戏自动化测试及 UE 5.9 实机验收证据

## 1. Phase 6 新增专项测试（严格不重复计入旧阶段测试）

- **新增测试文件**：`tests/test_phase6_dual_game_and_aigc_production.py`
- **新增测试数量**：**5 项（5 passed, 0 failed, 0 skipped）**
  1. `test_p6_01_agent_production_trace_remediation_and_v2_release_integrity`：核验 Agent 5 节点溯源、`DASH_COOLDOWN_TOO_FAST:0.6` 拦截返工、多帧表 QA 与 `nw_rel_v2_shadow_yaksha` 全文件 SHA-256。
  2. `test_p6_02_nightwatch_action_state_machine_3hit_combo_pillar_collision_and_seal_gate`：核验三段连击状态机、闪避状态互斥、石柱挡弹幕与结界门未解封物理阻挡。
  3. `test_p6_03_nightwatch_shadow_yaksha_pillar_stun_relics_and_reset`：核验 Agent 新产`影刃夜叉`撞柱眩晕机制、3 种法器实效（含玄铁护心镜挡伤）与重开清零。
  4. `test_p6_04_wuxing_phase6_three_builds_blood_moon_counterplay_and_map_nodes`：核验《五行铸剑》金/火/木水三流派联动、水系镇压黑山老妖血月回血与 4 类地图节点真实后果。
  5. `test_p6_05_ue5_phase6_assets_and_audio_exist_on_disk`：核验 UE 5.9 `Content/NightWatch/` 中多帧表、地面材质、8 项 `SFX_NW_*.uasset` 与 `L_NightWatch_Alley.umap` 全部落盘。
- **联合回归验证**：与 Phase 4C（5 项）、Phase 4B（13 项）联合复跑，共 **`23 passed in 0.61s`**（0 failed, 0 skipped）。

## 2. UE 5.9 D3D12 实机 GUI PIE 验收证据（《夜巡司：百鬼档案》）

- **执行模式**：`UE5_INTERACTIVE_GUI_PIE_D3D12_EVENT_DRIVEN`（`human_playtest_performed = false`，由自动化驱动在真实 UE 5.9 PIE 中调用 `NightWatchRuntime` 真实状态机接口，不等同于真人键鼠试玩）
- **证据文件**：`artifacts/phase6/phase6_nightwatch_gui_pie_evidence.json`
- **引擎版本**：`5.9.0-61469031+++UE5+Release-5.9`
- **运行结果**：`status = PASSED`，耗时 `6.74s`，4/4 里程碑全绿：
  1. `v2_release_and_assets_loaded`：`nw_rel_v2_shadow_yaksha`、`T_NW_HeroSheet`、`T_NW_ShadowYakshaSheet`、`T_NW_AlleyGround`、`sfx_loaded=8`，初始生成 3 妖魔（含 `NW_ENM_ShadowYaksha`）。
  2. `combo_relic_dodge_and_gate_unlock`：三段连击 `combo_step=3`、装备 `REL_BRONZE_BELL`、闪避通过、3 线索破除结界门 `seal_gate_open=true` 并召唤区域 Boss。
  3. `boss_phase2_summon_and_victory`：Boss 二阶段触发 `boss_phase2=true`、唤出怨灵护卫 `boss_summoned_guard=true`、击杀进入 `VICTORY`（`soul_shards=19`）。
  4. `clean_reset_verified`：`reset_run()` 完整复位状态为 `EXPLORE`、`seal_gate_open=false`、`soul_shards=0`。
- **纯 UE 5.9 GPU 实机截屏**：
  - `artifacts/phase6/screenshots/01_p6_nightwatch_alley_pillars_yaksha.png`（青石板夜巷、4 石柱、红色东侧结界门、主角 4×2 帧表、Agent 新产影刃夜叉 4×1 帧表）
  - `artifacts/phase6/screenshots/02_p6_nightwatch_boss_phase2_relics.png`（结界门开启、装备 `REL_BRONZE_BELL`、Boss 二阶段双环预警与召唤护卫）

## 3. 诚实限制与最终裁决

- **最终裁决**：**`PASS WITH LIMITATIONS`**
- **未完成/待办项**：
  1. 两款游戏均尚未完成真人键鼠试玩验收（`HUMAN_PLAYTESTED = NOT_VERIFIED`）。
  2. 《夜巡司》当前采用 UE 5.9 PIE + 同步 3D 场景 Actor + HUD 多帧 Sprite Sheet 渲染方案，尚未替换为完整 3D 骨骼角色与 `CharacterMovementComponent`。
  3. 无真人美术/策划秒表对照基线，故未主张任何提效百分比。
