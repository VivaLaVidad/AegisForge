# GDD_STANDARD_AND_SCHEMA — 大厂级工业化 GDD 九大支柱规范与结构化 Schema

> **核心理念**：大厂标准 GDD 不是一篇给外行看的散文，而是一份**面向策划、程序、美术、音频、QA 五方协同的“可执行规格说明书”**。在 AegisForge 中，每一份 GDD 均以 **严格 Pydantic/JSON Schema 为唯一真源（`gdd_spec.json`）**，再确定性渲染为人类可读的 `GDD.md`，保证可校验、可 Diff、可追溯、可驱动下游实体生成。

---

## 一、九大支柱体系（A–I）与交付面向对照

| 支柱 | 名称 | 核心受众 | 必填核心字段（机器可校验） |
|---|---|---|---|
| **A** | **产品与体验定义** | 制作人 / 策划 | `game_positioning`, `target_audience`, `core_usp[]`, `competitor_benchmarks[]`, `target_platforms[]`（含硬件预算如中端核显/60fps）, `experience_goals[]`（每条必须绑定可测指标）, `retention_hypotheses[]`, `monetization_boundary`, `scope_in[]`, `scope_out[]` |
| **B** | **核心玩法设计** | 全团队 | `core_loop`（步骤+闭环时长）, `meta_loop`（局外/跨层循环）, `core_systems[]`（五行生克/打铁/画皮/八卦）, `player_inputs_and_feedback[]`, `win_conditions[]`, `loss_conditions[]`, `risk_reward_mechanics[]`, `difficulty_curve`（按 0–5 劫量化参数）, `onboarding_flow[]`（前 3 关渐进解锁）, `failure_feedback_and_retry` |
| **C** | **系统设计** | 系统策划 / 程序 | `systems[]`：每项必含 `system_id`, `goal`, `inputs[]`, `outputs[]`, `state_machine`（状态列表+合法迁移+终态）, `rule_tables[]`, `boundary_conditions[]`, `exception_handling[]`, `dependencies[]`, `module_interfaces[]`, `configurable_params[]`, `design_tradeoffs[]` |
| **D** | **数值设计** | 数值策划 / 程序 / QA | `attribute_definitions[]`, `formulas[]`（显式引用确定性内核函数如 `liaozhai_combat_kernel.resolve_card_on_target`）, `economy_sources_sinks[]`（铜钱/矿石/生命/能量）, `progression_curves[]`, `difficulty_scaling[]`, `drop_tables[]`（权重和校验=1.0）, `balance_targets[]`（目标胜率区间/流派极差上限）, `extreme_input_cases[]`, `simulation_spec`（配对 CRN 种子/局数/策略声明/95% CI/适用边界与非真实玩家声明） |
| **E** | **内容设计** | 内容策划 / 程序 | 严格引用结构化实体 ID（禁止仅写自然语言）：`archetypes[]`, `cards[]`, `enemies[]`, `waves_and_encounters[]`, `relics[]`, `events[]`, `quests_or_objectives[]`, `dialogues_or_lore[]`, `rewards[]`, `tutorial_steps[]`；全部遵循命名规范（`CARD_*`, `ENM_*`, `WAVE_*`, `EVT_*`, `REL_*`） |
| **F** | **UI/UX 与反馈设计** | UI / 客户端 / 交互 | `information_architecture`, `interaction_flows[]`, `screen_states[]`（`CLASS_SELECT`/`ACT_MAP`/`PLAYER_TURN`/`END_RESOLVE`/`SHOP`/`REST`/`EVENT`/`VICTORY`/`DEFEAT`）, `feedback_spec[]`（伤害跳字/顿帧/震屏/高光）, `visual_hierarchy`, `error_and_empty_states[]`, `accessibility_requirements[]`（字号/对比度/色盲符号）, `input_devices[]`（键鼠快捷键） |
| **G** | **美术与音频需求** | 美术 / TA / 音频 | `art_direction`, `visual_references[]`, `asset_specs[]`（分辨率/透明通道/贴图压缩/材质实例路径 `/Game/RiftTable/...`）, `animation_requirements[]`, `sfx_triggers[]`（触发事件→音频资源→响度上限）, `naming_conventions`, `asset_provenance_and_license[]`（**强制区分 `CONCEPT_ONLY` 与 `ENGINE_READY_ASSET`，严禁把概念图等同实装资产**） |
| **H** | **技术与制作交付** | 程序 / PM | `system_dependencies_dag`, `module_interfaces[]`, `data_structures[]`, `ue5_implementation_notes[]`, `performance_budgets`（帧率/内存/显存/包体）, `save_data_requirements`, `test_cases_seed[]`, `production_priorities`（P0/P1/P2）, `milestones[]`, `acceptance_criteria[]` |
| **I** | **QA 与上线验证** | QA / 运维 | `functional_acceptance[]`, `boundary_tests[]`, `numerical_verification_plan`, `compatibility_matrix`, `performance_benchmarks`, `usability_checks`, `playtest_plan`（真人试玩指标，区别于仿真）, `kpi_definitions[]`, `rollout_and_rollback_plan` |

