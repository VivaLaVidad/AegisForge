# STAGE_C_PHASE2_PLAN_REVIEW — Phase 2 规划真实性、实体字段兼容性与 M1 准入独立审查

> **审查对象**：`docs/phase2_game_design/` 下全部 11 份规划文档，直接对照 `apps/liaozhai_combat_kernel/resolver.py`、`apps/forge_backend/services/balance_auditor.py`、`ue5_rift_echoes/RawAssets/card_catalog.json`、`data/liaozhai_bestiary.json`、`data/liaozhai_events.json` 及 `rift_table_game.py` 进行代码级交叉实证。

---

## 一、游戏现状核实（真伪逐项对照）

| Phase 2 规划声明 | 独立代码与数据实测结果 | 审查结论 |
|---|---|---|
| `balance_auditor.py` 与 `card_catalog.json` 存在双真源漂移 | 实测 `balance_auditor.py:20` 确从 `card_art_renderer.CARD_CATALOG` 导入，而 `rift_table_game.py:51` 读取 `ue5_rift_echoes/RawAssets/card_catalog.json`；**但经 Python 逐卡逐字段比对：`UE_COUNT=24, SIM_COUNT=24, ONLY_IN_UE=[], ONLY_IN_SIM=[], FIELD_DIFF_COUNT=0`** | **结构性双源隐患属实，但当前数值差异为 0**（M1 应在改动前统一单一真源） |
| `card_catalog.json` 文案“×2”与战斗核“×1.65”不一致 | 实测 `card_catalog.json` 中共有 **8 / 24 张卡**（`CARD_EmberSlash`, `CARD_LavaBurst`, `CARD_BronzeArc`, `CARD_Superconduct`, `CARD_FrostJar`, `CARD_ClockShield` 等）在 `desc_zh`/`tag_zh` 写 `×2`，而 `apps/liaozhai_combat_kernel/resolver.py:109` 实际相生倍率为 `×1.65`、相克 `×1.55` | **完全属实（实证确认）** |
| UE 5.9 工程真实存在 24 卡、5 波妖魔、4 奇遇、3 流派、10 层地图与共享战斗核 | 逐文件实测确认全部真实存在且有对应单元测试；但 `rift_table_game.py` 为 4,251 行（225 KB）单体文件且 L51–53 硬编码绝对路径 `D:/Workspace/AegisForge/...` | **完全属实** |

---

## 二、关键拦截发现：`GAME_ENTITY_DATA_MODEL.md` 草案与真实游戏 JSON 存在字段不兼容（新记为 `P2-Plan-1`，M1 开工必先修正）

对 `ue5_rift_echoes/RawAssets/card_catalog.json`（24 张卡）与 `data/liaozhai_bestiary.json`（5 波妖魔）执行全量键与枚举值扫描，暴露出 **`GAME_ENTITY_DATA_MODEL.md` 草案若直接启用 `extra="forbid"` 会导致现有 24 张卡和 5 波妖魔 100% 校验失败**：

1. **`CardEntitySpec` 字段缺失与命名不一致**：
   - 真实 `card_catalog.json` 全量 19 个字段：`['apply_burn', 'apply_status', 'break_power', 'card_id', 'cost', 'damage', 'desc_zh', 'draw', 'element', 'energy_gain', 'hits', 'name_zh', 'retain', 'self_cost_hp', 'shield', 'starter_count', 'tag_zh', 'target', 'temper_mult']`。
   - 规划草案遗漏了真实字段 **`break_power`**，且把真实字段 **`self_cost_hp`** 误写成了 **`hp_cost`**！
2. **`SupportedStatusCmd` 枚举严重漏缺与拼写偏差**：
   - 真实 `card_catalog.json` 全量 17 个 `apply_status` 值：`['CHAIN_6', 'DOUBLE_BURN', 'FLOW_DRAW', 'KILL_MAXHP', 'MARK_EARTH', 'MARK_FIRE', 'MARK_METAL', 'MARK_WATER', 'MARK_WATER_ALL', 'MARK_WOOD', 'NONE', 'SELF_BURN_3', 'SHATTER_SHIELD', 'SHIELD_SLAM', 'SHIFT_WEAK', 'TEMPER', 'THORNS_12']`。
   - 规划草案遗漏了 4 个真实命令（**`FLOW_DRAW`、`KILL_MAXHP`、`SELF_BURN_3`、`SHIELD_SLAM`**），且将 **`THORNS_12`** 误写为 `THORNS_6`、将 **`TEMPER`** 误写为 `TEMPER_NEXT`！
