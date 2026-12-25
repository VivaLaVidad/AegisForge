# AegisForge Agent 能力证据矩阵（A–E 严格分级）

> **分级定义**  
> - **A 级**：真实 LLM + 工具调用 + 状态流转 + 确定性验证 + 真实 Trace 落盘  
> - **B 级**：部分真实执行 + 确定性工作流（或可插拔 LLM 抽象，默认确定性生成器）  
> - **C 级**：确定性规则 / 仿真 / 安全门禁 / 引擎自动化脚本（无 LLM）  
> - **D 级**：Mock / Demo / Stub / 成本模拟  
> - **E 级**：历史实验或仅存在于早期文档/配置中

---

## 一、全仓 Agent 与控制平面模块逐项审定表

| 模块名称 | 真实源码路径与关键符号 | 是否真实调用 LLM | 严格等级 | 对应验证测试 / 产物 | 核心局限与防夸大红线 |
| :--- | :--- | :---: | :---: | :--- | :--- |
| **平衡反思 Agent（云端实测）** | `apps/forge_backend/agents/phase14_balance_agent.py:525-880` (`LLMBalanceReflexionRunner`, `BalancePatchValidator`) + `phase_b_tier2_guardrails.py` | **是**（真实 `httpx` 调用阿里云百炼 `qwen3.7-plus`，`is_mock=false`） | **A 级** | `scripts/eval_pass_k_stability.py`、`artifacts/phase_d4/pass_k_eval_summary.json`、`pass_k_traces.jsonl`、`artifacts/phase_a/eval_summary_qwen37_plus.json` | 仅离线批量运行，不进入实时帧循环；8 核心用例 `pass^3 = 75.0%`（`NORM-03/04` 波次索引存在偶发漂移） |
| **LangGraph ConfigGen 工作流** | `apps/forge_backend/agents/config_gen_graph.py:1-394` (`StateGraph`, `AsyncSqliteSaver`, `interrupt`, `DeterministicSelfHealingGenerator`) | 默认否（可插拔 `CandidatePatchGenerator` 抽象，默认确定性自愈生成器） | **B 级** | `tests/` Phase 1/2 LangGraph 断点恢复与自愈回归用例 | 严禁将默认 CI 跑通说成全节点均由真实 LLM 自主完成 |
| **确定性 Agent Harness 隔离层** | `apps/forge_harness/isolation.py:1-293` (`FileLockGuard`, `ReadBeforeWriteSnapshot`, `WorktreeTransaction`, `GameThreadSerialQueue`, `ParallelVerifyPool`) | 否（刻意零 LLM 保证确定性） | **C 级** | `tests/test_phase_d7_pdf_strict_harness.py` (`test_d7_01..03`)、`artifacts/phase_d7/worktree_rollbacks/` | 升级前：`FileLockGuard` 缺 `SIGKILL` 陈旧锁恢复；尚未作为统一执行主干直接包裹主业务平衡 Agent（**本轮 Stage E 核心修复项**） |
| **HITL 三道硬审批状态机** | `apps/forge_harness/hitl_gates.py:1-133` (`HITLGateController`, `GATE_1/2/3`) | 否（确定性持久化状态机） | **C 级** | `test_d7_04`、`scripts/run_gamebench_v1.py` (`GB-B10`/`GB-C08`) | 升级前：缺审批后执行中途崩溃的 `UNKNOWN` 对账状态（**本轮 Stage E 修复**）；为本地 JSON 持久化非企业 RBAC 平台 |
| **安全防越界红队护栏** | `apps/forge_harness/security_guard.py:1-213` (`SecurityGuard`, `SEC-01..SEC-10`) + `scripts/eval_security_redteam.py` | 否（零 LLM Fail-Closed） | **C 级** | `test_d7_06`、`artifacts/phase_d7/security_redteam_report.json`（`10/10` 拦截） | 覆盖 10 类已设计越权测试集，不等于对未知 0-day 攻击 100% 免疫 |
| **4 角色契约与三级模型路由器** | `apps/forge_harness/model_router.py:1-233` (`AGENT_ROLES`, `ThreeTierModelRouter`, `BudgetExceededError`, `$0.50` 硬熔断) | 否（路由策略、成本记账与 100 步消融模拟） | **C/D 级**（熔断器 C 级，降本数字 D 级模拟） | `test_d7_05`、`artifacts/phase_d7/model_routing_ablation.json` | **`89.9%` 降本来自基于 24 次真实云端 Token Profile 的 100 步消融模拟**，非生产线上多模型真实流量实测 |
| **UE 5.9 资产与视觉 QA 工具链** | `scripts/ue_asset_validator.py`、`scripts/dump_ue_asset_deps.py`、`scripts/asset_qa_validator.py`、`scripts/visual_regression_gate.py` | 否（故意零 LLM 实现毫秒级确定性门禁） | **C 级** | `ue_asset_validation.json` (`60/60`)、`asset_qa_report.json` (`57/57`)、`visual_regression_benchmark.json` (`12/12`, `77.92ms`) | 视觉回归为 12 类合成故障注入基准；57 张 UI 贴图为 Pillow/NumPy 程序化烘焙 |
| **400 局 CRN 平衡遥测引擎** | `scripts/phase_d5_balance_telemetry.py:1-690`（直调 `liaozhai_combat_kernel/resolver.py` + `sword_forge.py`） | 否（8 策略确定性共享随机种子仿真） | **C 级** | `artifacts/phase_d5/designer_balance_report.json` / `.md` | 真实内核仿真，但属于 Bot 策略代理指标，不可替代外部真人盲测 |
| **Phase 15 候选发布构建器** | `apps/forge_backend/agents/phase15_build_candidate.py:1-107`、`phase15_content_agent.py`、`phase15_qa_agent.py` | 否（固定规则补丁 + 校验封装） | **C 级** | `data/releases/snapshots/rel_p15_product_quality_candidate_v1/`、`channels/phase15_active_release.json` | 定向候选构建脚本，不宣称为自主 LLM Agent |
| **历史生产管线脚本（Phase 6/7/9/11）** | `phase6_monster_production_agent.py`、`phase7_paper_puppet_agent.py`、`phase9_wuxing_balance_analyst.py`、`phase11_asset_pipeline.py` | 否（确定性数据处理、音频合成、精灵图去底与校验） | **C/E 级** | `data/phase6_agent_production_trace.json`、`data/phase9_balance_analyst_evidence.json` | 属早期迭代产物，虽命名为 `*_agent.py`，本质为确定性生产管线脚本，简历中不将其包装为 LLM Agent |
| **MCP Bridge Adapter (CI)** | `apps/forge_backend/mcp/ue5_adapter.py` (`MockUE5Adapter` + Live HTTP) | 否 | **C/D 级** | 后端 API 与治理测试套件 | CI 单测走 `MockUE5Adapter`，真实 UE 操作走 Editor Python (`PythonScriptPlugin`) |
| **ComfyUI 工作流归一化** | `scripts/normalize_comfy_workflow.py` + `pipelines/comfy_workflows/*.api.json` | 否（JSON 模板规范化） | **C/D 级** | `tests/` 与 GameBench `GB-B01..B03` | 仅做版本化 JSON 模板校验与云端路由配置，未在 6GB 本地显卡执行扩散模型推理 |

---

## 二、核心结论（面试与简历防踩雷基准）

1. **真正调用大模型的只有一处核心闭环**：`LLMBalanceReflexionRunner`（真实云端 `qwen3.7-plus`，24 例对抗集 + 8×3=24 次 `pass^3` 实测），以及本轮 Stage E 将接入 `UnifiedBalanceClosedLoop` 的可插拔 `OpenAICompatibleBalanceProvider`（CI 下使用显式标注的 `FakeDeterministicBalanceProvider`，绝不冒充真 LLM）。
2. **为什么大量模块刻意做成“零 LLM 确定性层”？** 这是游戏工业化管线的**正确架构取舍**：LLM 只负责需要语义/设计推理的提案与反思环节，而权限拦截、数值边界、SHA-256 发布、资产校验、SSIM 视觉回归与 CRN 仿真必须零 LLM 确定性化，才能保证可复现、毫秒级延迟与 `0.0%` 非法逃逸。
