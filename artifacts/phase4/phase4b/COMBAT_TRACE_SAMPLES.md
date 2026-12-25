# Phase 4B 真实战斗过程 Trace 样本 (`COMBAT_TRACE_SAMPLES.md`)

以下样本均直接采自 `RiftTableRuntime` 真实单局执行轨迹（同一随机种子 `20260401`，展示 `rel_p4_core_rebalance_v1` 下的决策分化）。

## 策略：`random_bot` (Seed `20260401`, `rel_p4_core_rebalance_v1`, 结局: `DEFEAT`, 回合: `10`, 到达层: `4/10`)
```text
[INIT] release=rel_p4_core_rebalance_v1 policy=random_bot seed=20260401 arch=剑修 · 龙泉疾影 hero_hp=80/80
  [Turn 1 | L1 W1] Hero HP=80/80 Shd=0 E=3 | 画皮恶鬼(HP=40/40,意图=ATK:9,印=[]), 阴司纸人童(HP=30/30,意图=ATK:7,印=[])
    -> PLAY 离火焚天斩(CARD_EmberSlash,E=1) -> 阴司纸人童 | dealt=12 hero_shd=0 E_left=2
    -> PLAY 庚金裂空剑(CARD_BronzeArc,E=1) -> 阴司纸人童 | dealt=14 hero_shd=0 E_left=1
    -> PLAY 厚土金钟罩(CARD_ClockShield,E=1) -> ALL/SELF | dealt=0 hero_shd=8 E_left=0
    <- ENEMY_TURN done | dmg_taken=8 hero_hp=72/80 phase=PLAYER_TURN
  [Turn 2 | L1 W1] Hero HP=72/80 Shd=0 E=3 | 画皮恶鬼(HP=33/40,意图=ATK:9,印=[]), 阴司纸人童(HP=11/30,意图=GUARD:10,印=['METAL'])
    -> PLAY 万剑归元舞(CARD_SwordDance,E=2) -> 画皮恶鬼 | dealt=24 hero_shd=0 E_left=1
    -> PLAY 厚土金钟罩(CARD_ClockShield,E=1) -> ALL/SELF | dealt=0 hero_shd=8 E_left=0
    -> PLAY 青萍疾刺(CARD_SwiftBlade,E=0) -> 画皮恶鬼 | dealt=8 hero_shd=8 E_left=1
    -> PLAY 离火焚天斩(CARD_EmberSlash,E=1) -> 阴司纸人童 | dealt=11 hero_shd=8 E_left=2
    -> PLAY 青木生息诀(CARD_AnvilTemper,E=1) -> 画皮恶鬼 | dealt=1 hero_shd=8 E_left=1
  [Turn 3 | L2 W2] Hero HP=82/84 Shd=0 E=3 | 青面陆判官(HP=94/94,意图=ATK:18,印=[]), 黄符尸变僵尸(HP=85/85,意图=ATK:16,印=[])
    -> PLAY 太极震岳掌(CARD_ShieldSlam,E=1) -> 青面陆判官 | dealt=0 hero_shd=0 E_left=2
    -> PLAY 青萍疾刺(CARD_SwiftBlade,E=0) -> 黄符尸变僵尸 | dealt=0 hero_shd=0 E_left=2
    -> PLAY 厚土金钟罩(CARD_ClockShield,E=1) -> ALL/SELF | dealt=0 hero_shd=8 E_left=1
    -> PLAY 青木生息诀(CARD_AnvilTemper,E=1) -> 黄符尸变僵尸 | dealt=1 hero_shd=8 E_left=0
    <- ENEMY_TURN done | dmg_taken=26 hero_hp=56/84 phase=PLAYER_TURN
  [Turn 4 | L2 W2] Hero HP=56/84 Shd=0 E=3 | 青面陆判官(HP=94/94,意图=ATK:18,印=['EARTH']), 黄符尸变僵尸(HP=84/85,意图=GUARD:10,印=['WOOD'])
    -> PLAY 太极震岳掌(CARD_ShieldSlam,E=1) -> 黄符尸变僵尸 | dealt=6 hero_shd=0 E_left=2
    -> PLAY 庚金裂空剑(CARD_BronzeArc,E=1) -> 青面陆判官 | dealt=38 hero_shd=0 E_left=3
    -> PLAY 万剑归元舞(CARD_SwordDance,E=2) -> 青面陆判官 | dealt=21 hero_shd=0 E_left=1
    <- ENEMY_TURN done | dmg_taken=0 hero_hp=56/84 phase=PLAYER_TURN
  [Turn 5 | L2 W2] Hero HP=56/84 Shd=0 E=3 | 青面陆判官(HP=43/94,意图=GUARD:10,印=['METAL']), 黄符尸变僵尸(HP=70/85,意图=ATK:16,印=['EARTH'])
    -> PLAY 离火焚天斩(CARD_EmberSlash,E=1) -> 黄符尸变僵尸 | dealt=0 hero_shd=0 E_left=2
    <- ENEMY_TURN done | dmg_taken=16 hero_hp=40/84 phase=PLAYER_TURN
  [Turn 6 | L2 W2] Hero HP=40/84 Shd=0 E=3 | 青面陆判官(HP=43/94,意图=ATK:18,印=['METAL']), 黄符尸变僵尸(HP=70/85,意图=ATK:16,印=['FIRE'])
    -> PLAY 离火焚天斩(CARD_EmberSlash,E=1) -> 黄符尸变僵尸 | dealt=14 hero_shd=0 E_left=2
```

