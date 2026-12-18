# Phase 14 Priority 1 — Stage 1 数值失衡根因独立复核报告
## 《聊斋志异·五行铸剑》默认正式版与仿真体系法医级诊断

- **报告日期**：2026-12-18
- **基线提交**：`7665256` (`feat/phase3-playable-vertical-slice`)
- **视觉保护基线**：`visual-baseline-approved` (`d81a44a`)，143 项不可变资产 SHA-256 校验通过（`violations_count = 0`）
- **核心结论**：`rel_m1_copy_aligned_v1` 出现随机出牌 `95.8%–100.0%` 胜率且通关剩余 `118–128 HP`（初始 `80–85 HP`），并非单一“卡牌偏强”导致，而是**三大类共 9 项独立根因叠加**的结果：
  1. **官方正式版数值与机制失衡（4 项）**：无上限升级膨胀、无上限海克斯掉落、无代价奇遇/灵侍滚雪球、八卦连携超模爆发；
  2. **官方运行时代码门控缺陷（2 项）**：26 处硬编码 `startswith("rel_p4")` 导致 `rel_m1_copy_aligned_v1` 静默回退旧版超模参数（且会误伤未来的 `rel_p14_*` 候选版），以及 `release_channel=None` 与 `release_channel="default"` 解析分叉；
  3. **仿真脚本失真缺陷（3 项）**：`six_policy_crn.py` 存在假商店升级、硬编码奇遇/海克斯/篝火第 0 项、绕过运行时接口直接加金币等偏差。

---

## 一、实测复核数据（24 局配对种子 `202600..202623`，纯随机出牌 `random_bot`）

| 观测维度 | `rel_m1_copy_aligned_v1` (`six_policy_crn` 精确复现) | `rel_p4c_mirror_demon_v1` (`six_policy_crn` 精确复现) | 根因指向 |
| :--- | :---: | :---: | :--- |
| 通关胜率（10 层） | **100.0% (24/24)** | **29.17% (7/24)** | `rel_m1` 整体失衡 |
| 初始生命均值 | 83.33 HP | 83.33 HP | 3 流派均值（80/85/85） |
| 通关/结束生命均值 | **124.58 / 127.50 HP** | 20.21 / 93.00 HP | `rel_m1` 结束比开局还多 **+41.25 HP** |
| 最终英雄等级 | **Lv. 5.42** | Lv. 3.42 | `rel_m1` 经验曲线过浅（`1.45x` vs `1.75x`） |
| 升级带来 MaxHP 膨胀 | **+34.58 MaxHP** | +6.50 MaxHP | `rel_m1` 每级 `+10 MaxHP` 无上限 |
| 升级带来免费治疗 | **+41.50 HP** | +9.79 HP | `rel_m1` 每级 `+20 HP` |
| 单局海克斯强化数量 | **6.71 个（无上限）** | 1.83 个（上限 2） | `rel_m1` 每次升级+28%/65%击杀无限掉海克斯 |
| 单局免费灵侍数量 | **1.58 个** | 1.21 个 | 0 代价永久每回合 AoE + 回能/挂印 |
| 10 层总回合数 | **11.58 回合** | 15.00 回合 | `rel_m1` 敌人平均 1.5 回合被秒杀 |
| 10 层累计造成伤害 | **895.42** | 531.21 | 八卦连携+海克斯+高额基础伤害瞬间清场 |
| 10 层累计承受伤害 | **21.12 HP** | 144.21 HP | 敌方几乎没有出手窗口（全通仅出手 6.71 次） |
| 第 10 层 Boss 承伤 | **7.29 HP（2.79 回合击杀）** | 27.92 HP | Boss 在 `rel_m1` 毫无威慑力 |
| 假商店升级次数 | **1.00 次/局** | 0.88 次/局 | `six_policy_crn.py` 扣钱不升卡 |

---

## 二、逐项问题法医级回答（对应 Stage 1 全部核查项）