---

## 二、顶层 `GDDDocumentSpec` 核心数据结构草案（Pydantic v2）

```python
class TraceableClaim(BaseModel):
    model_config = ConfigDict(extra="forbid")
    claim_id: str                       # e.g. "CLM_BAL_001"
    statement: str
    source_type: Literal["USER_REQUIREMENT", "CODE_EVIDENCE", "CRN_SIMULATION", "EXPLICIT_ASSUMPTION"]
    evidence_ref: str                   # e.g. "apps/liaozhai_combat_kernel/resolver.py#L87" or "ASSUMPTION:target_52pct"

class BalanceTargetSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")
    target_id: str                      # e.g. "BAL_T0_WINRATE"
    calamity_tier: int                  # 0..5
    archetype_id: str                   # "ALL" | "SWORD" | "TALISMAN" | "GHOST"
    metric: Literal["win_rate", "avg_turns_to_clear", "hp_remaining_ratio", "archetype_winrate_spread"]
    min_value: float
    max_value: float
    simulation_runs: int                # >= 200 paired CRN runs
    confidence_level: float = 0.95
    caveat: str                         # 强制声明：仿真胜率仅反映策略 Bot 表现，不等同真实玩家留存/体验

class GDDDocumentSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")
    schema_version: Literal["aegis-gdd-v1"] = "aegis-gdd-v1"
    gdd_id: str                         # e.g. "GDD_LIAOZHAI_SLICE_001"
    version: str                        # SemVer e.g. "1.0.0-draft.1"
    status: Literal["DRAFT", "QUALITY_GATE_PASSED", "APPROVED_FROZEN", "SUPERSEDED"]
    parent_version: str | None = None
    approval_id: str | None = None      # 关联 CopilotApprovalRecord.id
    task_id: str                        # 关联 CopilotTaskRun.id

    product_and_experience: ProductExperienceSection       # 支柱 A
    core_gameplay: CoreGameplaySection                     # 支柱 B
    systems: list[SystemDesignSpec]                        # 支柱 C
    numerical_design: NumericalDesignSection               # 支柱 D
    content_design: ContentDesignSection                   # 支柱 E（引用实体表）
    ui_ux_design: UIUXDesignSection                        # 支柱 F
    art_audio_requirements: ArtAudioSection                # 支柱 G
    tech_and_production: TechProductionSection             # 支柱 H
    qa_and_release: QAReleaseSection                       # 支柱 I
    traceability_links: list[TraceableClaim]               # 全文关键决策追溯表
```

---

## 三、命名规范与版本冻结规则

1. **全局实体前缀规范**：卡牌 `CARD_*`、敌人 `ENM_*`、波次 `WAVE_*`、流派 `ARCH_*`、奇遇 `EVT_*`、遗物 `REL_*`、系统 `SYS_*`、指标 `BAL_*`、测试用例 `TC_*`。
2. **版本冻结不可变性**：一旦 `GDDDocumentSpec` 通过质量门禁并经 L4 人工审批进入 `APPROVED_FROZEN`，系统通过 `canonical.py` 计算 `gdd_sha256` 并写入不可变快照；任何后续修改必须递增 `version` 并创建新审批单，杜绝“审批后偷偷改文档”。
3. **影响面自动索引**：因为支柱 C/D/E/H/I 使用显式 ID 互相引用（而非纯文本段落），变更一张卡牌或一条公式时，确定性图遍历器可自动输出受影响的系统、遭遇波次、美术规格和 QA 用例清单。
