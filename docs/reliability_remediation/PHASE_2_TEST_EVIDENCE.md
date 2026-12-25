# Phase 2 测试证据报告（先红灯复现 → 后绿灯验收）

> **诚实边界声明**：本轮按 Phase 2 授权要求，**仅运行 Phase 2 + Phase 1 针对性专项测试集（57 项）**，未运行全仓 398+ 项回归测试，**严禁将本次 57 项专项通过冒充全仓回归通过**；全部测试均使用离线模拟 Provider 与临时沙盒目录，**0 次真实云端付费 LLM 调用，0 次真实 UE5 进程启动**。

---

## 一、原始测试命令与日志路径

| 阶段 | 执行环境 | 实际执行命令 | 退出码 | 结果 | 原始日志路径 |
| :--- | :--- | :--- | :---: | :--- | :--- |
| **1. 红灯复现（修改任何业务代码之前）** | Win11 / Py 3.12.7 / pytest 8.4.2 | `python -m pytest tests/test_phase2_budget_governance.py -v --tb=short` | `1` | **`14 failed in 0.81s`**（实证复现 `P2-01` 预算不足仍先调用了 `Provider (got 1)` 等真实缺陷） | `artifacts/logs/phase2_red_phase_before_fix.log` |
| **2. 绿灯验收（Phase 2 修复与 C-01 全路径补齐后）** | Win11 / Py 3.12.7 / pytest 8.4.2 | `python -m pytest tests/test_phase2_budget_governance.py tests/test_reliability_remediation_p0_p1.py tests/test_95plus_unified_balance_loop.py tests/test_phase_d7_pdf_strict_harness.py -v --tb=short` | `0` | **`57 passed, 0 failed, 0 skipped in 38.22s`**（14 项 Phase 2 新测试 + 23 项 Phase 1 P0 测试 + 11 项统一闭环测试 + 9 项既有 Harness/HITL 测试） | `artifacts/logs/phase2_green_targeted_tests.log` |

*(注：Windows 下 pytest 退出阶段存在 1 条非致命 `atexit` 临时目录符号链接权限警告 `PermissionError: [WinError 5]` on `%TEMP%\pytest-current`，不影响退出码 `0` 与全部 57 项测试断言。)*

---

## 二、14 项 Phase 2 专项测试逐项红绿对比表

