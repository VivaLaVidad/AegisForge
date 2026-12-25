# AegisForge Phase 4B.1 测试与实机验证证据 (`PHASE4B_TEST_EVIDENCE.md`)

> 严格分层：Python 单元测试/集成测试 ≠ 战斗仿真 ≠ UE 5.9 实机 GUI PIE ≠ 真人试玩（当前 `HUMAN_PLAYTESTED = NOT_VERIFIED`）。

## 1. Python 自动化测试（`UNIT_TESTED / INTEGRATION_TESTED`）
- 命令：`python -m pytest tests/test_phase4b_tutorial_rebalance_and_dynamic_hud.py -v --tb=short`
- 结果：**`13 passed in 0.49s`（0 failed, 0 skipped）**
- 新增防回归覆盖：
  - `test_p4b_regression_t4_highlight_never_crashes_across_all_stages`（T0–T5 全阶段高亮安全）
  - `test_p4b_regression_offline_dual_card_fusion_synthesizes_valid_card`（预览、扣 1 费、每战限 1 次、禁二次熔炼、不复制 `master_deck`、攻≤22/盾≤18）
  - `test_p4b_regression_backpack_pills_and_map_preview_work_in_combat`（满血拒服回春丹、护心符+14盾、引灵散+1能抽2、非己方回合拦截、新局重置）
  - `test_p4b_enemy_differentiation_heavy_charge_and_curse_paper_multi_turn`（多回合手牌不消失、`画皮恶鬼 HEAVY` 与 `阴司纸人童 CURSE_PAPER` 塞冥纸）

## 2. 六策略配对 CRN 仿真（真实 `RiftTableRuntime`，720 局，非真人胜率）
- 数据源：`artifacts/phase4/phase4b/six_policy_crn_results.json`（种子 `20260401..20260460`，`N=60`/策略）

| 策略 Bot | M1 胜率 | Phase 4B.1 胜率 (95% CI) | 配对 Δ | 均回合 | 五行触发率 |
|---|---:|---:|---:|---:|---:|
| `random_bot` | 100.0% | **13.3%** (6.9–24.2%) | **-86.7%** | 13.8 | 19.1% |
| `greedy_attack_bot` | 100.0% | **35.0%** (24.2–47.6%) | **-65.0%** | 14.1 | 24.5% |
| `resource_aware_bot` | 100.0% | **53.3%** (40.9–65.4%) | **-46.7%** | 16.6 | 15.0% |
| `greedy_defense_bot` | 100.0% | **60.0%** (47.4–71.4%) | **-40.0%** | 20.1 | 14.4% |
| `enemy_intent_aware_bot` | 100.0% | **95.0%** (86.3–98.3%) | **-5.0%** | 14.5 | 23.9% |
| `element_strategy_bot` | 100.0% | **98.3%** (91.1–99.7%) | **-1.7%** | **13.0** | **32.5%** |

- 策略区分度：`element_strategy_bot - random_bot = +85.0%`，`element - greedy_attack = +63.3%`。

## 3. UE 5.9 D3D12 GUI PIE 实机验收分级（`phase4b_gui_pie_evidence.json`，耗时 `16.89s`，`status=PASSED`）
- **真实完整验证（9/12）**：`release_p4b_loaded`、`first_boot_t0_minimal_hud`、`dynamic_card_overlay_verified`、`t1_attack_and_energy`、`t2_defend_and_enemy_block`、`t4_wuxing_sheng_x165`、`full_mode_wave1_combat`、`fusion_preview_and_execute`（合成 `土金太极盾` 攻5/盾9，`re_fuse_blocked=true`）、`backpack_and_map_preview_verified`（满血拒服=true、护心符+14盾、10层地图）。
- **部分验证（3/12）**：`t5_completed_to_class_select`（直接调用 `_on_wave_cleared()`）、`defeat_and_clean_restart`（直接置零血量触发 `DEFEAT`）、`tutorial_persistence_verified`（单次编辑器内重载 JSON 校验）。
- **未验证**：真人手动试玩（`HUMAN_PLAYTESTED = NOT_VERIFIED`）。
