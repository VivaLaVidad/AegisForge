# GDD_QUALITY_GATE — 可执行、确定性的 GDD 七维质量门禁体系

> **设计红线**：**绝不允许使用“LLM 自评 95 分”作为质量门禁**。质量门禁由**确定性规则校验器 + 确定性仿真器（硬阻断）**与**结构化人工评审检查单（软评审）**双轨构成；任一硬阻断项不通过，编排图自动打回修改，**禁止进入 L4 人工审批与游戏实体导出阶段**。

---

## 一、七大质量维度与确定性检测规则

| 维度 | 权重（参考分，仅作诊断不替代硬阻断） | 确定性自动化检查规则（Python 代码执行） | 硬阻断条件（任一触发即 `BLOCKED`） | 必须人工评审项（Human Review） |
|---|---:|---|---|---|
| **1. 完整性 (Completeness)** | 15% | Pydantic `GDDDocumentSpec(extra="forbid")` 校验九大支柱 A–I 必填字段非空；检查 `scope_out`、`loss_conditions`、`rollback_plan`、`asset_provenance` 是否缺失 | 任一必填支柱或关键子项缺失、占位符文本（如 `"TODO"`/`"TBD"`/`"待定"`）出现 | 目标玩家画像、卖点差异化是否具备市场说服力 |
| **2. 一致性 (Consistency)** | 20% | 交叉引用图校验：① E 节引用的所有 `card_id`/`enemy_id`/`relic_id` 必须在实体清单定义且无孤儿 ID；② 文本描述的五行元素/费用/伤害/护盾与实体数值字段一致；③ 概率/掉落表权重和在 `[0.999, 1.001]` 内；④ 经济产出/消耗单位命名统一；⑤ 状态机无不可达状态与未声明死胡同 | 存在断链 ID、描述与数值冲突（例如文案写“×2 暴击”而内核实际为 `×1.65`）、权重和不为 1、卡牌费用/伤害越界或 0 费无限循环（复用 4 层防永动机检查） | 玩法循环节奏与剧情世界观（《聊斋志异》调性）是否自洽 |
| **3. 可实现性 (Implementability)** | 15% | 检查所有效果原语 `apply_status`/`target`/`action` 是否均在 `liaozhai_combat_kernel` 或已声明 UE 实现清单的受控枚举集合内；检查所有引用资产路径（`/Game/RiftTable/...`）是否在 UE 清单中存在或显式标为 `NEW_ASSET_REQUIRED` 并附带规格 | 出现引擎/战斗核不支持的未定义机制原语且未在 H 节列出技术改造任务；把概念图标记为已就绪实装资产 | 程序估算工期是否合理、UE5 性能预算是否贴合本机/目标硬件 |
| **4. 可验证性 (Verifiability)** | 15% | 检查 A 节每条 `experience_goals` 与 D 节每条 `balance_targets` 是否绑定至少 1 条量化指标、阈值区间与验证手段（CRN 仿真或 pytest 或 UE 验收脚本） | 存在“体验更爽”“难度适中”等无量化验收指标的悬空目标 | 平衡目标区间是否符合游戏类型定位 |
| **5. 可追溯性 (Traceability)** | 10% | 检查每项数值变更、核心机制与平衡目标是否关联 `TraceableClaim`（明确区分 `USER_REQUIREMENT` / `CODE_EVIDENCE` / `CRN_SIMULATION` / `EXPLICIT_ASSUMPTION`）；检查 CRN 目标是否带“非真实玩家”免责声明 | 关键数值无来源依据；混淆模拟胜率与真实玩家数据 | 假设前提（`EXPLICIT_ASSUMPTION`）是否被制作人认可 |
| **6. 可维护性 (Maintainability)** | 10% | 检查 `schema_version`、`version`（SemVer）、`parent_version`；计算变更 Diff 受影响实体/系统/测试的拓扑影响清单 | 缺少版本号或变更集未生成影响面分析报告 | 拆解粒度是否利于后续扩展（如新增第 4 流派或新章节） |
| **7. 可测试性 (Testability)** | 15% | 检查每条新增/修改规则与实体是否自动派生出至少 1 条确定性单元测试用例模板（正常+边界+异常）与 1 组配对 CRN 仿真配置 | 无法生成可执行校验用例或配对 CRN 仿真失败/胜率偏离 `balance_targets` 容忍带 | 手动试玩体验检查单（手感/UI 可读性/音效刺耳度）是否完整 |

---

## 二、门禁执行流程与输出结构

```python
class GateCheckFinding(BaseModel):
    model_config = ConfigDict(extra="forbid")
    rule_id: str                        # e.g. "CONS_002_DESC_MATH_DRIFT"
    dimension: str                      # 1 of 7 dimensions
    severity: Literal["BLOCKER", "WARNING", "INFO"]
    entity_ref: str                     # e.g. "CARD_EmberSlash"
    message: str
    suggested_fix: str | None = None

class GDDQualityGateReport(BaseModel):
    model_config = ConfigDict(extra="forbid")
    gdd_id: str
    gdd_version: str
    gdd_sha256: str
    passed: bool                        # True ONLY when blocker_count == 0
    blocker_count: int
    warning_count: int
    dimension_scores: dict[str, float]  # 由确定性规则通过率计算，绝非 LLM 拍脑袋打分
    findings: list[GateCheckFinding]
    crn_simulation_summary: dict[str, Any] | None
    human_review_checklist: list[dict[str, Any]]
```

### 真实案例预警（已从当前代码盘点中发现的典型不一致）
在 `ue5_rift_echoes/RawAssets/card_catalog.json:15` 中，`CARD_EmberSlash` 文案写着 `"对【木印】触发木生火×2！"`，而实际共享战斗核 `apps/liaozhai_combat_kernel/resolver.py:109` 中五行相生倍率为 `×1.65`！**`CONS_002_DESC_MATH_DRIFT` 确定性规则正是为自动揪出此类“策划文案与程序公式漂移”而设**，展现出远超普通 LLM 文本评审的真实工程含金量。