### Q1. 为什么随机出牌可以取得 95.8%–100% 胜率？
由四重乘法级联造成：
1. **极高瞬时爆发压死敌方出手窗口**：在 `rel_m1_copy_aligned_v1` 下，随机出牌 10 层总计仅用 **11.58 回合** 即清完所有战斗（敌方全通仅实际出手 **6.71 次**），Boss 平均 **2.79 回合** 即倒下。
2. **八卦连携超模（`rift_table_game.py:1980-1998`）**：非 `rel_p4` 版本下，3 连击触发 `[14, 22, 34]` 免费追伤并返还 `+2 能量`，5 连击触发 `[22, 34, 48, 65, 85]` 毁灭性追伤，随机打牌也能频繁触发。
3. **无上限海克斯词条滚雪球（`rift_table_game.py:2119-2127`）**：单局平均获得 **6.71 个** 海克斯（猩红虹吸全能吸血、裂隙回响双重施法、淬火利刃全面增伤等），战力呈指数级膨胀。
4. **零代价灵侍与高额基础牌面**：`CARD_ClockShield`（1 费 10 伤 12 盾）、`CARD_EmberSlash`（1 费 14 伤）配合 0 代价灵侍（聂小倩每回合全体 9 伤 `+1 能`、婴宁全体 10 木伤挂 `[木印]`），使随机出牌也能无脑碾压。

### Q2. 是否存在玩家生命上限增长没有约束的问题？
**存在，且非常严重。** 全源码共 5 处动态增长 `hero_max_hp` 且均无上限封顶：
- `rift_table_game.py:2110`：升级每级 `+10 MaxHP`（`is_p4` 下 `+4`），单局可涨 **+34.58 至 +50 MaxHP**。
- `rift_table_game.py:3557`：奇遇 `FULL_HEAL_MAXHP` 零代价 `+15 MaxHP` 并回满血。
- `rift_table_game.py:3586`：奇遇 `SOUL_PILL` 零代价 `+20 MaxHP + 40 HP + 2 矿石`。
- `rift_table_game.py:3135`：`CARD_SoulHarvest` 击杀永久加生命上限。
- `rift_table_game.py:2381`：特定成长触发 `+4 MaxHP`。

### Q3. 是否存在重复触发治疗、护盾、能量或卡牌效果的问题？
- **未发现同一次出牌重复结算 Bug**（`flying_card` 结算完毕后清零，共享战斗内核 `resolver.py` 确定性无误）。
- **但存在“多来源叠加免费治疗与回能”的设计失衡**：
  - 升级免费回血 `+20 HP`（`L2111`）+ 战后免费回血 `+12 HP`（`L3496-3499`）+ 篝火回血 `42%`（`L1654`）+ 猩红虹吸海克斯吸血 + 奇遇回满血，导致总免费恢复量（**50+ HP/局**）远超 10 层总承伤（**21.12 HP/局**）。
  - 能量方面：八卦 3 连 `+2 能`（`L1994`）+ 聂小倩每回合 `+1 能`（`L3541`）+ 穿墙玄符首牌 0 费且 `+1 能量上限`（`L3564`）叠加，随机出牌也几乎不存在能量约束。

### Q4. 是否存在敌方伤害过低或敌方回合未正常执行的问题？
- **敌方回合确实正常执行了**：`end_player_turn()` → `END_RESOLVE` → `_step_enemy_turn(0.5)` 完整执行攻击与护盾抵扣（在 `rel_p4c` 下敌方正常造成 `144.21 HP` 伤害并击杀 `70.8%` 的随机 Bot）。
- **但 `rel_m1_copy_aligned_v1` 存在敌方机制被静默关闭的问题（`rift_table_game.py:2347-2360`）**：
  - 因为 `is_p4 = self.active_release_id.startswith("rel_p4")` 为 `False`，镜妖的 `MIRROR_WARD` 反伤护盾、画皮恶鬼的周期重击蓄力 `HEAVY`、阴司纸人童的 `CURSE_PAPER` 诅咒塞牌在 `rel_m1` 中**全部未启用**，敌人退化为低血量纯平 A 木桩。