## 策略：`greedy_attack_bot` (Seed `20260401`, `rel_p4_core_rebalance_v1`, 结局: `VICTORY`, 回合: `14`, 到达层: `10/10`)
```text
[INIT] release=rel_p4_core_rebalance_v1 policy=greedy_attack_bot seed=20260401 arch=剑修 · 龙泉疾影 hero_hp=80/80
  [Turn 1 | L1 W1] Hero HP=80/80 Shd=0 E=3 | 画皮恶鬼(HP=40/40,意图=ATK:9,印=[]), 阴司纸人童(HP=30/30,意图=ATK:7,印=[])
    -> PLAY 离火焚天斩(CARD_EmberSlash,E=1) -> 阴司纸人童 | dealt=12 hero_shd=0 E_left=2
    -> PLAY 离火焚天斩(CARD_EmberSlash,E=1) -> 阴司纸人童 | dealt=13 hero_shd=0 E_left=2
    -> PLAY 庚金裂空剑(CARD_BronzeArc,E=1) -> 阴司纸人童 | dealt=12 hero_shd=0 E_left=1
    -> PLAY 玄水寒渊诀(CARD_FrostJar,E=1) -> 画皮恶鬼 | dealt=5 hero_shd=5 E_left=0
    <- ENEMY_TURN done | dmg_taken=1 hero_hp=79/80 phase=PLAYER_TURN
  [Turn 2 | L1 W1] Hero HP=79/80 Shd=0 E=3 | 画皮恶鬼(HP=28/40,意图=ATK:9,印=['FROST', 'WATER'])
    -> PLAY 庚金裂空剑(CARD_BronzeArc,E=1) -> 画皮恶鬼 | dealt=11 hero_shd=0 E_left=2
    -> PLAY 青木生息诀(CARD_AnvilTemper,E=1) -> 画皮恶鬼 | dealt=6 hero_shd=0 E_left=1
    -> PLAY 离火焚天斩(CARD_EmberSlash,E=1) -> 画皮恶鬼 | dealt=11 hero_shd=0 E_left=2
  [Turn 3 | L3 W2] Hero HP=84/84 Shd=0 E=4 | 青面陆判官(HP=95/95,意图=ATK:18,印=[]), 黄符尸变僵尸(HP=85/85,意图=ATK:16,印=[])
    -> PLAY 离火焚天斩(CARD_EmberSlash,E=1) -> 黄符尸变僵尸 | dealt=3 hero_shd=0 E_left=3
    -> PLAY 青木生息诀(CARD_AnvilTemper,E=1) -> 黄符尸变僵尸 | dealt=7 hero_shd=0 E_left=2
    -> PLAY 离火焚天斩(CARD_EmberSlash,E=1) -> 黄符尸变僵尸 | dealt=39 hero_shd=0 E_left=3
    -> PLAY 青萍疾刺(CARD_SwiftBlade,E=0) -> 黄符尸变僵尸 | dealt=8 hero_shd=0 E_left=3
    -> PLAY 庚金裂空剑(CARD_BronzeArc,E=1) -> 黄符尸变僵尸 | dealt=21 hero_shd=0 E_left=2
    -> PLAY 玄水寒渊诀(CARD_FrostJar,E=1) -> 黄符尸变僵尸 | dealt=13 hero_shd=5 E_left=1
    <- ENEMY_TURN done | dmg_taken=13 hero_hp=71/84 phase=PLAYER_TURN
  [Turn 4 | L3 W2] Hero HP=71/84 Shd=0 E=4 | 青面陆判官(HP=76/95,意图=ATK:18,印=[])
    -> PLAY 离火焚天斩(CARD_EmberSlash,E=1) -> 青面陆判官 | dealt=10 hero_shd=0 E_left=3
    -> PLAY 山岳镇邪印(CARD_EarthQuake,E=2) -> ALL/SELF | dealt=17 hero_shd=17 E_left=4
    -> PLAY 庚金裂空剑(CARD_BronzeArc,E=1) -> 青面陆判官 | dealt=24 hero_shd=17 E_left=3
    -> PLAY 青木生息诀(CARD_AnvilTemper,E=1) -> 青面陆判官 | dealt=19 hero_shd=17 E_left=2
    -> PLAY 离火焚天斩(CARD_EmberSlash,E=1) -> 青面陆判官 | dealt=6 hero_shd=17 E_left=1
  [Turn 5 | L6 W3] Hero HP=84/84 Shd=0 E=4 | 千年树妖姥姥 [精英](HP=181/181,意图=ATK:26,印=[]), 赤面画皮卒(HP=105/105,意图=ATK:19,印=[])
    -> PLAY 山岳镇邪印(CARD_EarthQuake,E=2) -> ALL/SELF | dealt=4 hero_shd=9 E_left=2
    -> PLAY 离火焚天斩(CARD_EmberSlash,E=1) -> 赤面画皮卒 | dealt=32 hero_shd=9 E_left=1
```

