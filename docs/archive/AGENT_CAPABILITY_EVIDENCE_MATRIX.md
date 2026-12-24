# AI Agent 真实性核验矩阵 (`AGENT_CAPABILITY_EVIDENCE_MATRIX.md`)

> **核验原则**：不以类名、LangGraph 依赖或 Prompt 字符串作为完成依据；严格区分 **真正的 LLM Agent / Agent-assisted Workflow / Deterministic Automation / Rule-based System / Mock-Stub-Demo**。

| Agent / 模块 | 证据路径 | 真实分类 | 1.真实调用LLM | 2.动态规划 | 3.外部工具调用 | 4.依工具反馈调参 | 5.异常重试/超时 | 6.审批与权限 | 7.完整轨迹 | 8.独立评测集 |
| :--- | :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `PluggablePactLLMProvider` | `apps/forge_backend/services/llm_pact_provider.py` | **Rule-based + 可选 LLM Override** | 可选（默认 `local` 不调 LLM；切 `ollama`/`openai_compatible` 可调） | 否 | 否（仅输出 DSL JSON） | 否 | 有（异常回退 `local`） | 经 `PactForgeCompiler` 校验 | 写 `forged_cards_history.json` | 100 局 CRN（非 LLM 评测集） |
| `config_gen_graph.py` | `apps/forge_backend/agents/config_gen_graph.py` | **Deterministic Automation (LangGraph)** | **否**（`httpx/openai=False`） | 否（固定节点图） | 模拟/内部校验 | 否（固定重试流） | 有 | 有（HITL 中断） | 有 | 单元测试 |
| `phase14_balance_agent.py` | `apps/forge_backend/agents/phase14_balance_agent.py` | **Deterministic Automation + Rule-based System** | **否** | 否（规则诊断+预设候选表） | 调用 `ContentReleaseManager` 与 8-Bot 仿真 | 否（单轮诊断→校验→发布） | 有（6 类确定性拒绝门禁） | **有**（隔离通道 + `PENDING_HUMAN_APPROVAL`） | **有**（`balance_agent_patch_log.json`） | **有**（360+120 局 CRN + 6 负向门禁） |
| `phase15_build_candidate.py` | `apps/forge_backend/agents/phase15_build_candidate.py` | **Deterministic Automation** | **否** | 否 | 调用 `BalancePatchValidator` + `ContentReleaseManager` | 否 | 有（Schema+范围校验） | 有（隔离通道 `phase15`） | 有（`release_audit.jsonl`） | 单元测试 |
| `phase15_qa_agent.py` | `apps/forge_backend/agents/phase15_qa_agent.py` | **Deterministic Automation** | **否** | 否 | 调用视觉防火墙 + Pillow 图像统计 | 否 | 有（缺失文件/超时报 `False`） | 只读检测 | 有（`qa_agent_report.json`） | 无独立 QA 基准集 |
| `phase15_content_agent.py` | `apps/forge_backend/agents/phase15_content_agent.py` | **Deterministic Automation** | **否** | 否 | 调用视觉防火墙脚本 | 否 | 有（哈希不匹配报异常） | 只读台账 | 有（`content_agent_ledger.json`） | 无 |
| `CopilotOrchestrator` | `apps/forge_backend/copilot/orchestrator.py` | **Agent-assisted Workflow 底座** | **否**（当前为本地状态机/Mock 执行） | 否 | 调用 `CopilotToolRegistry` | 有限 | 有（幂等/崩溃恢复） | **有**（L0–L4 + 审批服务） | **有**（SQLite Trace） | Phase 1/1.5 对抗测试 |
| `MCP Server` | `apps/forge_backend/mcp/server.py`, `.mcp.json` | **Tool Protocol 基础设施** | N/A | N/A | 暴露工具给外部 Agent | N/A | 有（回滚接口） | 有（RBAC） | 有 | `test_mcp_server_and_rollback.py` |

### 核心结论（去水分版）
- **目前仓库中没有任何一个“自主多步调用云端 LLM + 动态规划 + 根据工具结果实时反思改写”的 ReAct/Autonomous LLM Agent。**
- **真正跑通且极具工程含金量的是**：`Deterministic Automation + Rule-based Guardrails + Release Governance`（确定性自动化流水线 + 12 字段补丁契约 + 6 类负向拒绝门禁 + 不可变快照与 SHA-256 回滚）。
