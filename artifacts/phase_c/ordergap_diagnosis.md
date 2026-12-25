# Phase C — `OrderGap = 0.0` 根因诊断与修复报告

## 一、定位到的 3 处精确根因（代码实锤）
在 `apps/forge_backend/game_data/balance/phase_b_fun_metrics_benchmark.py` 的 `compute_order_gap_sample()` 中：
1. **字段名错配**：读取了 `res.get("total_damage", 0)`，但确定性战斗内核 `apps/liaozhai_combat_kernel/resolver.py` 实际返回的是列表字段 `hit_damages` 与 `hit_hp_loss`（不存在 `"total_damage"`），导致每张牌伤害恒为 `0`。
2. **回调跳过扣血**：传入了空回调 `damage_sink=lambda *a, **k: None`，导致 `resolver.py` 跳过 `apply_damage_to_enemy()`。
3. **未传递状态与弱点键名错误**：`enm` 字典误用复数 `"weaknesses": ["FIRE"]`（内核读取单数 `"weakness"`），且未在出牌序列间传递 `TEMPER` (`1.5x`) 与 `combo_mult` 递增状态。

## 二、修复措施
- 将 `damage_sink` 改为 `None`（走真实 `apply_damage_to_enemy` 扣血）；
- 正确累加 `sum(res["hit_damages"]) + res["burn_added"] * 0.8`；
- 在序列循环中真实传递 `temper_mult`、`combo_mult` 与 `weakness` 单数键；
- 全枚举非最优排列计算稳定反事实均值衰减比。
