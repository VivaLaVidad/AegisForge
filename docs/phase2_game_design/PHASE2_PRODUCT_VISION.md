# PHASE2_PRODUCT_VISION — AegisForge Game Design & Development Copilot 产品愿景与核心边界

> **文档性质**：Phase 2 只读技术规划（零游戏代码修改、零 UE5 资源改动、零真实 LLM 接入）  
> **承接底座**：基于 Phase 1.5 已通过加固的 `CopilotOrchestrator` + `TX-Reserve`/`TX-Complete` + SQL CAS + 统一规范化哈希 + L0–L4 权限与人工审批治理底座。

---

## 一、产品定位与双终态交付物

**产品名称**：`AegisForge Game Design & Development Copilot`

**一句话定位**：面向《聊斋志异 · 五行铸剑》UE 5.9 卡牌 Roguelike 项目的**受控 AI 游戏研发协作系统**——将策划目标转化为**可交付制作团队执行的工业级 GDD**，并经确定性验证与人工审批后，转化为 **UE 5.9 中可运行、可交互、可测试的真实游戏内容实体**。

### 两类强制可验证成果
1. **专业游戏策划成果（Production-Grade GDD）**：
   - 不是长篇散文或 Markdown 概念稿，而是结构化、Schema 约束、覆盖“产品定位 → 核心玩法 → 系统状态机 → 数值公式与 CRN 模拟 → 内容数据表 → UI/UX → 美术音频规格 → 技术交付 → QA 验收”九大支柱的**双形态交付物（JSON 真源 + 渲染版 GDD 文档）**。
2. **真实可运行游戏实体（Playable UE 5.9 Content）**：
   - 经过 Schema 校验、规则与数值仿真校验、依赖校验、L4 人工审批和版本留痕后，落盘为 UE 5.9 直接消费的版本化数据契约（`card_catalog.json` / `liaozhai_bestiary.json` / `liaozhai_events.json` / UE DataTable），并在 UE 5.9 PIE 实机关卡中加载、交互、战斗结算与回归验证。

---

## 二、核心工作流与铁律边界

```mermaid
flowchart LR
    A["游戏目标与约束输入"] --> B["设计需求分析 (L0/L1)"]
    B --> C["结构化 GDD 草案生成 (L1)"]
    C --> D["GDD 质量门禁 + 规则/数值 CRN 仿真 (L2)"]
    D -->|阻断项未过| C
    D -->|全部硬门禁 PASS| E["人工评审与版本冻结 (L4 HITL Interrupt)"]
    E -->|驳回| B
    E -->|批准并绑定 payload_hash| F["游戏实体数据生成与沙箱落盘 (L3/L4)"]
    F --> G["UE 5.9 只读/受控管线加载与自动化验证"]
    G --> H["PIE 实机验证与遥测回流"]
    H --> I["设计反馈与下一轮迭代"]
```

### 不可逾越的工程铁律
1. **职责严格分离**：
   - **LLM 负责**：需求拆解、竞品/体验假设分析、结构化 GDD 草拟、候选卡牌/遭遇/数值提案生成、差异与风险解释；
   - **确定性系统负责**：游戏战斗规则（`apps/liaozhai_combat_kernel/resolver.py`）、数值合法性、Schema 校验、随机数种子与配对 CRN 仿真、权限与状态机（`CopilotOrchestrator` + `PolicyEngine`）；
   - **人类策划/工程师负责**：设计冻结审批、高风险写入审批（L4）、体验主观终审。
2. **禁止直写正式游戏**：Agent 绝不允许将 LLM 原始输出直接写入 `ue5_rift_echoes/RawAssets/`、`data/` 或 UE `.uasset`，必须依次通过 **Schema 校验 → 规则校验 → 数值边界与 CRN 校验 → 资产引用依赖校验 → L4 人工审批 → 版本快照与可回滚写入 → 自动化测试**。
3. **单一可控编排图优先**：延续 Phase 1.5 已验证的“单 `CopilotOrchestrator` + 专业工具集 + 多中断点审批”，**绝不引入没有 Benchmark 证明价值的 Multi-Agent 聊天群**。

---

## 三、现阶段（Phase 1.5 后）与 Phase 2 目标态对照

| 能力维度 | Phase 1.5 现状（实证基线） | Phase 2 目标态（待批准实施） |
|---|---|---|
| **编排与治理底座** | `CopilotOrchestrator` + SQL CAS + `TX-Reserve` + 14 项 ADV 全部 `PASS` | 直接复用（零推倒），挂接领域工作流与多阶段审批门禁 |
| **模型能力** | `DeterministicStubProvider`（`MOCK_ONLY`，`token_usage=null`） | 接入 **1 个真实 Structured LLM Provider**（保留 Stub 离线降级 + 真实 Token/成本记账） |
| **GDD 能力** | `DESIGNED_NOT_IMPLEMENTED`（旧 `docs_gdd/` 为静态示例） | 9 支柱结构化 GDD Schema + 确定性 7 维质量门禁 + Markdown/JSON 双输出 |
| **数值验证** | `balance_auditor.py` 使用独立内置 `CARD_CATALOG`（与 UE JSON 存在双源漂移风险），且 0 劫胜率失衡 | 统一读取单一版本化真源；配对 CRN 按三流派 × 劫数输出胜率、差值 $\Delta$ 与 95% 置信区间 |
| **UE 5.9 落地闭环** | 24 张卡 / 5 波妖魔 / 4 奇遇已在 UE5.9 可玩，但与 Copilot 编排底座**未连线** | 端到端纵向切片：受控生成 1 套新/调优卡牌与遭遇配置 → 审批冻结 → 版本化导出 → UE 5.9 PIE 实机加载验证 |
