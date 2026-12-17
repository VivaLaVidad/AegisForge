# AegisForge Phase 4C 测试与实机验收证据 (`PHASE4C_TEST_EVIDENCE.md`)

> 严格分层：Python 单元测试/集成测试 ≠ 战斗仿真 ≠ UE 5.9 实机 GUI PIE ≠ 真人试玩（当前 `HUMAN_PLAYTESTED = NOT_VERIFIED`）。

## 1. Python 自动化测试（`UNIT_TESTED / INTEGRATION_TESTED`）
- 命令：`python -m pytest tests/test_phase4b_tutorial_rebalance_and_dynamic_hud.py tests/test_phase4c_vertical_slice_and_aigc_pack.py -v --tb=short`
- 结果：**`18 passed in 0.59s`**（Phase 4B 13 项 + Phase 4C 5 项，0 failed, 0 skipped）。
- Phase 4C 新增 5 项测试覆盖：Agent 内容包管线与 `rel_p4c_mirror_demon_v1` 溯源、镜妖 `MIRROR_WARD` 反伤与金行碎镜、5 大五行差异化机制、Boss 二阶段触发与事件、构筑感知奖励+跳过补丹+相生熔炼共鸣。

## 2. 六策略配对 CRN 仿真（真实 `RiftTableRuntime`，`rel_p4c_mirror_demon_v1` vs `rel_m1_copy_aligned_v1`，720 局，非真人胜率）

| 策略 Bot | M1 胜率 | Phase 4C (`rel_p4c_mirror_demon_v1`) | 配对 Δ | 均回合 | 五行触发率 |
|---|---:|---:|---:|---:|---:|
| `random_bot` | 100.0% | **8.3%** (CI 3.6–18.1%) | **-91.7%** | 13.2 | 19.1% |
| `greedy_attack_bot` | 100.0% | **41.7%** (CI 30.1–54.3%) | **-58.3%** | 15.0 | 28.4% |
| `resource_aware_bot` | 100.0% | **56.7%** (CI 44.1–68.4%) | **-43.3%** | 16.2 | 16.4% |
| `greedy_defense_bot` | 100.0% | **63.3%** (CI 50.7–74.4%) | **-36.7%** | 19.8 | 16.4% |
| `enemy_intent_aware_bot` | 100.0% | **93.3%** (CI 84.1–97.4%) | **-6.7%** | 14.1 | 25.5% |
| `element_strategy_bot` | 100.0% | **95.0%** (CI 86.3–98.3%) | **-5.0%** | **13.2** | **34.3%** |

- 策略区分度：`element_strategy_bot - random_bot = +86.7%`，`element - greedy_attack = +53.3%`。

## 3. UE 5.9 D3D12 GUI PIE 实机验收（`artifacts/phase4/phase4c/phase4c_gui_pie_evidence.json`）
- 状态：**`PASSED`（4/4 里程碑全通过，耗时 12.51s）**，纯 UE GPU `Shot showui` 截图均经人工视觉逐像素复核：
  1. `release_p4c_loaded`（真实完整验证）：加载 `rel_p4c_mirror_demon_v1`（`manifest_sha256=7266d0a9...`）。
  2. `ue5_mirror_demon_assets_loaded`（真实完整验证）：`T_CHAR_MirrorDemon` 与 `MI_CHAR_MirrorDemon` 实机加载成功。
  3. `wave2_mirror_demon_ward_and_metal_shatter`（真实完整验证，截图 `01_p4c_mirror_demon_live_combat.png`）：原创 AIGC `镜妖·青铜照妖镜` 零白边立绘实机出场，金属卡击碎 `MIRROR_WARD` 零反伤（注：驱动为加速验证通过 `_start_wave(1)` 直达第 2 波，已如实标注）。
  4. `wave5_boss_phase2_enrage_triggered`（部分捷径验证，截图 `02_p4c_boss_phase2_enrage.png`）：通过 `_start_wave(4)` 与 `_damage_enemy()` 触发真实 Boss 二阶段狂暴（+30 盾、`BOSS_PHASE_2_TRIGGERED`、`living_enemies=2`）。

## 4. 最终验收状态：`PASS WITH LIMITATIONS`
- 唯一限制：真人手动试玩 (`HUMAN_PLAYTESTED`) 尚未完成；PIE 脚本对第 2 波/第 5 波采用了 `_start_wave` 快捷跳转（已如实标注）。
