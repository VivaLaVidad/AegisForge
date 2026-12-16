# PHASE2_TECHNICAL_ROADMAP_REVIEW — Phase 2 技术路线独立重评与阶段准入方案

> **核心原则**：不照搬旧路线、不为简历堆砌 Multi-Agent/ComfyUI、不同时启动多个大型子系统；以**“先止血底座，再打通一条真业务 + 真工具 + 真数据闭环”**为最高准则。

---

## 一、硬性前置门禁：Phase 1.5 加固冲刺（进入 Phase 2 前必过）

由于独立审计在 Phase 1 底座中证实了 **4 个 P0 与 6 个 P1 真实缺陷**，**严禁直接开始 Phase 2 业务编码**。必须先获得批准并完成约 **1.5–2 天** 的 **Phase 1.5 Hardening**：

1. **清除 P0-1 生产后门**：删除 `git_branch_override`、`execution_payload_override`、`simulate_*` 公开输入参数，改用测试专用 DI/Monkeypatch。
2. **修复 P0-2 幂等冲突与并发竞态**：任务/工具幂等表补 `request_hash` 校验（同键异参返 `409`）；先唯一键占位 `STARTED` 捕获 `IntegrityError` 再查重，并阻断遗留 `STARTED` 重复执行。
3. **修复 P0-3 跨事务原子性**：将 L4 审批消费与 `CopilotToolCall(STARTED)` 落盘合并进同一数据库事务；新增最小人工 `reconcile` 对账端点或显式阻塞策略。
4. **修复 P0-4 状态机 SQL CAS 与锁统一**：`_transition_task` 改为原子 SQL `UPDATE ... WHERE task_id = :id AND status = :old AND version = :v`；收口 `approvals.py:reject` 改由 Orchestrator 统一迁移任务状态；合并取消任务与取消审批为单事务。
5. **修复全部 6 个 P1**：补用户归属校验防跨用户 `/cancel` 与 `/resume` 毒杀（P1-1）；统一审批与工具执行的规范化哈希管线（P1-2）；`X-Request-ID` 正则与 ≤64 字符白名单（P1-3）；`get_pending_approval_id` 过滤 `status='PENDING'` 并消 N+1（P1-4）；增强脱敏器覆盖连字符/别名/异常消息（P1-5）；`list_approvals` 改为 SQL 过滤再分页（P1-6）。
6. **扫清 Phase 2 结构性阻碍（P2-1）**：`resume_task` 支持多 `interrupt()` 节点检查；`execution_mode` 改为按工作流动态声明；补充 12 项对抗测试为永久回归集，并重启验证 Live `:8080`。

---

## 二、五大候选方向 9 维度对比矩阵

