# Phase 15 — AI Agent 工程化报告
## Game Balance Agent × Game QA Agent × Game Content Agent

---

## 一、三大可运行、可审计 Agent 模块

1. **Game Balance Agent（[phase15_build_candidate.py](file:///D:/Workspace/AegisForge/apps/forge_backend/agents/phase15_build_candidate.py)）**：
   - 复用 `BalancePatchProposal`（12 字段契约）与 `BalancePatchValidator` 确定性门禁，针对 Phase 14 水系 `100%` 胜率异常生成 `P15-C01`（`CARD_FrostJar.shield: 5 -> 4`），通过 Schema 与范围校验后封版 `rel_p15_product_quality_candidate_v1`。
2. **Game QA Agent（[phase15_qa_agent.py](file:///D:/Workspace/AegisForge/apps/forge_backend/agents/phase15_qa_agent.py)）**：
   - 关联视觉防火墙（143 项 SHA-256）、PIE 运行日志与截图分辨率/亮度/对比度检测，输出 [qa_agent_report.json](file:///D:/Workspace/AegisForge/artifacts/phase15/qa_agent_report.json)。
   - 本轮诚实记录：因 UE 5.9 PIE 进程超时未产出 `phase15_ue5_pie_evidence.json`，QA Agent 如实判定 `overall_qa_passed = false, shots = 0/0`。
3. **Game Content / Asset Agent（[phase15_content_agent.py](file:///D:/Workspace/AegisForge/apps/forge_backend/agents/phase15_content_agent.py)）**：
   - 核验 `visual_baseline_sha256_manifest.json` 中全部 **143/143** 不可变宋代工笔/聊斋 2.5D 资产，输出 [content_agent_ledger.json](file:///D:/Workspace/AegisForge/artifacts/phase15/content_agent_ledger.json)（`status = VERIFIED_INTACT`），严格遵守不伪造资产生成归属的纪律。