## 策略：`enemy_intent_aware_bot` (Seed `20260401`, `rel_p4_core_rebalance_v1`, 结局: `VICTORY`, 回合: `20`, 到达层: `10/10`)
```text
[INIT] release=rel_p4_core_rebalance_v1 policy=enemy_intent_aware_bot seed=20260401 arch=剑修 · 龙泉疾影 hero_hp=80/80
  [Turn 1 | L1 W1] Hero HP=80/80 Shd=0 E=3 | 画皮恶鬼(HP=40/40,意图=ATK:9,印=[]), 阴司纸人童(HP=30/30,意图=ATK:7,印=[])
    -> PLAY 厚土金钟罩(CARD_ClockShield,E=1) -> ALL/SELF | dealt=0 hero_shd=8 E_left=2
    -> PLAY 玄水寒渊诀(CARD_FrostJar,E=1) -> 画皮恶鬼 | dealt=4 hero_shd=13 E_left=1
    -> PLAY 离火焚天斩(CARD_EmberSlash,E=1) -> 画皮恶鬼 | dealt=11 hero_shd=13 E_left=0
    <- ENEMY_TURN done | dmg_taken=0 hero_hp=80/80 phase=PLAYER_TURN
  [Turn 2 | L1 W1] Hero HP=80/80 Shd=0 E=3 | 画皮恶鬼(HP=25/40,意图=ATK:9,印=['FIRE', 'FROST']), 阴司纸人童(HP=30/30,意图=GUARD:10,印=[])
    -> PLAY 万剑归元舞(CARD_SwordDance,E=2) -> 画皮恶鬼 | dealt=24 hero_shd=0 E_left=1
    -> PLAY 青萍疾刺(CARD_SwiftBlade,E=0) -> 画皮恶鬼 | dealt=1 hero_shd=0 E_left=2
    -> PLAY 离火焚天斩(CARD_EmberSlash,E=1) -> 阴司纸人童 | dealt=10 hero_shd=0 E_left=1
    -> PLAY 离火焚天斩(CARD_EmberSlash,E=1) -> 阴司纸人童 | dealt=15 hero_shd=0 E_left=1
    -> PLAY 青木生息诀(CARD_AnvilTemper,E=1) -> 阴司纸人童 | dealt=5 hero_shd=0 E_left=0
  [Turn 3 | L3 W2] Hero HP=84/84 Shd=0 E=4 | 青面陆判官(HP=95/95,意图=ATK:18,印=[]), 黄符尸变僵尸(HP=85/85,意图=ATK:16,印=[])
    -> PLAY 厚土金钟罩(CARD_ClockShield,E=1) -> ALL/SELF | dealt=0 hero_shd=8 E_left=3
    -> PLAY 五行易象符(CARD_WuXingShift,E=0) -> ALL/SELF | dealt=0 hero_shd=11 E_left=3
    -> PLAY 青木生息诀(CARD_AnvilTemper,E=1) -> 青面陆判官 | dealt=0 hero_shd=11 E_left=2
    -> PLAY 离火焚天斩(CARD_EmberSlash,E=1) -> 青面陆判官 | dealt=56 hero_shd=11 E_left=3
    -> PLAY 离火焚天斩(CARD_EmberSlash,E=1) -> 黄符尸变僵尸 | dealt=2 hero_shd=11 E_left=2
    -> PLAY 青萍疾刺(CARD_SwiftBlade,E=0) -> 黄符尸变僵尸 | dealt=6 hero_shd=11 E_left=2
    -> PLAY 玄水寒渊诀(CARD_FrostJar,E=1) -> 黄符尸变僵尸 | dealt=13 hero_shd=16 E_left=2
    -> PLAY 庚金裂空剑(CARD_BronzeArc,E=1) -> 青面陆判官 | dealt=21 hero_shd=16 E_left=1
    <- ENEMY_TURN done | dmg_taken=0 hero_hp=84/84 phase=PLAYER_TURN
  [Turn 4 | L3 W2] Hero HP=84/84 Shd=0 E=4 | 青面陆判官(HP=14/95,意图=ATK:18,印=['METAL']), 黄符尸变僵尸(HP=47/85,意图=GUARD:10,印=['FROST'])
    -> PLAY 厚土金钟罩(CARD_ClockShield,E=1) -> ALL/SELF | dealt=0 hero_shd=8 E_left=3
    -> PLAY 万剑归元舞(CARD_SwordDance,E=2) -> 青面陆判官 | dealt=14 hero_shd=8 E_left=1
    -> PLAY 青木生息诀(CARD_AnvilTemper,E=1) -> 黄符尸变僵尸 | dealt=7 hero_shd=8 E_left=0
    -> PLAY 五行易象符(CARD_WuXingShift,E=0) -> ALL/SELF | dealt=0 hero_shd=11 E_left=0
    -> PLAY 青萍疾刺(CARD_SwiftBlade,E=0) -> 黄符尸变僵尸 | dealt=16 hero_shd=11 E_left=2
```

