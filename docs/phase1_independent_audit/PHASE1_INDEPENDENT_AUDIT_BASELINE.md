# PHASE1_INDEPENDENT_AUDIT_BASELINE — Phase 1 独立技术尽调基线报告

> **审计时间**：2026-12-14  
> **审计路径**：`D:\Workspace\AegisForge`  
> **审计纪律**：严格只读，零源码/测试/配置修改、零 Git 写操作、零依赖变更、零数据库写入。

---

## 一、Git 仓库基线核验

| 项 | 实测结果 | 与历史报告比对 |
|---|---|---|
| **当前分支** | `feat/phase1-copilot-orchestrator` | 一致 |
| **HEAD 完整 SHA** | `fece102712579633f6a52dd9d28cdfbc3d5ec2d` | 一致（`fece102`） |
| **工作区与暂存区** | `git status --porcelain=v1` 为空（干净，0 未跟踪文件） | 一致 |
| **Tag 基线** | `baseline-2026-12-14`（`Pre-Phase-0 baseline`） | 一致 |
| **游戏与旧图差异** | `git diff feat/phase0-foundation..HEAD -- apps/liaozhai_combat_kernel ue5_rift_echoes apps/forge_backend/agents/config_gen_graph.py` = **`0 行`** | 一致 |

### 完整父子提交链（`git log --graph --pretty=format:"%H %P %s"`）
```text
* fece102712579633f6a52dd9d28cdfbc3d5ec2d (parent: 819cc010...) test(phase1): add comprehensive lifecycle, L0-L4 policy/approval, and cross-restart persistence tests
* 819cc0102217ad17504e852fc5e853083ac2cf2a (parent: cf588b68...) feat(phase1): add LangGraph CopilotOrchestrator, X-Request-ID middleware and 10 copilot REST APIs
* cf588b68598035844cf162e3c8fa694b43529485 (parent: 05f82816...) feat(phase1): add copilot state machine, trace redaction, CAS approvals, L0-L4 policy engine and governed tool registry
* 05f82816d3479a1b40865a0f7012f422e497d1a6 (parent: bd7ffb27...) feat(phase1): add copilot checkpoint config and 4 isolated copilot_* ORM tables
* bd7ffb27a0647c528362e80cf0cd75a090ffc185 (parent: 6fb00fbb...) [feat/phase0-foundation] refactor: extract shared liaozhai_combat_kernel and fix 3 runtime bugs
* 6fb00fbb914a61ef7dd2e3821397a7631f54ff26 (parent: a2fbf470...) refactor: guard toolset_registry import in aegis_tools for non-UE imports
* a2fbf470bfd83d3df35c954a093821d263b7e715 (parent: 2413fe01...) test: isolate AIGC forge endpoints and tests from production RawAssets
* 2413fe018e75f55ff416a6c5d9d8263e427648b9 (parent: 4a834273...) build: declare real runtime deps and align LLM env keys
* 4a8342735a8626855d5ab809fe19360ecd86312a (root)               [baseline-2026-12-14] chore: baseline snapshot of AegisForge before Phase 0 (audited state)
```

---

## 二、Phase 1 相对 Phase 0 完整文件差异（16 文件，+3,763 行）

| 文件路径 | 变更类型 | 新增行数 |
|---|---|---:|
| `apps/forge_backend/api/__init__.py` | 新增 | +1 |
| `apps/forge_backend/api/copilot_routes.py` | 新增 | +323 |
| `apps/forge_backend/copilot/__init__.py` | 新增 | +51 |
| `apps/forge_backend/copilot/approvals.py` | 新增 | +444 |
| `apps/forge_backend/copilot/orchestrator.py` | 新增 | +827 |
| `apps/forge_backend/copilot/policy.py` | 新增 | +148 |
| `apps/forge_backend/copilot/provider.py` | 新增 | +49 |
| `apps/forge_backend/copilot/state_machine.py` | 新增 | +245 |
| `apps/forge_backend/copilot/tools.py` | 新增 | +512 |
| `apps/forge_backend/copilot/trace.py` | 新增 | +252 |
| `apps/forge_backend/core/config.py` | 修改 | +4 |
| `apps/forge_backend/main.py` | 修改 | +52 |
| `apps/forge_backend/models/entities.py` | 修改 | +101 |
| `tests/test_phase1_copilot_lifecycle.py` | 新增 | +201 |
| `tests/test_phase1_copilot_persistence_and_trace.py` | 新增 | +197 |
| `tests/test_phase1_copilot_policy_and_approval.py` | 新增 | +356 |

---

## 三、运行环境、存活进程与数据库实际状态（重要差异披露）

### 3.1 Python 与关键依赖精确版本
`Python 3.12.7` | `fastapi 0.136.3` | `pydantic 2.11.10` | `sqlalchemy 2.0.23` | `aiosqlite 0.21.0` | `langgraph 1.1.3` | `langgraph-checkpoint-sqlite 3.0.3` | `PyJWT 2.12.1` | `bcrypt 5.0.0` | `pytest 8.4.2` | `httpx 0.28.1`。

### 3.2 服务端口与磁盘数据库实测差异

| 观测对象 | 实测结果 | 审计差异说明 |
|---|---|---|
| **FastAPI `:8080`** | 监听中（PID `14984`），但查询 `/openapi.json` 得 `LIVE_8080_TOTAL_ROUTES: 38`, **`COPILOT_ROUTES_IN_LIVE_8080: 0`** | **重大差异**：当前常驻运行的 8080 进程仍是 Phase 0 之前启动的旧实例，并未加载 Phase 1 的 10 条 `/api/v1/copilot/*` 路由。 |
| **UE 5.9 `:8000` / `:30010`** | 均未监听 | UE 5.9 离线；UE 兼容验证保持 `NOT_RUN`。 |
| **磁盘 `data/` 数据库** | 仅存在 `data/aegisforge_dev.db`（`172,032 B`，修改时间 `2026/12/13 15:27:56`）；**不存在 `data/copilot_checkpoints.db`** | **关键事实**：前序报告中的 `copilot_task_runs=1, steps=6, tool_calls=5, approvals=1` 与 `checkpoints=9, writes=25` 均来自独立临时目录（`tempfile.mkdtemp(prefix="p1_evi_")`），并保存在外部 Artifact 路径 `scratch/phase1_real_evidence.json`，并非写入 `data/aegisforge_dev.db`。 |
| **10 份 Phase 1 交付文档** | 全部存在于外部 Artifact 目录 `<EXTERNAL_ARTIFACT_DIR>\PHASE1_*.md`（大小 3.8KB–10.1KB） | 未纳入 `D:\Workspace\AegisForge` Git 仓库（克隆仓库无法直接看到这些文档）。 |
