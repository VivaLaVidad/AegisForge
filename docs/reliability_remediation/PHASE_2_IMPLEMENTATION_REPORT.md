# Phase 2 实施报告（RT-03 调用前原子预算预留 + C-01 / C-03 / C-05 耦合加固）

- **实施分支**：`feat/95plus-unified-balance-loop`（基线 `8e0e0442e28725773ae5ec563b5f4191e8b22caf`）
- **授权范围**：仅 Phase 2（`RT-03` 调用前原子预算预留/结算/计费崩溃安全 + 与计费强耦合的 Phase 1 遗留项 `C-01`、`C-03`、`C-05`），未提前实施 Phase 3–10，未执行合并或推送
- **最终裁决**：**`VERIFIED_WITH_LIMITATIONS`**（全部 14 项 Phase 2 专项测试 + 43 项 Phase 1 回归测试合计 `57/57 PASSED, 0 failed, 0 skipped`；局限详见 `PHASE_2_KNOWN_LIMITATIONS.md`，包括仅运行专项测试集而非全仓回归、0 次真实云端付费 LLM 调用、外部供应商已产生费用不可逆等客观边界）

---

## 一、严格白名单内修改/新增文件清单

| 文件路径 | 类型 | 修改原因与核心改动 |
| :--- | :---: | :--- |
| `apps/forge_harness/state_store.py` | 修改 | 在现有 SQLite WAL 存储中新增 `budget_ledgers` 与 `budget_reservations`（含 `UNIQUE(request_id, execution_id, attempt)`）两张表，使 SQLite 成为跨进程唯一预算权威源；实现 `BudgetReservationState` 6 态严格状态机与 `ALLOWED_BUDGET_TRANSITIONS`、`reserve_budget_before_call()`（单事务 `BEGIN IMMEDIATE` 原子检查 Task + Global 双桶）、`settle_budget_reservation()`（按真实 `actual_usd` 结算并记录超支审计 `BUDGET_OVERRUN_SETTLED`）、`release_budget_reservation()`、`mark_budget_unknown_held()`、`reconcile_billing()`；同步修复 **C-03**（`admit_or_check_request` 遇到缺失租约审计先提交 `LEASE` 审计行再返回阻断信号，避免异常回滚吞审计）与 **C-05**（租约过期时若存在 `RESERVED` 或 `BILLING_UNKNOWN_HELD` 预留，严禁抢占；确认死进程时先将孤儿 `RESERVED` 冻结为 `BILLING_UNKNOWN_HELD` 并抛 `BillingReconciliationRequiredError`；新增 `extend_lease()` 供慢调用前续约）。 |
| `apps/forge_harness/model_router.py` | 修改 | 统一从 `state_store.py` 导出 `BudgetExceededError` 消除重复异常类；接入可选 `SQLiteHarnessStateStore`、`global_budget_limit_usd`、`global_scope_key` 与 `default_max_completion_tokens=2048`；新增 `estimate_prompt_tokens()`、`reserve_before_call()`、`settle_call()`、`release_call()`、`mark_call_billing_unknown()`；保持既有 `authorize_and_record()` 与 `generate_routing_ablation_report()` 100% 向后兼容。 |
| `apps/forge_harness/unified_balance_loop.py` | 修改 | 将预算预留严格前移至 `provider.generate()` 之前；为 `FakeDeterministicBalanceProvider` 与 `OpenAICompatibleBalanceProvider` 增加 `max_tokens` 硬上限透传与可单测 `build_request_payload()`（缺凭据改抛 `ProviderClientNonBillingError`）；落地网络/供应商错误分级结算（确定性 401/403/429/缺凭据 -> `RELEASED`，超时/断连/5xx/缺失 usage -> `BILLING_UNKNOWN_HELD` 且 0 自动重试）；落地真实超支结算即刻熔断阻断后续 Reflexion；新增 4 个 Phase 2 故障注入点；新增 `loop.reconcile_billing()` 独立计费对账入口；修复 **C-01**（全退出路径改为 SQLite 提交在前、`_write_trace_safe()` 在后，Trace `OSError` 写入 `result.trace_write_error` 绝不回滚已提交状态）；修复 **C-05**（慢调用前自动续约且未结算预留异常不盲目释放租约）。 |
| `apps/forge_harness/__init__.py` | 修改 | 导出新增 Phase 2 异常与枚举：`BillingReconciliationRequiredError`、`BudgetReservationConflictError`、`ProviderClientNonBillingError`、`BillingMode`、`BudgetReservationState`、`ALLOWED_BUDGET_TRANSITIONS`、`validate_budget_transition`。 |
| `tests/test_phase2_budget_governance.py` | **新增** | 独立 Phase 2 专项测试套件，覆盖 `P2-01`–`P2-14` 共 14 项测试（含真实 Windows `spawn` 多进程全局预算竞争、真实子进程 `os._exit(99)` 孤儿预留冻结、`C-05` 慢调用过期租约防抢占、`C-01` Trace I/O 隔离与 `C-03` 审计不回滚）。 |

