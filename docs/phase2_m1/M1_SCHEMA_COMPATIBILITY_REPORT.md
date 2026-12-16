# M1 全量数据 Schema 兼容性验收报告 (`M1_SCHEMA_COMPATIBILITY_REPORT.md`)

- **验收测试**：`tests/test_m1_canonical_schemas_and_compatibility.py`（4 项测试全部 `PASS`）
- **状态**：`PASS`（100% 现有实体通过严格模式 Schema 校验，零数据丢失，未关闭任何严格校验）

---

## 1. 全量实体验收汇总

| 实体类别 | 真实总数 | 严格 Schema 通过数 | 失败数 | 无损 Round-Trip (`to_runtime_dict() == raw`) | 审计结论 |
|---|---:|---:|---:|---|---|
| 卡牌 (`CardEntitySpec`) | **24** | **24** | **0** | `True`（24/24 逐字段精确相等） | `PASS` |
| 波次 (`WaveSpec`) | **5** | **5** | **0** | `True`（5/5 精确相等） | `PASS` |
| 妖魔 (`EnemyEntitySpec`) | **10** | **10** | **0** | `True`（10/10 精确相等） | `PASS` |
| 奇遇 (`EncounterSpec`) | **4**（12 选项） | **4** | **0** | `True`（4/4 精确相等） | `PASS` |

---

## 2. Stage C 关键字段与枚举核验清单

| 核验项 | 真实数据证据 | Schema 处理结果 | 验证测试 |
|---|---|---|---|
| `break_power`（破防值） | `CARD_EarthQuake.break_power == 2` | 原样保留，范围 `1..5` | `test_m1_real_card_fields_and_status_enums_preserved_without_renaming` |
| `self_cost_hp`（自损血量） | `CARD_BloodPactSlash` (6), `CARD_PactForge_Storm` (4), `Phoenix` (5), `Aegis` (3) | 原样保留；显式拒绝误名 `hp_cost` | `test_m1_schema_rejects_wrong_enums_dangerous_keys_and_invalid_ranges` |
| `THORNS_12`（非 `THORNS_6`） | `CARD_BaguaMirror.apply_status == "THORNS_12"` | 允许 `THORNS_12`，拒绝 `THORNS_6` | 同上 |
| `TEMPER`（非 `TEMPER_NEXT`） | `CARD_AnvilTemper` / `CARD_PactForge_Aegis` | 允许 `TEMPER`，拒绝 `TEMPER_NEXT` | 同上 |
| `FLOW_DRAW` / `KILL_MAXHP` / `SELF_BURN_3` / `SHIELD_SLAM` | 分别对应 `FlowingWater` / `SoulHarvest` / `Overclock` / `ShieldSlam` | 全部纳入 `SupportedStatusCmd` | 同上 |
| `EnemyEntitySpec` 不强制 `enemy_id`/`boss` | 原始 JSON 无此两键 | 设为 `Optional`，Round-Trip 不注入冗余键；提供 `resolved_enemy_id(wave_num=1) == "ENM_W1_S0"` | `test_m1_real_card_fields_and_status_enums_preserved_without_renaming` |

---

## 3. 反向负面输入拦截验证

| 恶意或错误输入 | 预期行为 | 实际测试结果 |
|---|---|---|
| `apply_status = "THORNS_6"` / `"TEMPER_NEXT"` / `"INVALID_CMD"` | 抛出 `ValidationError` | `PASS` |
| 危险键 `__proto__`、`override`、`git_branch_override`、`simulate_failure`、`eval`、`hp_cost` | 抛出 `ValidationError` | `PASS` |
| 负费用 `cost = -1` | 抛出 `ValidationError` | `PASS` |
| 良性未知扩展键 `custom_art_hint = "ink_gold"` | 收入 `extensions` 且 `to_runtime_dict()` 无损还原 | `PASS` |

---

## 4. 重要边界提醒

Schema 兼容性 `PASS` 仅证明全部 24 张卡牌、5 波 10 妖魔与 4 个奇遇在**结构与类型层**可被严格解析并无损还原；战斗行为正确性由 `tests/test_liaozhai_combat_kernel_and_bugs.py`（8/8 `PASS`）与 `rules.py` 确定性规则校验独立保证。