## 策略：`element_strategy_bot` (Seed `20260401`, `rel_p4_core_rebalance_v1`, 结局: `VICTORY`, 回合: `15`, 到达层: `10/10`)
```text
[INIT] release=rel_p4_core_rebalance_v1 policy=element_strategy_bot seed=20260401 arch=剑修 · 龙泉疾影 hero_hp=80/80
  [Turn 1 | L1 W1] Hero HP=80/80 Shd=0 E=3 | 画皮恶鬼(HP=40/40,意图=ATK:9,印=[]), 阴司纸人童(HP=30/30,意图=ATK:7,印=[])
    -> PLAY 离火焚天斩(CARD_EmberSlash,E=1) -> 阴司纸人童 | dealt=12 hero_shd=0 E_left=2
    -> PLAY 玄水寒渊诀(CARD_FrostJar,E=1) -> 阴司纸人童 | dealt=9 hero_shd=5 E_left=3
    -> PLAY 离火焚天斩(CARD_EmberSlash,E=1) -> 阴司纸人童 | dealt=9 hero_shd=5 E_left=2
    -> PLAY 庚金裂空剑(CARD_BronzeArc,E=1) -> 画皮恶鬼 | dealt=11 hero_shd=5 E_left=1
    -> PLAY 厚土金钟罩(CARD_ClockShield,E=1) -> ALL/SELF | dealt=0 hero_shd=13 E_left=0
    <- ENEMY_TURN done | dmg_taken=0 hero_hp=80/80 phase=PLAYER_TURN
  [Turn 2 | L1 W1] Hero HP=80/80 Shd=0 E=3 | 画皮恶鬼(HP=29/40,意图=ATK:9,印=['METAL'])
    -> PLAY 万剑归元舞(CARD_SwordDance,E=2) -> 画皮恶鬼 | dealt=29 hero_shd=0 E_left=2
  [Turn 3 | L3 W2] Hero HP=84/84 Shd=0 E=4 | 青面陆判官(HP=95/95,意图=ATK:18,印=[]), 黄符尸变僵尸(HP=85/85,意图=ATK:16,印=[])
    -> PLAY 万剑归元舞(CARD_SwordDance,E=2) -> 青面陆判官 | dealt=4 hero_shd=0 E_left=2
    -> PLAY 厚土金钟罩(CARD_ClockShield,E=1) -> ALL/SELF | dealt=0 hero_shd=8 E_left=2
    -> PLAY 五行易象符(CARD_WuXingShift,E=0) -> ALL/SELF | dealt=0 hero_shd=11 E_left=2
    -> PLAY 离火焚天斩(CARD_EmberSlash,E=1) -> 青面陆判官 | dealt=23 hero_shd=11 E_left=4
    -> PLAY 庚金裂空剑(CARD_BronzeArc,E=1) -> 青面陆判官 | dealt=26 hero_shd=11 E_left=3
    -> PLAY 青萍疾刺(CARD_SwiftBlade,E=0) -> 青面陆判官 | dealt=8 hero_shd=11 E_left=4
    -> PLAY 玄水寒渊诀(CARD_FrostJar,E=1) -> 青面陆判官 | dealt=31 hero_shd=16 E_left=3
    <- ENEMY_TURN done | dmg_taken=0 hero_hp=84/84 phase=PLAYER_TURN
  [Turn 4 | L3 W2] Hero HP=84/84 Shd=0 E=4 | 青面陆判官(HP=11/95,意图=ATK:18,印=['FROST']), 黄符尸变僵尸(HP=61/85,意图=GUARD:10,印=[])
    -> PLAY 青木生息诀(CARD_AnvilTemper,E=1) -> 黄符尸变僵尸 | dealt=7 hero_shd=0 E_left=3
    -> PLAY 万剑归元舞(CARD_SwordDance,E=2) -> 青面陆判官 | dealt=16 hero_shd=0 E_left=2
    -> PLAY 离火焚天斩(CARD_EmberSlash,E=1) -> 黄符尸变僵尸 | dealt=25 hero_shd=0 E_left=3
    -> PLAY 庚金裂空剑(CARD_BronzeArc,E=1) -> 黄符尸变僵尸 | dealt=21 hero_shd=0 E_left=3
    -> PLAY 五行易象符(CARD_WuXingShift,E=0) -> ALL/SELF | dealt=0 hero_shd=3 E_left=4
    -> PLAY 玄水寒渊诀(CARD_FrostJar,E=1) -> 黄符尸变僵尸 | dealt=3 hero_shd=8 E_left=4
  [Turn 5 | L6 W3] Hero HP=84/84 Shd=0 E=4 | 千年树妖姥姥 [精英](HP=181/181,意图=ATK:26,印=[]), 赤面画皮卒(HP=105/105,意图=ATK:19,印=[])
    -> PLAY 玄水寒渊诀(CARD_FrostJar,E=1) -> 赤面画皮卒 | dealt=0 hero_shd=5 E_left=3
```

