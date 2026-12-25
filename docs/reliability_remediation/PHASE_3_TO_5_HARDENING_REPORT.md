# Batch 1（Phase 3–5）核心可靠性加固报告（RT-04 / RT-05 / RT-06 + C-02 / C-04）

- **工作分支**：`feat/95plus-unified-balance-loop`
- **批次验收状态**：**`VERIFIED_WITH_LIMITATIONS`**（全部 13 项 Batch 1 专项测试 + 57 项 Phase 1/2 回归测试合计 `70 passed, 0 failed, 0 skipped`；应用级 WriteGuard 明确声明非 OS 沙盒，SQLite + 文件系统回滚仍存在显式记录的跨资源崩溃窗口并通过物理对账收敛）

---

## 一、本批次修改/新增文件清单

| 文件路径 | 类型 | 改动说明 |
| :--- | :---: | :--- |
| `apps/forge_harness/state_store.py` | 修改 | 新增 `HITLTransitionConflictError`、单事务 `BEGIN IMMEDIATE` 条件原子迁移 `transition_hitl_gate_atomic()`（含 `WHERE status = ?` 与 `rowcount == 1` 校验及同事务审计）；新增 C-04 回滚两阶段提交 `commit_rollback_intent()` 与三表一致提交 `commit_rollback_completed()`（同步更新 `requests`、`release_operations`、`hitl_gates(GATE_3_RELEASE_PUBLISH)` 并释放租约）。 |
| `apps/forge_harness/hitl_gates.py` | 修改 | 全部 6 个写入口（`request_gate`、`approve`、`reject_for_rework`、`mark_execution_started`、`mark_execution_completed`、`mark_unknown_crash`）在挂载 SQLite 时统一走 `transition_hitl_gate_atomic()` 消除 TOCTOU；遗留 `reconcile_unknown()` 在 SQLite 存在关联 `UNKNOWN_PENDING_RECONCILIATION` 请求时拒绝绕过，强制走 `loop.reconcile()` 物理证据对账。 |
| `apps/forge_harness/isolation.py` | 修改 | 废弃独立 `_is_pid_alive` 实现，统一复用 `state_store.conservative_probe_process` 三态探测与 `get_process_creation_time`；升级 `FileLockGuard` 协议 v2（`lock_id` UUID、`owner_pid`、`owner_process_create_time`、`request_id`）、所有权校验 `release()`（绝不误删新持有者锁，冲突置 `release_conflict=True` 并返回 `False`）及独立 `.recover.lock` 串行化 fail-closed 陈旧锁恢复；新增 `PathBoundaryError`、`BaselineDriftError` 与 `ControlledWriteGuard`。 |
| `apps/forge_harness/unified_balance_loop.py` | 修改 | 接入 `ControlledWriteGuard` 守卫 Trace 写入与受保护基线哈希漂移校验；在 Trace 顶层补齐 `trace_path / request_id / run_id / candidate_release_id / release_idempotency_key` 关联键；升级发布校验失败回滚为 `commit_rollback_intent -> 物理回滚与验证 -> commit_rollback_completed`（支持 `before_rollback_fs_call` 与 `after_rollback_fs_before_db_commit` 故障注入，并在 `loop.reconcile()` 中识别 `ROLLBACK_PENDING` 磁盘回滚证据收敛至 `RECONCILED_FAILED`）。 |
| `apps/forge_harness/__init__.py` | 修改 | 导出 `HITLTransitionConflictError`、`PathBoundaryError`、`BaselineDriftError`、`ControlledWriteGuard`。 |
| `tests/test_phase3_to_5_reliability_hardening.py` | **新增** | 完整覆盖 `P3-01..P3-04`、`P4-01..P4-05`、`P5-01..P5-04` 共 13 项测试。 |
| `tests/test_95plus_unified_balance_loop.py` | 增强（1 处） | 在 `test_95p_07` 中，因 RT-04 禁止遗留 `hitl.reconcile_unknown()` 绕过 SQLite `UNKNOWN` 请求，故新增断言验证 `hitl.reconcile_unknown()` 抛出 `ReconciliationRequiredError`，随后改为通过 `restarted_loop.reconcile()` 完成物理证据对账（**增强而非弱化断言**）。 |

---

## 二、红绿测试证据

| 阶段 | 实际命令 | 退出码 | 结果 | 原始日志 |
| :--- | :--- | :---: | :--- | :--- |
| **红灯复现** | `python -m pytest tests/test_phase3_to_5_reliability_hardening.py -v --tb=short` | `1` | **`11 failed, 2 passed in 9.06s`** | `artifacts/logs/phase3_5_red_before_fix.log` |
| **绿灯验收** | `python -m pytest tests/test_phase3_to_5_reliability_hardening.py tests/test_phase2_budget_governance.py tests/test_reliability_remediation_p0_p1.py tests/test_95plus_unified_balance_loop.py tests/test_phase_d7_pdf_strict_harness.py -v --tb=short` | `0` | **`70 passed, 0 failed, 0 skipped in 50.25s`** | `artifacts/logs/phase3_5_green_targeted.log` |

---

## 三、能力边界与诚实声明

1. **RT-04 / C-04 跨资源边界**：SQLite 三表更新（`requests` + `release_operations` + `hitl_gates`）在单个 `BEGIN IMMEDIATE` 事务内原子提交，但与外部文件系统 `sandbox_releases/` 之间不是分布式事务；崩溃窗口通过 `ROLLBACK_PENDING` 意图持久化 + `loop.reconcile()` 物理磁盘核验收敛。
2. **RT-06 隔离边界**：`ControlledWriteGuard` 属于**应用级受控写入守卫**（覆盖路径穿越 `..`、符号链接/Windows NTFS Junction 逃逸、正式 `data/releases/` 禁写与受保护基线漂移拦截），**不等于操作系统级进程沙盒**；统一平衡闭环当前使用 `sandbox_releases` 沙盒目录隔离 + SQLite 事务 + `ControlledWriteGuard`，未在运行时主循环内启用 `WorktreeTransaction`（后者用于仓库级代码演化隔离）。