| 评估维度 | 方向 A：Game Design Agent（卡牌/数值调优） | 方向 B：Game QA Agent（缺陷定位与回归） | 方向 C：UE5 Engineering Copilot（引擎自动化） | 方向 D：AIGC Asset Pipeline（ComfyUI 资产管线） | 方向 E：真实 LLM Provider Integration |
|---|---|---|---|---|---|
| **与 Phase 1 衔接度** | **极高**：天然复用 L0 读配置 → L1 提案 → L2 跑仿真 → L4 审批 → Trace 全链路。 | **高**：复用 L0 读日志/代码 → L2 跑 pytest → L1 报告，但 L4 审批价值较弱。 | **中**：依赖离线 UE5 进程与 Remote Control 稳定性，脱离本机编辑器即断链。 | **低中**：需全新引入 ComfyUI/显存管理/图像质检，与现有底座耦合最弱。 | **极高**：直接替换 `ProposalProvider` 空壳，让控制面真正驱动智能决策。 |
| **工程价值** | **极高**：直连共享战斗核 `liaozhai_combat_kernel` + 配对 CRN 统计检验，结果客观可证伪。 | **高**：日志分析与自动复现实用，但易退化为“LLM 读 pytest 报错总结”。 | **中高**：UE Python/Remote Control 具游戏特色，但单人环境易脆、调试耗时大。 | **中**：流程偏重资产管理与外部工具胶水，后端/Agent 工程纵深不如 A/E。 | **极高**：Structured Output、重试降级、Token/成本账本是所有 Agent 岗位地基。 |
| **中国求职市场价值** | **极高**：直接命中游戏数值策划工具链、AI 游戏研发 Agent、大模型应用工程师。 | **高**：游戏自动化测试 Agent 有专门岗位，但不如“设计+仿真+审批闭环”惊艳。 | **中高**：UE 工具工程师岗位看重，但更看重 C++/Slate/引擎底层而非纯 HTTP 包装。 | **中（偏 TA）**：对口 AIGC TA/美术管线，与软件工程背景后端/Agent 岗位匹配度偏次。 | **必备底线**：不接真实 LLM 始终只能算后端工作流，难以竞争 AI Agent 核心岗。 |
| **个人可实现性** | **极高**：纯 Python 确定性战斗核与仿真器已在仓库内就绪，无需额外硬件。 | **高**：可基于 pytest 与仿真日志落地。 | **中低**：强依赖本机开启 UE5.9（内存/显存占用高、崩溃风险高、难进 CI）。 | **低**：暂未安装 ComfyUI，本地显卡与风格一致性调试成本高。 | **极高**：1 个 OpenAI 兼容 API（如 DeepSeek/Qwen/Gemini）+ Pydantic 即可跑通。 |
| **开发成本** | **低–中**（1–1.5 周做出扎实闭环） | **中**（1.5–2 周） | **高**（2–3 周，大量引擎环境排障） | **极高**（3+ 周） | **低**（仅做单 Provider 轻量接入需 3–4 天） |
| **失败风险** | **低**：确定性规则校验与数值仿真兜底，即使 LLM 提案差也能被 L2 门禁拦下并量化。 | **中**：易落入“静态模板分析”，真正定位复杂代码 Bug 成功率不稳定。 | **高**：UE5.9 API 变更、PIE 卡死、远程端口离线直接导致演示失败。 | **高**：生图质量主观、易漂移，容易陷入“调图调一周”的无底洞。 | **低–中**：只要强制 Structured Output + 超时降级到 Stub，演示与测试均可控。 |
| **可测试性** | **极高**：规则合法性 + CRN 胜率/95% CI 均为纯数学客观断言，可做 Benchmark。 | **高**：可用人工注入 Bug 做回归基准。 | **低**：无法在无头 CI 稳定跑 UE5 PIE。 | **低**：美学一致性难以自动化客观断言。 | **高**：可区分确定性单元测试（Mock）与小样本真实模型评测集（记录真实 Token/延迟）。 |
| **面试可演示性** | **极佳**：现场输入调优诉求 → 自动读 24 张卡 → 跑前后对比 CRN → 呈现胜率从 96.8% 回落到目标区间的可视化差异 → 人工点批准 → 导出完整 Trace。 | **良好**：适合展示排障报告，但视觉与业务冲击力略逊于数值调优闭环。 | **高风险**：面试现场开 UE5 风险极大，一旦崩溃整场演示受挫。 | **一般**：面试官对“调生图接口”审美疲劳，更关注工程壁垒。 | **极佳（配 A 使用）**：Trace 里有真实模型版本、真实 Prompt 哈希、真实耗时与真实 Token/成本。 |
| **对现有游戏影响** | **极低（可控）**：所有配置变更先在沙箱拷贝/隔离分支跑仿真，L4 审批前零触碰正式配置。 | **极低**（只读为主）。 | **高**：直接操作编辑器关卡/资产存在损坏风险。 | **中**：可能污染游戏资产目录。 | **零**：纯后端 Provider 层。 |

---

## 三、最终路线推荐：主线 A + 辅助轻量化 E

- **推荐主线**：**方向 A — Game Design Agent（聊斋五行卡牌数值与规则研发闭环）**
- **推荐辅助**：**轻量化方向 E — Single-Provider Structured LLM Integration（单供应商结构化模型接入）**
- **延后队列**：方向 B（QA Agent）→ Phase 3；方向 C（UE5 编辑器只读检查与 PIE 采集）→ Phase 3/4；方向 D（ComfyUI 资产管线）→ Phase 5（仅当投递 TA/AIGC 管线岗时补齐）。

