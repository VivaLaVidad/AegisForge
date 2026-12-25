# Phase 4B 策略差异与胜率分层分析报告 (`STRATEGY_DIFFERENCE_REPORT.md`)

## 1. 关键策略区分度指标
- `element_strategy_bot - random_bot`：M1 = `+0.0%` → **Phase 4B = `+80.0%`**
- `enemy_intent_aware_bot - greedy_attack_bot`：**Phase 4B = `+56.7%`**（证明阅读敌人意图并按需举盾具有决定性生存价值）
- `element_strategy_bot - greedy_attack_bot`：**Phase 4B = `+56.7%`**
- `element_strategy_bot` vs `enemy_intent_aware_bot`：同等 95.0% 胜率下，五行策略 Bot 将平均通关回合从 `14.1` 压缩至 **`12.2`**（提速 13.5%），五行触发率从 `24.2%` 提升至 **`33.0%`**。

## 2. 失败波次分布（Candidate `rel_p4_core_rebalance_v1`）
- `random_bot` (败局 51/60)：`{'L10_W5': 7, 'L2_W2': 1, 'L3_W2': 6, 'L4_W3': 8, 'L5_W2': 2, 'L6_W3': 6, 'L8_W4': 21}`
- `greedy_attack_bot` (败局 37/60)：`{'L10_W5': 2, 'L3_W2': 1, 'L4_W3': 10, 'L5_W2': 1, 'L6_W3': 4, 'L8_W4': 19}`
- `greedy_defense_bot` (败局 16/60)：`{'L10_W5': 2, 'L2_W2': 3, 'L4_W3': 1, 'L6_W3': 2, 'L8_W4': 8}`
- `resource_aware_bot` (败局 28/60)：`{'L10_W5': 6, 'L4_W3': 2, 'L6_W3': 5, 'L8_W4': 15}`
- `enemy_intent_aware_bot` (败局 3/60)：`{'L10_W5': 1, 'L8_W4': 2}`
- `element_strategy_bot` (败局 3/60)：`{'L8_W4': 3}`
