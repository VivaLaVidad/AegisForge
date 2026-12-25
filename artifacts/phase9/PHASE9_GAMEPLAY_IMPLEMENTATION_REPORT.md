# Phase 9 — 《聊斋志异·五行铸剑》产品级重制实施报告

## 1. Stage B：战斗 HUD 与卡牌 UI 产品级重做（修改前后直观对比）

| 缺陷项（Stage A 审计实证） | Phase 9 真实整改（`rift_table_game.py`） | UE 5.9 实机截屏验证 |
|---|---|---|
| **手牌文字水平溢出叠字** | 新增 `_wrap_cjk_lines()` 按中英文视觉宽度折行；卡面重做为「费用 + 卡名 + 核心大字数值 + 2行限宽摘要」，完整规则移至悬停浮窗 | 5 张手牌零溢出、零叠字（见 `01_p9_redesigned_clean_combat_hud.png`、`02_p9_redesigned_boss_phase2_hud.png`） |
| **悬停详情穿框与内部 ID 泄露** | 移除 `(CARD_...)`、`Release:... | Manifest:...` 开发字段；悬停浮窗按 CJK 宽度自动折行并动态计算高度 | 悬停详情完全收纳在边框内，零开发信息 |
| **主战界面开发者信息泄露** | 隐藏顶部绿色 `Release` 调试条、左下 `研发管线 [G]`、`跳过引导/全解锁 [F9]` 与右下 `言灵造牌 [F]`；统一收拢至 **`F12` 开发者热键**（默认 `dev_overlay_enabled=False`） | 正常游戏画面零开发者调试元素 |
| **角落 14 按钮堆叠** | 将 `地图 [Tab]`、`行囊 [I]`、`音效 [M]` 重整为顶部右侧紧凑工具条；右下突出主按钮 `结束回合 [空格]` | 主次层级清晰，画面重心回归战场与手牌 |
| **违和低模卡通金宝箱** | 战斗波次自动隐藏 `ACT_RewardAltar` 卡通宝箱 Actor | 兰若寺水墨八卦战场视觉完全统一 |
| **缺字方块 `□□` 与右侧敌方意图裁切** | 清理 `☠`/`☯` 等缺字 Emoji，敌方血条/意图框安全夹紧至 `[bw/2+24, w-bw/2-24]` 与 `y >= 196` | 双敌意图框完整显示在视口安全区内 |

## 2. Stage C & D：十层地图节点修复与土系反击闭环

- **实机 PIE 捕获并修复真实 Bug**：修复 `resolve_map_route_node("SPRING")` 对列表型 `self.bag_items`（`list[dict]`）的兼容处理，确保灵泉节点真实增加回春丹数量并返回正确计数。
- **土系反击闭环（`PHASE9_EARTH_THORNS_PROC`）**：当玩家持有护盾 `>= 8` 且打出 `EARTH` 牌时触发`玄土厚载 (+4 荆棘反伤，上限 18)` 并记录至 `phase7_build_telemetry["earth_thorns_proc"]`，实机截屏 `02_p9_redesigned_boss_phase2_hud.png` 中清晰捕捉到飘字与八卦护盾光环。

## 3. Stage E & F：3 章节背景、6 项动态音频与 AI Balance Analyst

- **第 3 套章节背景**：生成 `T_BG_DeepMountainMist`（2048×1024 POT）并导入 UE 5.9 `/Game/RiftTable/Materials/MI_BG_DeepMountainMist`（第 3 波自动切换深山妖境，第 4–5 波切换黑山幽冥殿）。诚实声明：因 Nano Banana 遇临时 HTTP 429 额度限制，该贴图由原创 Nano Banana `T_BG_BlackMountainShrine.png` 经青墨山雾调色派生（溯源标记 `COLOR_GRADED_FROM_NANO_BANANA_ORIGINAL`）。
- **6 项新东方志怪音频导入 UE 5.9 `/Game/RiftTable/Audio/`**：`BGM_EliteCombat`、`BGM_BossPhase2`、`SFX_ShieldBreak`、`SFX_RelicGet`、`SFX_Victory`、`SFX_Defeat`。
- **AI Balance Analyst 迭代案例（`apps/forge_backend/agents/phase9_wuxing_balance_analyst.py`）**：
  - 诊断 `rel_p4c_mirror_demon_v1` 中土系仅占 3/24 张且防御承伤偏弱；
  - 确定性校验器拦截刻意越界探针 `SHIELD_OUT_OF_RANGE:99`；
  - 对 `CARD_ClockShield`（厚土金钟罩 盾 `8→10`）与 `CARD_EarthQuake`（山岳镇邪印 盾 `9→11`）实施有界加强，封版**独立不可变 Release `rel_p9_premium_v1`**（`manifest_sha256: 4016849af449c324...`），严格不触碰默认 `active_release.json`。
