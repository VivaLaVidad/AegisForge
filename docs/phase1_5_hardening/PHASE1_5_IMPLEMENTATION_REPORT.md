# PHASE1_5_IMPLEMENTATION_REPORT — Phase 1.5 安全与可靠性加固实施报告

> **分支**：`feat/phase1.5-hardening`（基于 `feat/phase1-copilot-orchestrator` `fece102`，原分支完整保留）  
> **日期**：2026-12-14  
> **受保护路径差异**：`apps/liaozhai_combat_kernel/`、`ue5_rift_echoes/`、`apps/forge_backend/agents/config_gen_graph.py` 严格 **`0 行差异`**  
> **Live `:8080` 进程**：`PID 14984` 严格未重启、未终止、未替换

---

## 一、两项基线核查问题正式闭环说明

1. **第 4 个 P2（`P2-4`）完整核查与处置**：
   - 依据 `PHASE1_INDEPENDENT_FINAL_VERDICT.md`，`P2-4` 由两部分组成：① Phase 1 既有 10 份报告存放于外部 Artifact 目录未入 Git 仓；② 本机常驻 `:8080`（`PID 14984`）仍跑旧版 38 路由代码，Live `:8080` 联合兼容性为 `NOT_VERIFIED`。
   - **本阶段处置**：① Phase 1.5 全部规划与交付文档（Stage A 4 份 + Stage B 8 份）全部落盘仓库 `docs/phase1_5_hardening/` 并提交入库；② 因用户明确“暂不授权重启、终止或替换 PID 14984”，Live `:8080` 重启**明确延后**，状态如实保持 `NOT_VERIFIED`（以独立隔离临时子进程重启测试补充跨进程实证，风险可控）。
2. **对抗验证编号差异（12 项 vs `ADV-1..ADV-13`）正式解释**：
   - 独立审计最初按任务书设定 12 个场景（`ADV-1`..`ADV-12`）；执行期间将 `ADV-3` 拆分为 `ADV-3`（工具层异参）与 `ADV-3b`（任务层异参），并额外追加 `ADV-13`（终态任务仍返 `pending_approval_id`），因此在 `PHASE1_TEST_QUALITY_AUDIT.md` 中共有 **14 行实测探针记录（13 个主编号 + 1 个子编号 `ADV-3b`）**。本阶段已将全部 **14 项探针** 100% 转化为永久自动化回归用例并全部 `PASS`。

---

## 二、小步提交清单一览（13 个原子代码/测试 Commit）

