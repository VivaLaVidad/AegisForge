# M1-1 统一游戏实体 Schema 设计 (`M1_CANONICAL_SCHEMA_DESIGN.md`)

- **核心实现**：
  - `apps/forge_backend/game_data/schemas/entities.py`（提交 `e4e3ed2`、`432bb65`、`f307324`）
  - `apps/forge_backend/game_data/validators/rules.py`（提交 `61b2f28`）
- **Schema 版本**：`liaozhai-game-data-v1`
- **架构状态**：`PASS`（纯 Python + Pydantic v2，零循环依赖，不耦合 `copilot` 或 UE5 模块）

---

## 1. 模块边界与职责声明

> **核心工程红线**：Schema 校验只保证**数据结构合法、枚举真实、取值越界拦截、危险字段拒绝与无损序列化**；Schema 校验通过**绝不代表战斗规则自洽或数值平衡**。业务规则由确定性校验器 `rules.py` 与共享战斗核 `liaozhai_combat_kernel` 负责，数值评估由配对 CRN 统计模块负责。

```
apps/forge_backend/game_data/
├── schemas/entities.py        # 4 类实体 Pydantic 严格模型 + 纯函数规范化 SHA-256
├── validators/rules.py        # 确定性业务规则 + 公式文案一致性静态检查
├── loaders/canonical_loader.py# 唯一权威加载器（Active Release 优先，SHA-256 强校验）
├── release/manifest.py        # 发布清单、状态机、Active Pointer 与审计模型
├── release/release_manager.py # 不可变快照创建、排他锁、原子切换与非破坏性回滚
└── balance/
    ├── crn_simulator.py       # 事件分流同步配对 CRN 三流派仿真器
    └── statistics.py          # Wilson 95% CI、Student-t 配对检验与方差缩减比
```

**无环依赖保证**：提交 `432bb65` 已移除 `entities.py` 对 `copilot.canonical` 的反向引用，形成严格有向无环图（DAG）：`copilot/tools.py`、`services/balance_auditor.py`、`services/card_art_renderer.py` → `game_data` → `liaozhai_combat_kernel`。

---

## 2. 四类核心实体模型

### 2.1 `CardEntitySpec`（兼容全部 19 项真实字段）
- **必填字段**：`card_id`（`^CARD_[A-Z][A-Za-z0-9_]{2,48}$`）、`name_zh`、`tag_zh`、`element`（`METAL|WOOD|WATER|FIRE|EARTH|PACT_GOLD`）、`cost`（0..5）、`target`（`SINGLE_ENEMY|ALL_ENEMIES|SELF`）、`damage`（0..100）、`shield`（0..100）、`draw`（0..5）、`energy_gain`（0..3）、`apply_status`、`temper_mult`（1.0..3.0）、`desc_zh`、`starter_count`（0..4）。
- **可选真实机制字段（仅按原数据存在时序列化，不强制填充破坏 Round-Trip）**：`hits`（1..6）、`apply_burn`（0..30）、`retain`（bool）、`break_power`（1..5）、`self_cost_hp`（0..30，严禁错名为 `hp_cost`）。
- **17 项真实 `SupportedStatusCmd` 枚举**（完全对齐 24 张卡与 `resolver.py`）：
  `NONE`, `MARK_FIRE`, `MARK_WATER`, `MARK_WATER_ALL`, `MARK_METAL`, `MARK_WOOD`, `MARK_EARTH`, `CHAIN_6`, `SHATTER_SHIELD`, `DOUBLE_BURN`, `TEMPER`, `THORNS_12`, `SHIFT_WEAK`, `FLOW_DRAW`, `KILL_MAXHP`, `SELF_BURN_3`, `SHIELD_SLAM`。
  - 明确拒绝错误枚举名 `THORNS_6`、`TEMPER_NEXT`。
- **溯源元数据（可选，不污染运行时 dict）**：`schema_version`、`content_version`、`source_ref`、`category`、`extensions`。

### 2.2 `EnemyEntitySpec`（兼容全部 17 项真实字段）
- **真实字段**：`slot`、`name`、`story`、`sprite_mi`、`mat`、`hp`、`shield`、`atk`、`element`（五行）、`weakness`（五行）、`stagger`、`xp`、`ore`、`skin_skill`、`base_pos`（3 元浮点坐标）、`initial_statuses`、`elite`。
- **向后兼容关键设计**：`enemy_id` 与 `boss` 设为 `Optional`（绝不强制旧 JSON 提供）；提供确定性派生方法 `resolved_enemy_id(wave_num)`（如 `ENM_W1_S0`）与 `is_boss_entity()`。

### 2.3 `WaveSpec` & `BestiaryCatalogSpec`
- `WaveSpec`：`wave`（正整数）、`title`、`subtitle`、`enemies`（非空 `list[EnemyEntitySpec]`）。
- `BestiaryCatalogSpec`：`version`、`title`、`waves`（非空）。

### 2.4 `EncounterSpec` & `EventsCatalogSpec`
- 严格贴合 `data/liaozhai_events.json` 真实结构：每条奇遇含 `id`、`title`、`story`、`tint`（`JADE|GOLD|CRIMSON|PURPLE`）、`options`（3 个 `EncounterOptionSpec`，含 `label`、`effect`、`desc`）。

---

## 3. 未知字段与安全策略

`entities.py:_partition_safe_extensions` 实现双重策略：
1. **危险/控制/拼写错误字段显式拒绝（Fail-Closed）**：拒绝 `__proto__`、`constructor`、`prototype`、`eval`、`exec`、`shell_cmd`、`python_code`、`override`、任何 `*_override`、任何 `simulate_*`、任何 `__*`，以及已知拼写误用 `hp_cost`（应为 `self_cost_hp`）。
2. **良性扩展字段无损保留**：合法未知扩展字段收口于 `extensions: dict[str, Any]`，并在 `to_runtime_dict()` 中无损还原，保障面向未来策划扩展的向前兼容。

---

## 4. 确定性规则校验层 (`validators/rules.py`)

| 规则 ID | 严重级别 | 检查内容 |
|---|---|---|
| `RULE_001_UNIQUE_CARD_IDS` | `BLOCKER` | 卡牌 `card_id` 唯一性 |
| `RULE_002_STARTER_DECK_COVERAGE` | `BLOCKER` | 剑修/符师/鬼道三流派初始牌组引用全部存在于目录 |
| `RULE_003_WAVE_CONTINUITY` | `BLOCKER` | 波次号从 1 开始严格连续且同波 `slot` 不冲突 |
| `RULE_004_ENCOUNTER_INTEGRITY` | `BLOCKER` | 奇遇 ID 唯一且每个奇遇具备有效选项与效果键 |
| `RULE_005_SHENG_MULTIPLIER_COPY_DRIFT` | `WARNING`（严格模式升为 `BLOCKER`） | 检查相生文案是否错误声称 `×2`（真值 `resolver.py:194` 为 `×1.65`），精准放行 `CARD_EarthQuake` 的 `破防值×2` |
| `RULE_005_SHENG_SIDEEFFECT_COPY_DRIFT` | `WARNING`（严格模式升为 `BLOCKER`） | 检查火生土（真值 `+8盾`，`resolver.py:203`）与水生木（真值 `回6血+抽1牌`，`resolver.py:211-212`）文案一致性 |