### 逐项回答 7 个核心决策问题

#### 1. 为什么现在做「A + 轻量化 E」？
- **补齐最大短板**：当前 Phase 1 最容易被面试官一针见血拆穿的两点是：① “全是 Mock 工具，没连真实游戏业务”；② “没接真实 LLM，本质还是确定性工作流”。「主线 A + 轻量 E」用最小代价同时消除这两个致命短板。
- **零环境阻塞**：无需安装 ComfyUI，无需常驻高占用的 UE 5.9，纯 Python 即可把 Phase 0 抽好的 `liaozhai_combat_kernel` 转化为可反复评测的真实工程闭环。

#### 2. 它解决什么真实问题？
- Phase 0 审计已证实《聊斋志异·五行铸剑》在 0 劫难度下存在严重数值失衡（胜率约 `96.8%`），且修改任意卡牌参数（费用/伤害/五行联动/删牌）后，人工难以预测其对三大流派（剑修/符师/鬼道）与 0–5 劫难度的连锁影响。
- Game Design Agent 解决的是游戏研发中高频且高价值的真实痛点：**把自然语言策划诉求，转化为受规则 Schema 约束的结构化卡牌/数值变更提案，并在合并前用配对 CRN 仿真给出带置信区间的量化回归报告，最终经人工审批落盘。**

#### 3. 为什么不先做 B、C、D？
- **不先做 B（QA Agent）**：QA Agent 缺少天然的 L4 高风险变更与数值对比价值；把 A 做完后，A 产出的规则校验器与仿真器正好可以直接作为 B 的基础设施复用。
- **不先做 C（UE5 Engineering Copilot）**：本机 UE 5.9 当前离线，引擎进程重且不稳定；在底座尚未打通真实业务和 LLM 前强绑 UE 编辑器，会把 70% 时间耗在环境排障上，性价比极低。
- **不先做 D（AIGC Asset Pipeline）**：用户背景是软件工程 2026 届本科，目标岗位偏向 AI Agent 应用开发与游戏工具链工程师而非纯美术/TA；在没装 ComfyUI 的前提下硬开 D 会严重偏离最高薪主赛道。

#### 4. 需要复用 Phase 1 哪些模块？
- 直接复用（Phase 1.5 修复后）：
  - `CopilotOrchestrator`（LangGraph `StateGraph` + `AsyncSqliteSaver` + `interrupt()` 暂停/恢复）；
  - `CopilotTaskStateMachine`（7 态生命周期 + SQL CAS）；
  - `PolicyEngine`（L0 读卡牌配置 → L1 生成提案 → L2 跑隔离 CRN 仿真 → L3 写隔离配置补丁 → L4 人工批准应用）；
  - `CopilotToolRegistry`（白名单 + Pydantic 校验 + 幂等冲突拦截 + `UNKNOWN_OUTCOME`）；
  - `CopilotApprovalService`（规范化载荷哈希绑定 + 一次性 CAS 消费）；
  - `CopilotTraceService`（全链路四表账本 + 脱敏导出 JSON）。

#### 5. 哪些模块需要改进？
1. **`orchestrator.py`**：将演示工作流拆到独立 `workflows/` 目录；解除 `execution_mode="mock"` 硬编码，支持 `deterministic` / `llm_assisted`；`resume_task` 支持多中断点。
2. **`provider.py`**：重构过度特化的 `ProposalProvider.draft_change_proposal(...)` 为通用 `StructuredLLMProvider` 接口（输入 `system_prompt` + `user_context` + `response_schema`，输出强类型 Pydantic 结果 + 真实 `LLMUsageMetadata(model, prompt_tokens, completion_tokens, latency_ms, estimated_cost_usd)`），保留 `DeterministicStubProvider` 作为离线单测与超时降级保底。
3. **`tools.py`**：拆出领域工具注册模块 `tools_game_design.py`，新增 4 个真实确定性工具：
   - `L0: read_liaozhai_cards_and_rules`（真实读取 24 张卡牌与规则快照）；
   - `L1/确定性校验: validate_card_patch_rules`（校验费用、五行枚举、机制合法性，绝不让 LLM 裁判游戏规则）；
   - `L2: run_paired_crn_balance_sim`（调用 `liaozhai_combat_kernel` 跑新旧配置配对 CRN 仿真，输出各流派胜率、差值 $\Delta$、标准误与 95% 置信区间）；
   - `L3/L4: apply_card_config_patch`（仅在审批后对隔离配置快照生成可回滚 Diff 并落盘，绝不直接覆盖 UE 正式源码）。
