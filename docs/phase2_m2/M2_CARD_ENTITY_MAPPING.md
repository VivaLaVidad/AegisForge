# M2 卡牌实体映射报告 (`M2_CARD_ENTITY_MAPPING.md`)

- **垂直切片验证卡**：`CARD_EmberSlash`（离火焚天斩）
- **数据源版本**：`rel_m1_copy_aligned_v1`（`manifest_sha256 = 8f58cb6b181531e1...`）
- **状态**：`PASS`（全目录 24 卡 100% 无损映射并与后端 M1 `CanonicalGameDataLoader` 精确相等）

---

## 1. 垂直切片卡 `CARD_EmberSlash` 逐字段映射实证

| M1 Canonical JSON 字段 | `RuntimeCardEntity` 属性 | 实测运行时值 (`rel_m1_copy_aligned_v1`) | UE5 旧 `RawAssets` 对比 |
|---|---|---|---|
| `card_id` | `card_id` | `"CARD_EmberSlash"` | 一致 |
| `name_zh` | `name_zh` | `"离火焚天斩"` | 一致 |
| `tag_zh` | `tag_zh` | `"【火行】克金 · 木生火×1.65"` | **旧版为 `×2`，现已由 M1 发布驱动对齐** |
| `desc_zh` | `desc_zh` | `"造成14点离火伤害并挂【火印】。\n火克金破防！对【木印】触发木生火×1.65！"` | **旧版为 `×2`，现已由 M1 发布驱动对齐** |
| `element` | `element` | `"FIRE"` | 一致 |
| `cost` | `cost` | `1` | 一致 |
| `target` | `target` | `"SINGLE_ENEMY"` | 一致 |
| `damage` | `damage` | `14` | 一致（零数值篡改） |
| `shield` / `draw` / `energy_gain` | 同名属性 | `0` / `0` / `0` | 一致 |
| `apply_status` | `apply_status` | `"MARK_FIRE"` | 属于 17 项受支持枚举白名单 |
| `temper_mult` | `temper_mult` | `1.0` | 一致 |
| `starter_count` | `starter_count` | `2` | 一致 |
| *(溯源元数据)* | `release_id` / `manifest_sha256` | `"rel_m1_copy_aligned_v1"` / `"8f58cb6b181531e1..."` | **M2 新增版本溯源** |

---

## 2. 特殊真实字段与负面策略核验

| 验证项 | 对应真实卡牌 / 测试用例 | 映射结果 |
|---|---|---|
| `break_power` | `CARD_EarthQuake.break_power == 2` & `retain == True` | 无损保留 |
| `self_cost_hp`（严禁误映射 `hp_cost`） | `CARD_BloodPactSlash.self_cost_hp == 6`；输入含 `hp_cost` 直接报 `INVALID_ENTITY_DATA` | 精确防护 |
| `THORNS_12`（拒绝 `THORNS_6`） | `CARD_BaguaMirror.apply_status == "THORNS_12"`；输入 `THORNS_6` 直接报 `INVALID_ENTITY_DATA` | 精确防护 |
| 全部 24 卡等价性 | `ue_reg.export_runtime_catalog_dicts() == backend_cards` | **100% 字节/字典精确一致 (`PASS`)** |
| 未知扩展字段 | 非危险未知键保留在 `extensions` 并通过 `to_runtime_dict()` 无损导出 | 向前兼容 |
