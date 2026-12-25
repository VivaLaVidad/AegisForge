# AegisForge 95+ 求职竞争力升级路线图

## 一、核心升级策略：做“一条真闭环”，不做“十个新模块”

审计表明，AegisForge 已经具备丰富的单点能力（真实云端 `qwen3.7-plus` 反思、400 局 CRN、UE 5.9 实机与 Release SHA-256 加载器、Harness 隔离/安全/HITL/预算），但最容易被资深面试官打穿的一句话是：
> **“你的 `apps/forge_harness/`（文件锁、Worktree、HITL、预算熔断、安全护栏）是真的统管了核心平衡 Agent 到候选 Release 再到 UE5 加载校验和回滚的全链路，还是只在单独演示脚本和单元测试里跑？”**

因此本轮升级严格围绕 **P0（可信度与口径清零）+ P1（统一 Harness 治理的端到端平衡生产闭环 + 崩溃/死锁恢复）** 展开，在隔离分支 `feat/95plus-unified-balance-loop` 交付零破坏、可复现、可现场演示的硬核升级。

---

## 二、分优先级改造清单

### P0：可信度与边界清零（零代码风险，本轮全部落盘）
1. 固化 `METRICS_SINGLE_SOURCE_OF_TRUTH.md`、`AGENT_CAPABILITY_EVIDENCE_MATRIX.md`、`GAME_RUNTIME_INTEGRATION_AUDIT.md`、`GAME_PRODUCT_QUALITY_GAP_MATRIX.md`，将“实测 / 模拟 / 合成 / 未验证”彻底隔离。
2. 严守受保护资产零漂移（两张 `.umap`、`apps/liaozhai_combat_kernel/resolver.py`、`data/releases/active_release.json`、`visual-baseline-approved` / `d81a44a`）。
3. 简历与面试防御手册全部升级为 100% 可回溯至源码与测试证据的防拷打口径，绝不编造 `OmniEdge` 或真人试玩数据。

### P1：唯一最高 ROI 工程升级 —— 统一 Harness 治理的端到端平衡生产闭环（本轮 Stage E 完整实现）
在隔离分支 `feat/95plus-unified-balance-loop` 完成 4 项精准改造：

| 改造编号 | 目标文件 | 解决的核心工程问题 | 验收标准 |
| :---: | :--- | :--- | :--- |
| **P1-1** | `apps/forge_harness/isolation.py` | 补齐 `FileLockGuard` 进程强杀（`SIGKILL`）后的 **陈旧锁自动恢复（Stale PID 存活检测 + TTL 过期清理与归档）**，避免永久死锁 | 活进程持锁仍抛 `LockAcquisitionError`；死进程且超 TTL 锁自动恢复并标记 `recovered_stale_lock=True`；既有单测 100% 兼容 |
| **P1-2** | `apps/forge_harness/hitl_gates.py` | 补齐审批通过后执行中途崩溃的 **`UNKNOWN_PENDING_RECONCILIATION` 状态机与幂等对账恢复**（`mark_execution_started` / `mark_execution_completed` / `mark_unknown_crash` / `reconcile_unknown`） | 崩溃状态持久化到 checkpoint JSON，重启后禁止盲目重跑，只能经明确对账流收敛为 `COMPLETED` 或 `ROLLED_BACK` |
| **P1-3** | `apps/forge_harness/unified_balance_loop.py` + `scripts/run_unified_balance_loop.py` | **将分散组件真正打通为一条可执行、可测试、可追踪、可回滚的统一闭环 `UnifiedBalanceClosedLoop`**：<br>1. `request_id` 持久化幂等受理（防重复副作用）<br>2. 可插拔 `BalanceLLMProvider`（显式标注 `fake_deterministic` vs `real_llm`，绝不伪装）<br>3. 前置 `ThreeTierModelRouter` `$0.50` 硬熔断 + `SecurityGuard` 安全拦截（防密钥泄漏/越界路径/改 `.umap`）<br>4. 真实调用 `BalancePatchValidator`（6 Static + Tier-2 不变量）+ 有界 Reflexion 重试 + Fail-Closed<br>5. 真实共享战斗核 `resolver.py` Paired CRN 前后对比仿真<br>6. `HITLGateController` `GATE_2_BRANCH_MERGE` & `GATE_3_RELEASE_PUBLISH` 硬门禁 + 崩溃对账<br>7. 隔离沙盒内通过 `ContentReleaseManager` 发布候选快照 + `RuntimeContentRegistry`（UE 5.9 纯 stdlib 真实加载器）校验 SHA-256/Schema + 一键确定性回滚<br>8. 输出统一结构化 Run Trace (`unified_run_<run_id>.json`) | 1. CLI 一键可跑通全链路并生成 Trace；<br>2. 绝不修改正式 `data/releases/active_release.json` 或任何 `.umap`；<br>3. 全链路每步状态、耗时、成本、CRN 前后指标、SHA-256 可审计 |
| **P1-4** | `tests/test_95plus_unified_balance_loop.py` | 补齐任务书第 6.3 节要求的 **11 项端到端与故障注入集成测试**（正常全闭环、LLM 超时、非法 JSON Reflexion/Fail-Closed、越界/无限循环参数拦截、重复请求幂等、HITL 驳回阻断、审批后崩溃 `UNKNOWN` 对账、`$0.50` 预算熔断、陈旧锁恢复 vs 活锁互斥、发布后回滚、官方 Release 与 `.umap` 零污染） | 全量 `pytest` **0 failed**（`387 + 11 = 398 passed`） |

### P2：后续演进项（诚实保留为下一步规划，本轮不虚构）
1. **3–5 人外部真人 Think-Aloud 试玩**：按 `docs/playtest/` 采集真实玩家记录后，一键运行 `python scripts/finalize_after_playtest.py` 翻绿 `HUMAN_PLAYTESTED`。
2. **PostgreSQL 真库环境复验（OpsPilot）**：在具备可用 Docker/PG 的机器上复跑 OpsPilot 14 项 PG 集成测试。
3. **UE 5.9 运行时层 C++/UMG 迁移**：若面向外部玩家独立分发 `.exe`，将客户端表现层从 `PythonScriptPlugin` 迁至原生 UMG/C++，继续复用现有 JSON Release 契约与后端 Harness。

---

## 三、分数预期（保守、实事求是）
- 完成 P0 + P1 后，AegisForge 在 **Agent 架构与真实性、Harness 与安全治理、工程质量与可复现性、简历与面试抗追问能力** 上将实现质变，预期真实综合分从 **`84.0`** 提升至 **`90–93 / 100`**；简历评分预期从 **`87.5`** 提升至 **`92–94 / 100`**。
- 若未完成外部真人试玩与独立 Shipping `.exe`，项目总分**诚实停留在真实证据区间（90–93 分），绝不人为粉饰为 96 分**。
