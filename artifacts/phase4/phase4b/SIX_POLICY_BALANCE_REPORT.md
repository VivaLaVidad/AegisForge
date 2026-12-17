# Phase 4B 六策略配对 CRN 数值平衡报告 (`SIX_POLICY_BALANCE_REPORT.md`)

> **诚实边界声明**：本报告全部胜率与统计指标均为 **Python Headless 真实 `RiftTableRuntime` 上运行的确定性启发式 Bot 工程统计**，不是真人玩家胜率，亦不等同于 UE 5.9 GUI PIE 实机验收。

## 1. 实验设计
- 仿真引擎：真实 `RiftTableRuntime`（共享 `apps/liaozhai_combat_kernel/resolver.py`，零战斗公式 Mock）
- 配对方法：Common Random Numbers (CRN)，每个策略使用相同随机种子 `20260401..20260460`（`N=60` 局/策略，三流派轮转，共 `720` 局完整 10 层跑局）
- 基线 Release：`rel_m1_copy_aligned_v1`（`channel=default`）
- 候选 Release：`rel_p4_core_rebalance_v1`（`channel=phase4b`，`manifest_sha256=1c155208f0021c73afb67b69ee72f837ebd774c83e18f32997b9048df54e01a6`）

## 2. 六策略配对结果总表

| 策略 Bot | M1 胜率 (95% Wilson CI) | P4B 胜率 (95% Wilson CI) | 配对 Δ (95% CI) | P4B 均回合 | P4B 剩余HP | P4B 能量浪费率 | P4B 五行触发率 |
|---|---:|---:|---:|---:|---:|---:|---:|
| `random_bot` | 100.0% (94.0–100.0%) | 15.0% (8.1–26.1%) | -85.0% (-94.1–-75.9%) | 15.3 | 7.9 | 25.5% | 18.6% |
| `greedy_attack_bot` | 100.0% (94.0–100.0%) | 38.3% (27.1–51.0%) | -61.7% (-74.1–-49.3%) | 14.0 | 26.6 | 24.0% | 27.0% |
| `greedy_defense_bot` | 100.0% (94.0–100.0%) | 73.3% (61.0–82.9%) | -26.7% (-38.0–-15.4%) | 24.5 | 48.2 | 3.7% | 14.2% |
| `resource_aware_bot` | 100.0% (94.0–100.0%) | 53.3% (40.9–65.4%) | -46.7% (-59.4–-33.9%) | 17.2 | 28.1 | 2.3% | 14.6% |
| `enemy_intent_aware_bot` | 100.0% (94.0–100.0%) | 95.0% (86.3–98.3%) | -5.0% (-10.6–+0.6%) | 14.1 | 69.8 | 3.5% | 24.2% |
| `element_strategy_bot` | 100.0% (94.0–100.0%) | 95.0% (86.3–98.3%) | -5.0% (-10.6–+0.6%) | 12.2 | 68.4 | 4.1% | 33.0% |

## 3. 核心结论
- **M1 膨胀缺陷已用数据实证**：在 `rel_m1_copy_aligned_v1` 上，连 `random_bot` 胜率都高达 **100.0%**，策略区分度为 **0.0%**，完全印证了项目所有者试玩反馈的「随便点牌都能过」。
- **Phase 4B 策略分层显著恢复**：在 `rel_p4_core_rebalance_v1` 上，`random_bot` 胜率降至 **15.0%**（Δ = **-85.0%**），`greedy_attack_bot` 降至 **38.3%**（Δ = **-61.7%**），`resource_aware_bot` 为 **53.3%**，`greedy_defense_bot` 为 **73.3%**（代价是拖长至 **24.5** 回合），而 `enemy_intent_aware_bot`（**95.0%**，14.1 回合）与 `element_strategy_bot`（**95.0%**，最快 **12.2** 回合，五行触发率 **33.0%**）显著领先。
- **原始机读数据**：`artifacts/phase4/phase4b/six_policy_crn_results.json`。
