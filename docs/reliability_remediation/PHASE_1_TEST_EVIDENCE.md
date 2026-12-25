# Phase 1 测试证据报告（先红灯复现 → 后绿灯验收）

> **诚实边界声明**：本轮按任务书第 十 节要求，**仅运行 Phase 1 针对性专项测试集（43 项）**，未运行全仓 387/398 项回归测试，**严禁将本次 43 项专项通过冒充全仓回归通过**；全部测试均使用离线 `FakeDeterministicBalanceProvider` 与临时目录，**0 次真实云端 LLM 调用，0 次真实 UE5 进程启动**。

---

## 一、原始测试命令与日志路径

| 阶段 | 执行环境 | 实际执行命令 | 退出码 | 结果 | 原始日志路径 |
| :--- | :--- | :--- | :---: | :--- | :--- |
| **1. 红灯复现（修改任何业务代码之前）** | Win11 / Py 3.12.7 / pytest 8.4.2 | `python -m pytest tests/test_reliability_remediation_p0_p1.py -v --tb=short` | `1` | **`20 failed, 1 passed in 2.51s`**（实证复现 `P1-01/02/03` 覆写 `UNKNOWN` 与 `P1-21` CLI 自动批准等真实缺陷） | `artifacts/logs/phase1_red_phase_before_fix.log` |
| **2. 绿灯验收（Phase 1 修复完成后）** | Win11 / Py 3.12.7 / pytest 8.4.2 | `python -m pytest tests/test_reliability_remediation_p0_p1.py tests/test_95plus_unified_balance_loop.py tests/test_phase_d7_pdf_strict_harness.py -v --tb=short` | `0` | **`43 passed, 0 failed in 32.68s`**（含 23 项新 P0 测试 + 11 项统一闭环测试 + 9 项既有 Harness/HITL 测试） | `artifacts/logs/phase1_green_targeted_tests.log` |

*(注：Windows 下 pytest 退出阶段存在 1 条非致命 `atexit` 临时目录符号链接权限警告 `PermissionError: [WinError 5]` on `%TEMP%\pytest-current`，不影响退出码 `0` 与全部 43 项测试断言。)*

---

## 二、23 项 Phase 1 P0 测试逐项结果与副作用次数断言表

