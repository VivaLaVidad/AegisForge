# M1-4 卡牌文案与真实战斗公式一致性审计 (`M1_CARD_FORMULA_COPY_AUDIT.md`)

- **权威战斗核参照**：`apps/liaozhai_combat_kernel/resolver.py`（受保护路径，`DIFF=0`）
- **修正提交**：`9af39645d11731dbf922c30281f140ab1cf3df79`（`fix(m1): align card descriptions with verified combat formulas`）
- **发布快照**：`rel_m1_baseline_v0` → `rel_m1_copy_aligned_v1`
- **状态**：`PASS`（7 张漂移卡共 9 处文案偏差已全部对齐，战斗数值变更 = `0`）

---

## 1. 真实战斗核公式核验（逐行引用 `resolver.py`）

| 机制 | `resolver.py` 代码位置 | 真实公式/数值 |
|---|---|---|
| 五行相生倍率（木→火→土→金→水→木） | `resolver.py:194` | **`×1.65`**（非 `×2`） |
| 火生土额外副作用 | `resolver.py:203` | **`hero_shield_delta += 8`**（非 `+10盾`） |
| 水生木额外副作用 | `resolver.py:211-212` | **`hero_heal_delta += 6` 且 `draw_delta += 1`**（非 `回8血`） |
| `CARD_EarthQuake` 破防值 | `resolver.py:247` + `card_catalog.json` | `break_power = 2`（普通卡默认 `1`，故“破防值×2”属实！） |

---

## 2. 全部 8 张含 `×2` 卡牌逐卡审定表

| `card_id` | 卡名 | 审定结论 | 旧文案 (`rel_m1_baseline_v0`) | 新文案 (`rel_m1_copy_aligned_v1`) | 数值变更 |
|---|---|---|---|---|---:|
| `CARD_EmberSlash` | 离火焚天斩 | **已修正（×2 漂移）** | `tag_zh`: `【火行】克金 · 木生火×2`<br>`desc_zh`: `...对【木印】触发木生火×2！` | `tag_zh`: `【火行】克金 · 木生火×1.65`<br>`desc_zh`: `...对【木印】触发木生火×1.65！` | `0` |
| `CARD_LavaBurst` | 赤霄天火阵 | **已修正（×2 漂移）** | `desc_zh`: `...触发木生烈火×2！` | `desc_zh`: `...触发木生烈火×1.65！` | `0` |
| `CARD_BronzeArc` | 庚金裂空剑 | **已修正（×2 漂移）** | `tag_zh`: `【金行】克木 · 土生金×2`<br>`desc_zh`: `...土生金碎盾×2！` | `tag_zh`: `【金行】克木 · 土生金×1.65`<br>`desc_zh`: `...土生金碎盾×1.65！` | `0` |
| `CARD_Superconduct` | 太白破军剑 | **已修正（×2 漂移）** | `desc_zh`: `...触发土生锐金×2暴击！` | `desc_zh`: `...触发土生锐金×1.65暴击！` | `0` |
| `CARD_FrostJar` | 玄水寒渊诀 | **已修正（×2 漂移）** | `tag_zh`: `【水行】克火 · 金生水×2`<br>`desc_zh`: `...金生水减攻×2！` | `tag_zh`: `【水行】克火 · 金生水×1.65`<br>`desc_zh`: `...金生水减攻×1.65！` | `0` |
| `CARD_ClockShield` | 厚土金钟罩 | **已修正（双重漂移：×2 & +10盾）** | `tag_zh`: `【土行】克水 · 火生土×2`<br>`desc_zh`: `...火生土再+10盾！` | `tag_zh`: `【土行】克水 · 火生土×1.65`<br>`desc_zh`: `...火生土×1.65并+8盾！` | `0` |
| `CARD_AnvilTemper` | 青木生息诀 | **已修正（双重漂移：×2 & 回8血）** | `tag_zh`: `【木行】克土 · 水生木×2`<br>`desc_zh`: `...水生木回8血！` | `tag_zh`: `【木行】克土 · 水生木×1.65`<br>`desc_zh`: `...水生木×1.65回6血并抽1牌！` | `0` |
| `CARD_EarthQuake` | 山岳镇邪印 | **属实保留（未修改）** | `desc_zh`: `【保留】全体11土伤+10护盾+破防值×2！...` | 保持原样（`break_power=2` 相对默认 `1` 确为 `×2`） | `0` |

---

## 3. 数值零漂移自动化验证与次级文案说明

1. **数值字段逐卡核验**：比对 `rel_m1_baseline_v0` 与 `rel_m1_copy_aligned_v1` 全部 24 张卡的 13 项战斗字段（`cost`, `damage`, `shield`, `draw`, `energy_gain`, `apply_status`, `temper_mult`, `starter_count`, `hits`, `apply_burn`, `retain`, `break_power`, `self_cost_hp`），**`numeric_diffs = 0`**。
2. **严格规则验证**：`validate_game_data_bundle(bundle_v1, strict_copy_as_blocker=True)` 返回 `passed=True, blocker_count=0, warning_count=0, copy_drift_count=0`。
3. **刻意延后的次级文案（保护边界）**：
   - `ue5_rift_echoes/RawAssets/card_catalog.json` 与 `card_art_renderer.py:999-1006` 中的 UE5 横幅贴图生成字符串（`UI_Banner_Guide`、`UI_Banner_Quench` 等）涉及 UE5 受保护资产重新烘焙与导入，不在 M1 范围，已明确登记待 **M5** 随 UE5 接入一并刷新。