**白名单外零改动核实**：`tests/test_95plus_unified_balance_loop.py`（无需改动即 11/11 通过）、`tests/test_reliability_remediation_p0_p1.py`（23/23 通过）、`apps/forge_harness/hitl_gates.py`、`apps/forge_harness/isolation.py`、`release_manager.py`、`runtime_release_adapter.py`、`resolver.py`、`sword_forge.py`、两张 `.umap`、正式 `active_release.json`、`docs/red_team_audit/*`、Phase 0/1 报告及 4 个历史副产物时间戳文件**均 100% 零改动**。

---

## 二、核心调用链关键变化（RT-03 + C-01 / C-03 / C-05）

```text
旧实现（Phase 1 / Phase 0 遗留计费缺陷）:
  execute()
    -> provider.generate(messages)                 [无 max_tokens 硬上限，未预留即外呼]
    -> router.authorize_and_record(actual_tokens)  [纯进程内内存账本，调用后事后拦截]
    -> _write_trace(result)                        [C-01: 先写 Trace 后提交 SQLite，磁盘 I/O 错可破坏提交]

新实现（Phase 2 整改后链路）:
  execute()
    1. admit_or_raise() [BEGIN IMMEDIATE]
         - C-03: 缺失租约时先提交 LEASE 审计行，再抛 ExecutionBlockedUnverifiedError
         - C-05: 若存在 RESERVED / BILLING_UNKNOWN_HELD 预留且租约过期：
             * 活进程 -> ExecutionInProgressError
             * 不明进程 -> ExecutionBlockedUnverifiedError
             * 死进程 -> 冻结孤儿 RESERVED -> BILLING_UNKNOWN_HELD (ORPHAN_RESERVED_FROZEN)
                         并抛 BillingReconciliationRequiredError（严禁抢占重呼）
    2. C-05: 慢调用前 extend_lease() 延长租约 TTL
    3. RT-03: router.reserve_before_call() [BEGIN IMMEDIATE]
         - 计算保守 worst_case_reserved_usd = estimate(prompt_tokens) + max_completion_tokens
         - 同时校验 Task 桶 + Global 桶：(committed + reserved + unknown_held + new_reserve) <= limit
         - 任一超限 -> 抛 BudgetExceededError（Provider 调用次数严格 = 0）
    4. [故障点 after_budget_reserve_before_provider_call]
    5. provider.generate(messages, max_tokens=max_out)
         - 确定性未计费错误 (401/403/429/缺凭据) -> release_call() -> RELEASED
         - 超时/断连/5xx/未知异常 -> mark_call_billing_unknown() -> BILLING_UNKNOWN_HELD (0 自动重试)
         - 响应缺有效整数 usage -> mark_call_billing_unknown(MISSING_PROVIDER_USAGE) -> BILLING_UNKNOWN_HELD
    6. [故障点 after_provider_response_before_settle_commit]
    7. router.settle_call(actual_prompt_tokens, actual_completion_tokens) [BEGIN IMMEDIATE]
         - 释放 reserved_usd，累加真实 actual_usd 到 committed_usd
         - 若 actual_usd > reserved_usd，记 BUDGET_OVERRUN_SETTLED 审计；若超限则立即 FAILED_BUDGET 熔断
    8. 后续验证 / CRN / HITL / Publish 与 Phase 1 一致
    9. C-01: 全退出路径一律 SQLite COMMIT 在前 -> _write_trace_safe() 在后（OSError 隔离到 trace_write_error）
```

---

## 三、三项耦合加固（C-01 / C-03 / C-05）关闭确认

1. **Finding C-01（Trace-after-Commit）**：已在 `unified_balance_loop.py` 全部退出路径落实先提交 SQLite 权威状态、再通过 `_write_trace_safe()` 写入 Trace；当 Trace 写入发生 `OSError`（模拟磁盘满/权限错误）时，已提交的 `SUCCEEDED` 状态、预算结算与 Release 状态均不受影响，`result.trace_write_error` 记录诊断信息（`P2-14` 验证通过）。
2. **Finding C-03（缺失租约审计不回滚）**：已在 `state_store.py` `admit_or_check_request()` 中改为返回 `RAISE_BLOCKED_UNVERIFIED` 决策指令，先正常 `COMMIT` 含 `LEASE` 审计行的事务，再由 `admit_or_raise()` 抛出 `ExecutionBlockedUnverifiedError`，确保审计记录 100% 持久化落盘（`P2-14` 验证通过）。
3. **Finding C-05（慢 LLM 调用过期租约防抢占）**：已在 `state_store.py` `admit_or_check_request()` 中将活跃 `RESERVED` / `BILLING_UNKNOWN_HELD` 预算预留纳入租约保护；即使租约过期，只要存在未结算预留，活进程返回 `ExecutionInProgressError`、不明进程返回 `ExecutionBlockedUnverifiedError`、确认死进程则冻结孤儿预留为 `BILLING_UNKNOWN_HELD` 并抛出 `BillingReconciliationRequiredError`，杜绝并发二次外呼或盲目重试（`P2-10`、`P2-13` 验证通过）。