3. **`EnemyEntitySpec` 必填字段与真实 `liaozhai_bestiary.json` 冲突**：
   - 真实妖魔全量 17 个字段：`['atk', 'base_pos', 'element', 'elite', 'hp', 'initial_statuses', 'mat', 'name', 'ore', 'shield', 'skin_skill', 'slot', 'sprite_mi', 'stagger', 'story', 'weakness', 'xp']`。
   - 规划草案要求必填 `enemy_id`（正则 `^ENM_...`）和 `boss`，但真实 `liaozhai_bestiary.json` 中**并无 `enemy_id` 与 `boss` 字段**。M1 必须提供兼容基线读取的适配层（例如允许缺失 `enemy_id` 时按 `ENM_W{wave}_S{slot}` 确定性派生，或设兼容默认值），确保不破坏既有数据与 UE5 读取器！

---

## 三、GDD Schema 与 Vertical Slice 批判性评审

### 1. GDD Schema（`GDD_STANDARD_AND_SCHEMA.md` & `GDD_QUALITY_GATE.md`）
- **肯定**：A–I 九大支柱均有明确的结构化字段设计、命名规范、`TraceableClaim` 来源区分和 7 维确定性硬阻断规则（如 `CONS_002_DESC_MATH_DRIFT`），不依赖 LLM 拍脑袋打分。
- **提醒**：目前 9 支柱的内部子模型（如 `ProductExperienceSection`、`CoreGameplaySection` 等）在文档中只列了字段名表格与顶层类，M2 实施时必须把 9 个子模型全部落成严格的嵌套 Pydantic v2 类，不能偷懒降级为 `dict[str, Any]`。

### 2. Vertical Slice（`VERTICAL_SLICE_PROPOSAL.md`）批判性定性
- **它是否只是数据发布 Demo，还是真实可玩体验？**
  - **分段判定**：
    - 仅完成 **M1–M4** 时，它**确实只是一个后端策划 + 数值仿真 + 数据发布流水线**（尚无 UE 5.9 实机交互）；
    - 只有完成 **M5**（UE 5.9 `L_RiftTable_Main` 实机通过 `RiftTableRuntime` 加载 `active_release.json`，玩家在 3D 牌桌实际选流派、抽到并打出新设计卡牌、与重平衡妖魔完成回合制战斗至胜负结算，并采集到含 `release_id`/`bundle_sha256` 的 UE 日志与截图），才真正构成完整可玩纵向切片。
  - **潜在技术阻力**：`rift_table_game.py` 达 4,251 行且硬编码路径，M5 必须只做极窄的“数据加载入口适配（<30 行）”并带基线降级回退，切忌借 M5 重构整个 4,251 行 UE 表现层；同时因本机 UE 5.9 离线，M5 实机验收需人工启动编辑器配合。

---

## 四、Phase 2 M1 准入独立结论

- **M1 启动判定**：**`具备启动条件（READY WITH ONE PRE-CODING SCHEMA ALIGNMENT）`**。
- **M1 必须严格遵守的 4 项约束**：
  1. 开工第一步先修正上述 `CardEntitySpec` / `SupportedStatusCmd` / `EnemyEntitySpec` 字段对齐（使现有 24 卡 + 5 波妖魔 + 4 奇遇 100% 零报错通过严格 Schema 校验）；
  2. M1 **严禁修改 `ue5_rift_echoes/` 内任何文件与游戏玩法逻辑**（保持受保护路径 `DIFF=0`）；
  3. M1 配对 CRN 仿真必须明确区分策略 Bot 口径、使用严格配对随机种子、输出三流派分项胜率、差值 $\Delta$、标准误 SE 与 95% 置信区间，并显式声明“模拟胜率不代表真实玩家留存/体验”；
  4. M1 仍不接入付费 LLM，纯确定性 Python + 完整 pytest 回归验证。
