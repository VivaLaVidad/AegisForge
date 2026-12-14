# PHASE1_5_RELIABILITY_REPORT — Phase 1.5 事务边界、并发与故障恢复报告

> **可靠性核心声明**：
> 1. **数据库事务无法与外部系统副作用构成原子事务**；本系统通过 `TX-Reserve`（DB 原子审批消费+`STARTED` 占位）→ 事务外副作用执行 → `TX-Complete`（SQL CAS 终态更新）明确分离边界，并对不确定结果采用 `UNKNOWN_OUTCOME` 禁自动重试 + 人工对账机制。
> 2. **单进程 SQLite 验证 ≠ 多 Worker / 分布式并发安全**；SQL CAS 已落盘至 SQL 层，但多 FastAPI Worker 生产部署仍需迁移至 PostgreSQL + `AsyncPostgresSaver`。

---

## 一、核心可靠性加固落地核验

| 编号 | 加固项 | Commit SHA | 代码位置与核心不变量 | 实测结论 |
|---|---|---|---|---|
| **P0-2** | 可信幂等与并发唯一键冲突 | `a854380` | `orchestrator.py:create_and_start_task`、`approvals.py:create_or_get_approval`、`tools.py:_resolve_existing_tool_call`：任务/审批/工具三层均校验规范化哈希；精准捕获目标唯一键 `IntegrityError`（`is_unique_constraint_violation`），绝不吞通用异常；明确区分 `SUCCEEDED`/`STARTED`/`FAILED`/`UNKNOWN_OUTCOME` | **`PASS`**（C-2 10 协程 0 `IntegrityError`；ADV-3/3b 返 `409` 且 L4 冲突不耗审批） |
| **P0-3** | `TX-Reserve` 单事务原子占位 + `TX-Complete` SQL CAS + 对账 | `1560841` | `tools.py:invoke`、`approvals.py:verify_and_consume_in_session`、`policy.py:authorize_in_session`：任务校验 + 幂等 + L4 审批消费 + `STARTED` 入库共处单一事务；回滚保证审批零误耗；新增 `mark_stale_started_as_unknown` 与 `reconcile_unknown_outcome` | **`PASS`**（模拟 `TX-Reserve` commit 失败审批 `consumed_at IS NULL` 且 `tool_calls=0`；Fault B/C 升级 `UNKNOWN_OUTCOME` 且 ADMIN 可对账） |
| **P0-4** | 任务状态机 SQL CAS 与单事务所有权 | `a40b071`, `bfd1b38` | `orchestrator.py:transition_task_in_session` 执行 `UPDATE copilot_task_runs SET ..., version=version+1 WHERE id=:id AND tenant_id=:t AND status=:s AND version=:v` 强制 `rowcount==1`；收口 `reject_approval` 与 `cancel_task` 至单一事务；修复回滚后 ORM 过期引发的 `MissingGreenlet` | **`PASS`**（C-4/C-5/C-6/C-7 全部并发竞态 DB 终态 100% 一致） |
| **P1-5** (审计 P1-4) | 终态任务清理 `pending_approval_id` | `e63f75f` | `orchestrator.py:get_pending_approval_id` & `get_pending_approval_ids_map` | **`PASS`**（ADV-13 终态恒返 `None`） |
| **P1-6** | 审批列表 SQL 过期同步与分页 | `87a9d13` | `approvals.py:list_approvals`：先 SQL 批量过期，再全条件 SQL 过滤后 `LIMIT/OFFSET` | **`PASS`**（1 旧 PENDING + 8 新 REJECTED 精准命中） |
| **P2-1** | 多中断点恢复与过期 409 语义统一 | `56a3f5a` | `orchestrator.py:resume_task` 检查 `if "__interrupt__" in result:` 并前置校验 `ap.expires_at` 返 `409` | **`PASS`**（双门禁审批流实测通过） |

---

## 二、A–F 六大故障窗口实测状态对照表

| 故障窗口 | 最终 Approval 状态 | 最终 ToolCall 状态 | 最终 Task 状态 | 恢复行为 | 副作用重复？ | 实测证据状态 |
|---|---|---|---|---|---|---|
| **A. 审批尚未消费前崩溃 / `TX-Reserve` 失败回滚** | `APPROVED` (`consumed_at=NULL`) | 0 条记录 | 保持 `WAITING_APPROVAL` | 可安全重发 `/resume` | **否（count=0）** | **`PASS`** (`test_p0_3_tx_reserve_rollback_never_burns_l4_approval`) |
| **B. `TX-Reserve` 提交 `STARTED` 后、handler 执行前崩溃** | `APPROVED` (`consumed_at!=NULL`) | `STARTED` → 恢复扫描升级 `UNKNOWN_OUTCOME` | 阻断重入 | 禁止自动重跑，需人工核验对账 | **否** | **`PASS`** (`test_fault_b_c_adv12_*`) |
| **C. handler 已执行外部副作用、落盘 `SUCCEEDED` 前崩溃 (ADV-12)** | `APPROVED` (`consumed_at!=NULL`) | `STARTED` → `UNKNOWN_OUTCOME` → ADMIN 对账 `SUCCEEDED` | 阻断重跑 | 外部标记文件计数恒为 `1`，重入抛 `ToolExecutionInProgressError` / `UnknownToolOutcomeError` | **否（marker=1）** | **`PASS`** (`test_fault_b_c_adv12_*`) |
| **D. 副作用工具超时/未知异常** | `APPROVED` (`consumed_at!=NULL`) | `UNKNOWN_OUTCOME` | `FAILED(UNKNOWN_SIDE_EFFECT_OUTCOME)` | 同键重入抛 `UnknownToolOutcomeError` 禁自动重试 | **否** | **`PASS`** (`test_scenario_d_unknown_outcome_blocks_automatic_retry`) |
| **E. 工具落盘 `SUCCEEDED` 后 HTTP 响应丢失 (ADV-6)** | `APPROVED` (`consumed_at!=NULL`) | `SUCCEEDED` | `SUCCEEDED` | 重发 `/resume` 幂等返 `200 idempotent_replay=True` | **否（count=1）** | **`PASS`** (`test_isolated_real_subprocess_restart_recovery_zero_duplicate_steps`) |
| **F. 同一审批 10 协程并发消费 (ADV-1)** | 仅 1 次 CAS 写入 `consumed_at` | 仅 1 条 `SUCCEEDED` | 一致 | 其余 9 协程被唯一键/CAS 拦截，零 `IntegrityError` | **否（count=1）** | **`PASS`** (`test_c1_c2_adv1_adv2_concurrent_l4_approval_and_tool_idempotency`) |

---

## 三、已知可靠性边界（绝不夸大）

1. **进程重启验证边界**：已通过 `test_isolated_real_subprocess_restart_recovery_zero_duplicate_steps` 完成**两个独立 OS Python 子进程**的真实跨进程恢复验证（`steps=6`、前置 4 步 0 重跑、副作用计数 `=1`）；但仍不等同于服务器断电级 `kill -9` 磁盘 fsync 压测（标 `NOT_RUN`）。
2. **多 Worker 并发边界**：SQLite 单文件写锁不支持多 FastAPI Worker 高并发写；`asyncio.Lock` 仅作单进程优化，跨进程并发强一致性需在生产阶段切换至 PostgreSQL + `AsyncPostgresSaver`（标 `NOT_RUN` / `KNOWN_LIMITATION`）。
3. **僵死 `RUNNING` 后台定时回收器**：`mark_stale_started_as_unknown` 已实现方法接口，但常驻后台定时扫描 Cron/Worker 尚未部署（标 `DESIGNED_NOT_IMPLEMENTED`）。
