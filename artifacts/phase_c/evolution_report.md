# Phase D5 OpenEvolve 风格多目标帕累托代码演化报告 (`provider=openai_compatible`, `model=qwen3.7-plus`)

- 生成时间: `2026-12-24T04:25:01.621189+00:00`
- 演化规格: `3` 代 × `3` 候选 = `9` 组（有效候选 `9/9`，AST Reflexion 拦截 `0` / 自愈 `0`）
- 帕累托前沿解数量: **`1`**（目标维度：`total_damage_score`, `sword_forge_score`, `order_gap`, `ssr`）

## Baseline vs Best Evolved 对比

| 指标 | Baseline (Gen 0) | Best Evolved | 变化 |
| :--- | :---: | :---: | :---: |
| 复合目标分 (Fitness) | 231.24 | **271.255** | **+40.015** |
| 总伤害效率 | 146.2 | **160.2** | +14.00 |
| 四槽剑胚连携分 | 113.22 | **113.22** | +0.00 |
| 火系连携价值 | 41.4 | 77.0 | +35.60 |
| 牌序敏感度 (OrderGap) | 0.024 | **0.1469** | **+0.1229** |
| 爆发峰值比 (SSR) | 1.4058 | **2.0761** | **+0.6703** |
| 防 SSR 退化惩罚 | 0.0 | 0.0 | +0.000 |

## 多目标帕累托前沿存档 (Pareto Archive)

| 候选 ID | 代次 | Fitness | 总伤害 | 剑胚连携 | OrderGap | SSR |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `gen3_cand2` | Gen 3 | 271.255 | 160.2 | 113.22 | 0.1469 | 2.0761 |

## `# EVOLVE-BLOCK` 局部定点代码 Diff
```diff
--- EVOLVE-BLOCK@baseline
+++ EVOLVE-BLOCK@best
@@ -2,4 +2,50 @@
     shd = float(card.get("shield", 0))
     burn = float(card.get("apply_burn", 0))
     cost = max(0.5, float(card.get("cost", 1)))
-    return (dmg * 1.2 + shd * 0.8 + burn * 0.5) / cost
+    break_p = float(card.get("break_power", 0))
+    
+    base_score = dmg + shd * 0.6 + burn * 2.5 + break_p * 1.2
+    
+    weakness = state.get("enemy_weakness", "")
+    if weakness and card.get("element", "") == weakness:
+        base_score += 25.0 + dmg * 0.5
+        
+    locked = state.get("locked_counter", "")
+    element = card.get("element", "")
+    spirit = state.get("blade_spirit", "")
+    
+    sword_bonus = 0.0
+    if locked and element == locked:
+        sword_bonus += 70.0
+        
+    if spirit and element:
+        if (spirit == "WOOD" and element == "FIRE") or \
+           (spirit == "FIRE" and element == "EARTH") or \
+           (spirit == "EARTH" and element == "METAL") or \
+           (spirit == "METAL" and element == "WATER") or \
+           (spirit == "WATER" and element == "WOOD"):
+            sword_bonus += 50.0
+            
+    status = card.get("apply_status", "")
+    target = card.get("target", "")
+    is_setup = (status == "TEMPER") or (element == "WOOD") or (target == "WEAKNESS")
+    is_burst = dmg >= 10.0
+    temper_active = state.get("temper_active", False)
+    
+    order_bonus = 0.0
+    ssr_mult = 1.0
+    
+    if is_burst:
+        if temper_active:
+            order_bonus += dmg * 3.0
+            ssr_mult = 2.8
+        else:
+            order_bonus -= 35.0
+            ssr_mult = 0.4
+    elif is_setup:
+        if not temper_active:
+            order_bonus += 40.0
+            
+    total_score = (base_score + sword_bonus + order_bonus) * ssr_mult
+    
+    return total_score / cost
```