| 编号 | 测试用例 | 红灯阶段 | 绿灯阶段 | 断言的 Provider 调用次数 | 断言的 `publish_release()` 次数 | 核心验证结论 |
| :---: | :--- | :---: | :---: | :---: | :---: | :--- |
| **P1-01** | `test_p1_01_unknown_blocks_execute_without_calling_provider_or_publish` | **FAILED**（旧代码未抛异常直接覆盖） | **PASSED** | 重启后 `0` | 重启后 `0`（审计 `0`） | `UNKNOWN` 在完整 `loop.execute()` 入口抛 `ReconciliationRequiredError` |
| **P1-02** | `test_p1_02_unknown_blocks_request_gate_overwrite` | **FAILED**（旧代码覆写为 `PENDING_APPROVAL`） | **PASSED** | N/A | N/A | `request_gate()` 抛 `ReconciliationRequiredError`，持久化保持 `UNKNOWN` |
| **P1-03** | `test_p1_03_unknown_blocks_approve_overwrite` | **FAILED**（旧代码覆写为 `APPROVED`） | **PASSED** | N/A | N/A | `approve()` 抛 `ReconciliationRequiredError`，持久化保持 `UNKNOWN` |
| **P1-04** | `test_p1_04_active_execution_rejects_concurrent_duplicate_without_polluting_to_unknown` | FAILED | **PASSED** | 执行者 2 为 `0` | 执行者 1 为 `1`，执行者 2 为 `0` | 并发重入抛 `ExecutionInProgressError`，原执行者保持 `IN_PROGRESS` 并最终 `SUCCEEDED` |
| **P1-05** | `test_p1_05_confirmed_dead_executor_transitions_in_progress_to_unknown` | FAILED | **PASSED** | 重启后 `0` | `0` | 过期租约 + 确认 `DEAD` 原子迁 `UNKNOWN` 并记审计 |
| **P1-06** | `test_p1_06_unverified_executor_stays_blocked_without_republish_or_false_death` | FAILED | **PASSED** | 重启后 `0` | `0` | 探测 `UNKNOWN` 抛 `ExecutionBlockedUnverifiedError`，保持 `IN_PROGRESS` + `EXPIRED_UNVERIFIED` |
| **P1-07** | `test_p1_07_same_request_id_same_payload_idempotent_replay` | PASSED | **PASSED** | 累计 `1` | 累计 `1` | 同 `request_id` 同 payload 幂等重放，复用相同 `release_idempotency_key` |
| **P1-08** | `test_p1_08_same_request_id_different_payload_raises_conflict` | FAILED | **PASSED** | 累计 `1` | 累计 `1` | 同 `request_id` 不同 payload 抛 `IdempotencyPayloadConflictError` |
| **P1-09** | `test_p1_09_crash_before_publish_call_no_duplicate_on_restart` | FAILED | **PASSED** | 重启后 `0` | 累计 `0` | `before_publish_call` 崩溃后重启迁 `UNKNOWN`，0 重复执行 |
| **P1-10** | `test_p1_10_crash_during_publish_no_blind_republish_on_restart` | FAILED | **PASSED** | 重启后 `0` | 崩溃前 `1`（回滚），重启后 `0` | `during_publish` 异常即时迁 `UNKNOWN`，重启拒绝盲目重发 |
| **P1-11** | `test_p1_11_rt08_crash_after_publish_before_sqlite_commit_reconciles_without_republish` | FAILED | **PASSED** | 重启与对账后 `0` | 严格累计 `1`（审计 `1`） | **RT-08 端到端通过**：发布落盘后崩溃 → `execute()` 迁 `UNKNOWN` → `reconcile()` 判 `RECONCILED_SUCCEEDED` → 再次 `execute()` 幂等重放 |
| **P1-12** | `test_p1_12_reconcile_complete_evidence_succeeds` | FAILED | **PASSED** | 对账 `0` | 累计 `1` | 四重物理证据齐备 → `RECONCILED_SUCCEEDED` |
| **P1-13** | `test_p1_13_reconcile_insufficient_evidence_stays_unknown` | FAILED | **PASSED** | 对账 `0` | 累计 `1` | 删除 `release_audit.jsonl` → `RECONCILIATION_INCONCLUSIVE`，保持 `UNKNOWN` |
| **P1-14** | `test_p1_14_reconcile_conflicting_evidence_stays_unknown` | FAILED | **PASSED** | 对账 `0` | 累计 `1` | 篡改 `active_release.json` `bundle_sha256` → `RECONCILIATION_INCONCLUSIVE`，保持 `UNKNOWN` |
| **P1-15** | `test_p1_15_reconcile_confirmed_unpublished_transitions_to_reconciled_failed` | FAILED | **PASSED** | 对账 `0` | 累计 `0` | 确认未发布且审计完整为 0 → `RECONCILED_FAILED` |
| **P1-16** | `test_p1_16_two_processes_same_request_id_single_executor_wins` | FAILED | **PASSED** | 仅 1 进程执行 | 双进程总计 `1`（审计 `1`） | 真实 Windows `spawn` 双进程竞争，仅 1 胜出，另 1 被阻断或重放 |
| **P1-17** | `test_p1_17_two_processes_same_idempotency_key_at_most_one_publish` | FAILED | **PASSED** | 仅 1 进程执行 | 双进程总计 `1`（审计 `1`） | 真实双进程并发同幂等键，至多发生 1 次发布副作用 |
| **P1-18** | `test_p1_18_process_exit_before_db_commit_leaves_no_partial_state` | FAILED | **PASSED** | N/A | N/A | 子进程 `BEGIN IMMEDIATE` 未提交即 `os._exit(99)`，重开库 0 脏行 |
| **P1-19** | `test_p1_19_corrupted_sqlite_database_fails_explicitly_without_silent_recreate` | FAILED | **PASSED** | N/A | N/A | 损坏 DB 显式抛 `StateStoreCorruptionError`，原损坏文件未被覆盖删除 |
| **P1-20** | `test_p1_20_restart_after_publish_execute_does_not_republish` | FAILED | **PASSED** | 重启后 `0` | 累计 `1`（审计 `1`） | 发布成功后重启再次 `execute()` 幂等重放，0 重复发布 |
| **P1-21** | `test_p1_21_cli_defaults_to_pending_approval_mode` | **FAILED**（旧 CLI 自动批准并发布） | **PASSED** | 离线 Fake | `0`（审计 `0`） | 默认 CLI `--approval-mode pending` 停在 `PENDING_APPROVAL`，不发布任何 Release |
| **P1-22** | `test_p1_22_state_machine_legal_and_illegal_transitions` | 新增 | **PASSED** | N/A | N/A | 7 条合法转换通过 + 9 条非法转换全部抛 `IllegalStateTransitionError` |
| **P1-23** | `test_p1_23_crash_during_reconcile_preserves_unknown_for_safe_retry` | 新增 | **PASSED** | `0` | 累计 `1` | 对账提交前崩溃保持 `UNKNOWN`，再次对账安全收敛 `RECONCILED_SUCCEEDED` |

---

## 三、既有测试兼容性验证（20 项）
- `tests/test_95plus_unified_balance_loop.py`：**11/11 PASSED**（含增强后的 `test_95p_07`）
- `tests/test_phase_d7_pdf_strict_harness.py`：**9/9 PASSED**（`test_d7_04` 独立模式 HITL 等零回归）