4. **`models/entities.py` / `trace.py`**：让 `CopilotTaskRun.token_usage` 写入真实模型账本（在 `mock`/`deterministic` 模式下仍保持 `null`）。

#### 6. 第一版（Phase 2.1）如何避免过度设计？
- **只接 1 个真实 LLM 供应商**（通过标准 OpenAI 兼容 HTTP 接口，支持配置切换模型名，不写多云路由/负载均衡）。
- **只做 1 条单编排图主工作流**（`game_design_balance_tune`），绝不拆多 Agent 聊天群。
- **不引入向量数据库 / 复杂 RAG**：24 张卡牌 + 战斗规则体量极小（< 8KB JSON），直接确定性注入结构化上下文远比强上 RAG 更准、更快、更稳定。
- **不引入 Redis / Celery / Kafka**：继续单机 FastAPI + SQLite（附清晰存储抽象边界），避免基础设施喧宾夺主。
- **不修改游戏战斗公式本体**：Phase 2 第一版只针对结构化数值参数做沙箱仿真与审批 Diff，严格保护游戏可玩性。

#### 7. 怎样形成真实可验证的面试证据？
1. **可复现的真实业务案例（任务 A/B Benchmark）**：
   - 例如“将 0 劫全流派平均胜率从 `96.8%` 调优至 `65%–75%` 目标区间，且三流派胜率极差缩小”，运行真实 LLM 生成 2–3 组结构化候选补丁 → 确定性规则器过滤非法提案 → 配对 CRN（如 200 局配对种子）输出改造前后胜率对比与 95% 置信区间 → L4 人工审批 → 导出含真实 `token_usage`、工具耗时与 Diff 的 Trace JSON。
2. **双层评测报告（绝不造假）**：
   - 层 1（CI 确定性测试）：使用 `DeterministicStubProvider` 100% 离线回归状态机、权限、审批防篡改与 CRN 统计计算；
   - 层 2（真实模型 Benchmark 实测记录）：运行 5–10 条标准策划调优任务，如实统计 **JSON Schema 合规率、规则合法率、首次仿真达标率、平均工具调用次数、平均延迟与真实 Token 成本**，连失败与降级案例一并留档。

---

## 四、推荐实施节奏（严格串行，每步带停机门禁）

| 阶段 | 范围 | 预计工期 | 强制退出门禁 |
|---|---|---:|---|
| **Phase 1.5（加固）** | 清零 4 个 P0 + 6 个 P1 + 多中断点修复 + 12 项对抗回归测试入库 + 重启验证 Live `:8080` | 1.5–2 天 | 全量测试 + 12 项对抗测试 100% PASS；安全/并发复核转 `PASS` |
| **Phase 2.1（轻量 E + 真实 L0/L2 工具）** | 重构 `StructuredLLMProvider`（1 个真实模型 + Stub 降级 + 真实 Token 账本）+ 接入真实读卡/规则校验/配对 CRN 仿真工具 | 4–5 天 | 真实单次调用跑通并产出带 95% CI 与真实 Token 消耗的 Trace JSON |
| **Phase 2.2（完整 A 闭环 + Benchmark）** | 打通 `game_design_balance_tune` 全流程（含隔离补丁 Diff 与回滚）+ 5 任务真实评测脚本与报告 | 4–5 天 | 产出可复现 Benchmark 数据集、实测胜率收敛前后对比、可现场稳定演示 |