### Q5. 仿真器与真实 UE5 运行时是否存在执行差异？
存在 **4 项必须修复的差异**：
1. **假商店升级（仿真器 Bug，`six_policy_crn.py:525-529`）**：直接扣 `sess.gold -= upgrade_price` 并置 `upgrade_used = True`，完全跳过 `handle_shop_action("UPGRADE")` 与 `handle_deck_pick()`，既没真正升级卡牌，也没测试商店购卡/购遗物/删牌流程。
2. **硬编码第 0 选项（仿真器 Bug，`six_policy_crn.py:491, 522, 531`）**：`HEX_CHOICE`、`EVENT_CHOICE`、`REST` 对包括 `random_bot` 在内的所有策略都硬编码选索引 `0`。在奇遇事件中索引 `0` 恰好永远是免费灵侍（聂小倩/婴宁）或穿墙玄符，人为抬高了 `random_bot` 胜率（在 `rel_p4c` 下硬编码选 0 胜率 `29.17%`，改为真实随机选奇遇后骤降至 `8.33%`）。
3. **绕过奖励跳过接口（仿真器 Bug，`six_policy_crn.py:501-502`）**：直接修改 `sess.gold += 25; sess.phase = "ACT_MAP"`，未走运行时统一接口。
4. **默认 Release 通道解析分叉（运行时配置差异）**：`RiftTableRuntime(pc, release_channel=None)` 默认加载 `rel_p4c_mirror_demon_v1`，而 `release_channel="default"` 才加载 `data/releases/active_release.json` 指向的 `rel_m1_copy_aligned_v1`。后续基准与验收必须显式打印并校验 `sess.active_release_id`。

### Q6. Bot 是否遵守游戏规则、是否使用了隐藏信息？
- 现有 `six_policy_crn.py` 中 6 个 Bot 的战斗出牌仅读取手牌、能量、英雄状态、敌方当前生命/护盾/意图/印记与 `preview_card_on_enemy()`（与真实玩家 HUD 悬停预览一致），**未读取抽牌堆顺序或未来随机数，无隐藏信息作弊**。
- 唯一不合规之处是上述 `six_policy_crn.py:501, 527` 的直接状态改写（绕过 `handle_shop_action` / `handle_deck_pick`），将在 Stage 2 新版 8-Bot 评估基准中彻底修复。

---

## 三、问题归类总表（严格区分三类边界）

| 编号 | 问题描述 | 归类 | 源码位置 | 拟修复阶段 |
| :--- | :--- | :--- | :--- | :--- |
| RC-01 | `six_policy_crn.py` 假商店升级（扣钱不升卡） | **仿真器 Bug** | `six_policy_crn.py:525-529` | Stage 2 |
| RC-02 | `six_policy_crn.py` 硬编码奇遇/海克斯/篝火第 0 项 | **仿真器 Bug** | `six_policy_crn.py:491, 522, 531` | Stage 2 |
| RC-03 | `six_policy_crn.py` 奖励跳过直接篡改 `sess.gold` | **仿真器 Bug** | `six_policy_crn.py:501-502` | Stage 2 |
| RC-04 | 26 处硬编码 `startswith("rel_p4")` 导致 `rel_p14_*` 无法启用新机制 | **正式游戏代码缺陷** | `rift_table_game.py:1980..3496` | Stage 3 |
| RC-05 | 10/12 个奇遇选项零代价赠送永久灵侍/满血/+20 MaxHP/能量上限 | **经济与奇遇设计失衡** | `rift_table_game.py:3539-3589` | Stage 3 |
| RC-06 | `rel_m1` 升级无上限 `+10 MaxHP/+20 HP` 与无上限海克斯掉落 | **数值与成长设计失衡** | `rift_table_game.py:2104-2127` | Stage 3 |
| RC-07 | `rel_m1` 八卦连携追伤 `[22..85]` 与 `+2 能` 严重超模 | **战斗数值设计失衡** | `rift_table_game.py:1980-1998` | Stage 3–4 |
| RC-08 | `rel_m1` 基础卡牌伤害/护盾模型过高且 Boss 威慑不足 | **卡牌与敌人数值失衡** | `card_catalog.json` / `waves_config.json` | Stage 4 |
| RC-09 | `release_channel=None` 与 `"default"` 指向不一致需显式隔离 | **工程治理边界** | `runtime_release_adapter.py` | Stage 2 & 5 |

> **保护确认**：本阶段为纯只读法医审计，未修改任何受保护资产、历史 Release、`active_release.json` 或用户未提交文件。