| # | Commit SHA | 对应缺陷 | 修改文件 | 核心实现符号 |
|---:|---|---|---|---|
| 1 | `6c4e5b9` | **P0-1** | `copilot_routes.py`, `tools.py`, `policy.py`, `orchestrator.py`, 3 个既有 Phase 1 测试 | 删除 `execution_payload_override`/`git_branch_override`/`simulate_*`；新增 `TASK_INPUT_SCHEMAS`（`extra="forbid"` + `_reject_forbidden_keys`）；`PolicyEngine.__init__(git_branch_provider=...)` DI 隔离 |
| 2 | `9f91b03` | **P1-1** | `state_machine.py`, `policy.py`, `orchestrator.py`, `trace.py`, `approvals.py`, `copilot_routes.py`, 2 个测试 | 新增 `TaskOwnershipError(403)`/`TaskAccessDeniedError(403)` 与 `assert_can_{read,cancel,resume}_task`/`assert_can_read_approval`；HTTP + Service 双层隔离；`/resume` 前置鉴权防毒杀 |
| 3 | `88e320a` | **P1-2** | **新增** `copilot/canonical.py`; `trace.py`, `tools.py`, `approvals.py`, `policy.py`, `orchestrator.py` | `canonicalize_value`/`canonical_json`/`compute_canonical_hash`（NFC、UTC ISO-8601、有限 Decimal/float、禁 NaN/Inf、命名空间+版本信封）+ `CopilotToolRegistry.normalize_arguments` |
| 4 | `a854380` | **P0-2, P2-2** | `entities.py`, **新增** `scripts/migrate_phase1_5_copilot.py`, `state_machine.py`, `orchestrator.py`, `approvals.py`, `tools.py`, `test_phase1_copilot_persistence_and_trace.py` | `CopilotTaskRun.request_hash` 可空列；`IdempotencyConflictError(409)`/`ToolExecutionInProgressError(409)`/`ToolPreviouslyFailedError(409)`/`TaskCASConflictError(409)` + `is_unique_constraint_violation`；全链路载荷哈希冲突 409 与唯一键并发回查；补全 `tenant_id` 过滤 |
| 5 | `1560841` | **P0-3** | `approvals.py`, `policy.py`, `tools.py` | `verify_and_consume_in_session` + `authorize_in_session` 并入 `tools.invoke` 单事务 `TX-Reserve`；`TX-Complete` SQL CAS；新增 `mark_stale_started_as_unknown` 与 ADMIN 专属 `reconcile_unknown_outcome` |
| 6 | `a40b071` | **P0-4** | `approvals.py`, `orchestrator.py`, `copilot_routes.py` | `CopilotOrchestrator.transition_task_in_session` 真 SQL CAS（`WHERE id AND tenant_id AND status AND version` 检 `rowcount==1`）；`approvals.py` 剥离任务表修改；`reject_approval` 与 `cancel_task` 单事务联锁 |
| 7 | `8685009` | **P1-3** | `trace.py`, `main.py`, `orchestrator.py` | `validate_or_generate_request_id`（`^[A-Za-z0-9._-]{1,64}$`）；`attach_request_id` 中间件含 500 兜底带有效 `X-Request-ID` |
| 8 | `f215c8c` | **P1-4** (审计 P1-5) | `trace.py`, `copilot_routes.py` | `is_sensitive_key`（连字符/驼峰/拆词归一化，防误伤 `author`/`token_usage`）+ 扩充 Basic/URL 凭据/Query/PEM 正则；补齐 `authorization_reason` 与 HTTP `exc.message` 脱敏 |
| 9 | `e63f75f` | **P1-5** (审计 P1-4) | `orchestrator.py`, `copilot_routes.py` | `get_pending_approval_id` 终态立返 `None` 且滤 `PENDING` 未消费未过期；`get_pending_approval_ids_map` 消除 `list_tasks` N+1 |
| 10 | `87a9d13` | **P1-6** | `approvals.py` | `list_approvals` 同事务先 SQL 批量过期同步，再将租户/主体/状态/任务/时间过滤全部下推 SQL `WHERE` 后再分页 |
| 11 | `56a3f5a` | **P2-1, P2-3** | `orchestrator.py`, `tools.py`, `test_phase1_copilot_lifecycle.py` | 工作流动态 `execution_mode`（`readonly_status_check -> "real_readonly"`）；`resume_task` 支持多中断点与 `APPROVED` 过期统一 `409`；L3 路径守卫拦截 `\`/UNC/`\x00` + `Path.resolve().is_relative_to` |
| 12 | `bfd1b38` | **并发实测新发现 Bug** | `approvals.py`, `tools.py` | 修复 C-5 并发竞态暴露的真实生产 Bug：`await session.rollback()` 后读取过期 ORM 属性 `rec.task_id` / `row.task_id` 触发 async SQLAlchemy `MissingGreenlet` 500 崩溃，改为回滚前缓存标量 ID |
| 13 | `c556459` | **永久回归测试** | 4 套新测试文件 (`+1,535 行`) | 覆盖 Unit / Security / 7 项并发（查 DB 终态）/ 6 类崩溃与真实双子进程重启 / 迁移脚本 / 14 项 ADV |

---

## 三、全量验证摘要与诚实边界

- **验证命令**：`python -m pytest tests/ -v`
- **退出码**：`0`
- **测试结果**：**`205 passed in 91.37s (0:01:31)`**（原有 180 非 Copilot 测试 + 8 项 Phase 1 测试 + 17 项 Phase 1.5 新测试，0 failed, 0 skipped）
- **明确边界**：
  - 所有写工具与提案生成仍为 **`MOCK_ONLY`**（未接真实 LLM、未接真实文件写）；
  - 多 Worker / PostgreSQL 并发为 **`NOT_RUN`**（当前仅在单进程 SQLite 上实证，明确不夸大为多进程并发安全）；
  - UE 5.9 PIE 为 **`NOT_RUN`**；
  - Live `:8080`（`PID 14984`）为 **`NOT_VERIFIED`**（未获重启授权）。
