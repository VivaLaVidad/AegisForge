# Phase 15 — 玩法与产品实现报告
## 《聊斋志异·五行铸剑》Boss 循环、五行收敛与候选 Release 交付

- **分支**：`feature/phase15-product-quality`
- **候选 Release**：`rel_p15_product_quality_candidate_v1`（`data/releases/channels/phase15_active_release.json`，Manifest SHA-256：`534398c1a75da3bfc1a251fd7652869700d02c2ca8aeac62c524c5c86973eddc`）
- **默认正式版保护**：`data/releases/active_release.json` 保持指向 `rel_m1_copy_aligned_v1`，零修改。

---

## 一、核心玩法改动清单

1. **黑山老妖 Boss P1/P2 可学习三段式循环（`rift_table_game.py`）**：
   - 新增 `_is_p15_product_release()` 门控，严格隔离在 `rel_p15_*`。
   - 在 `_roll_enemy_intents()` 中实现明确可学习的 3 回合循环：
     - 第 1 回合（`turn % 3 == 1`）：`ATTACK`（幽冥鬼爪，常规输出窗口）。
     - 第 2 回合（`turn % 3 == 2`）：`HEAVY`（黑山镇岳蓄力，`atk + 12` / P2 `atk + 16`，并标记 `boss_charge_window = True` 破阵预警）。
     - 第 3 回合（`turn % 3 == 0` 且 P2 血月阶段）：`MULTI_HIT`（群体吸魂连击）。
2. **水系过强收敛（`rel_p15_product_quality_candidate_v1`）**：
   - 通过 `BalancePatchValidator` 校验并应用 `CARD_FrostJar.shield: 5 -> 4`，保留 `FROST`（`-30%` 敌攻）与 4 点水伤定位，降低无脑叠盾通用解强度。

---

## 二、自动化验证结果

- `tests/test_phase15_product_quality.py` + `tests/test_phase14_baseline_protection.py` + `tests/test_phase14_p1_balance_and_economy.py`：**12 passed, 0 failed**。
- 验证项覆盖：`rel_p15` 独立快照 SHA-256 校验、Boss 3 回合意图循环、`basic_bot` / `expert_bot` 完整 10 层冒烟、143 项视觉基线零退步。