| 编号 | 测试用例 | 红灯阶段 | 绿灯阶段 | 核心验证断言与副作用实证 |
| :---: | :--- | :---: | :---: | :--- |
| **P2-01** | `test_p2_01_insufficient_budget_blocks_before_provider_call` | **FAILED**（`Provider call_count == 1`） | **PASSED** | Task 预算不足时在调用前抛 `BudgetExceededError` 并转 `FAILED_BUDGET`，**Provider 调用次数严格 `0`**，SQLite 0 预留行 |
| **P2-02** | `test_p2_02_normal_reserve_and_settle_releases_unused_headroom` | FAILED | **PASSED** | 正常调用先预留 worst-case，结算后 `reserved_usd == 0`、`unknown_held_usd == 0`、`committed_usd == actual_usd`（真实释放多余 headroom），Trace 含预算记录 |
| **P2-03** | `test_p2_03_max_tokens_passed_to_provider_and_openai_payload` | FAILED | **PASSED** | `max_tokens` 硬上限透传至 `provider.generate()` 与 `OpenAICompatibleBalanceProvider.build_request_payload()` |
| **P2-04** | `test_p2_04_two_processes_global_budget_atomic_no_over_reservation` | FAILED | **PASSED** | 真实 Windows `spawn` 双进程并发竞争 `\$0.10` 全局桶（单次预留 ~`\$0.078`）：严格 **1 胜出、1 被 `FAILED_BUDGET` 拦截**，全局总花费 `<= \$0.10` |
| **P2-05** | `test_p2_05_multithreaded_same_request_id_single_reservation` | FAILED | **PASSED** | 4 线程同 `request_id` 并发竞争，全局严格仅发生 **1 次预留与 1 次 Provider 调用** |
| **P2-06** | `test_p2_06_deterministic_non_billing_client_error_releases_budget` | FAILED | **PASSED** | HTTP `401` / 缺凭据等确定性未计费错误自动 `RELEASED`，双桶 `reserved_usd` 与 `committed_usd` 均归 `0` |
| **P2-07** | `test_p2_07_timeout_or_5xx_holds_budget_as_unknown_and_blocks_retry` | FAILED | **PASSED** | `TimeoutError` 与 HTTP `503` 将预留冻结为 `BILLING_UNKNOWN_HELD`（`unknown_held_usd > 0`），**0 自动重试**（Provider 仅调用 `1` 次） |
| **P2-08** | `test_p2_08_missing_provider_usage_held_unknown_never_zero_settled` | FAILED | **PASSED** | 响应缺失 `prompt_tokens/completion_tokens` 冻结为 `BILLING_UNKNOWN_HELD`（`MISSING_PROVIDER_USAGE`），绝不按 `\$0` 伪结算 |
| **P2-09** | `test_p2_09_actual_overrun_recorded_truthfully_and_blocks_next_reflexion` | FAILED | **PASSED** | 真实花费超预留且超限额时如实记入 `committed_usd` + `BUDGET_OVERRUN_SETTLED` 审计，并立即熔断阻断第 2 轮 Reflexion（`call_count == 1`） |
| **P2-10** | `test_p2_10_real_process_hard_exit_after_reserve_freezes_orphan_to_unknown_held` | FAILED | **PASSED** | 真实子进程在 `after_budget_reserve_before_provider_call` 执行 `os._exit(99)` 硬退出；重启后探测死进程自动将孤儿 `RESERVED` 冻结为 `BILLING_UNKNOWN_HELD`（`ORPHAN_RESERVED_FROZEN`）并抛 `BillingReconciliationRequiredError` |
| **P2-11** | `test_p2_11_crash_after_response_before_settle_reconciles_cleanly` | FAILED | **PASSED** | `after_provider_response_before_settle_commit` 崩溃后重启冻结为 `BILLING_UNKNOWN_HELD`，人工调用 `reconcile_billing(RECONCILED_SETTLED)` 后精确收敛账本 |
| **P2-12** | `test_p2_12_reconcile_billing_boundaries_and_release` | FAILED | **PASSED** | 覆盖 `RECONCILED_RELEASED` 释放额度、非法决策/负金额/非 `BILLING_UNKNOWN_HELD` 态全部抛 `IllegalStateTransitionError` |
| **P2-13** | `test_p2_13_c05_slow_llm_expired_lease_blocks_preemption` | FAILED | **PASSED** | **C-05 实证**：慢调用期间租约过期但存在 `RESERVED` 预留，活进程探测阻断抢占（`ExecutionInProgressError`）、不明进程阻断抢占（`ExecutionBlockedUnverifiedError`），严禁并发二次外呼 |
| **P2-14** | `test_p2_14_c01_trace_io_isolation_and_c03_audit_not_rolled_back` | FAILED | **PASSED** | **C-01 + C-03 实证**：`before_trace_write_io_error` 注入 `OSError` 后 SQLite `SUCCEEDED` 与预算结算不受影响且 `trace_write_error` 有记录；缺失租约触发 `ExecutionBlockedUnverifiedError` 后 `LEASE` 审计行依然持久化存在 |

---

## 三、Phase 1 既有测试零回归验证（43 项）
- `tests/test_reliability_remediation_p0_p1.py`：**23/23 PASSED**（0 修改、0 弱化）
- `tests/test_95plus_unified_balance_loop.py`：**11/11 PASSED**（0 修改、0 弱化）
- `tests/test_phase_d7_pdf_strict_harness.py`：**9/9 PASSED**（0 修改、0 弱化）
