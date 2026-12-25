# Phase 2 预算治理与计费崩溃安全报告（RT-03 Budget Governance）

- **模块位置**：`apps/forge_harness/state_store.py`、`apps/forge_harness/model_router.py`、`apps/forge_harness/unified_balance_loop.py`
- **权威存储**：SQLite WAL（`synchronous=FULL`、`foreign_keys=ON`、`busy_timeout=5000`、`BEGIN IMMEDIATE`）
- **验证状态**：**`VERIFIED_WITH_LIMITATIONS`**（全部 14 项预算与计费崩溃测试离线通过；0 次真实云端付费调用）

---

## 一、双桶 SQLite 权威账本模型

### 1.1 `budget_ledgers`（桶级汇总表）
支持双桶并发隔离与原子校验：
- **Task 桶**：`scope_type = 'TASK'`，`scope_key = 'task:<request_id>'`，默认限额 `max_task_cost_usd = \$0.50`
- **Global 桶**：`scope_type = 'GLOBAL'`，`scope_key = '<global_scope_key>'`（默认 `global:default`），支持多进程共享全局预算上限

核心字段：
- `limit_usd`：预算上限
- `committed_usd`：已确认结算的真实花费（`SETTLED` + `RECONCILED_SETTLED`）
- `reserved_usd`：已预留尚未结算的在途占用（`RESERVED`）
- `unknown_held_usd`：计费结果未知的保守冻结占用（`BILLING_UNKNOWN_HELD`）

**可用余额公式**（在 `BEGIN IMMEDIATE` 事务内对 Task 桶与 Global 桶**同时**校验）：
```text
total_encumbered_usd = committed_usd + reserved_usd + unknown_held_usd
remaining_usd        = limit_usd - total_encumbered_usd
允许预留充要条件:      total_encumbered_usd + new_reserved_usd <= limit_usd
```

### 1.2 `budget_reservations`（逐次调用预留明细表）
- 唯一约束：`UNIQUE(request_id, execution_id, attempt)`（结合入场并发锁确保同 `request_id` 多线程并发仅产生 1 条预留）
- 关键审计字段：`reservation_id`、`billing_mode`（`SIMULATED | REAL_CLOUD`）、`provider`、`model`、`tier`、`estimated_prompt_tokens`、`max_completion_tokens`、`reserved_usd`、`actual_prompt_tokens`、`actual_completion_tokens`、`actual_usd`、`usage_source`、`state`、`http_status`、`error_code`、`error_detail`、`reconciled_by`、`reconciled_at_utc`、`reconcile_notes`、`reconcile_evidence_ref`。

---

## 二、预留状态机与合法转移表（`ALLOWED_BUDGET_TRANSITIONS`）

```text
                +---> SETTLED                (终态：正常返回有效 usage 并按真实费用结算)
                |
  RESERVED -----+---> RELEASED               (终态：仅限确定性未计费客户端错误，释放 reserved_usd)
                |
                +---> BILLING_UNKNOWN_HELD --+---> RECONCILED_SETTLED   (终态：人工核对账单确认已计费)
                                             |
                                             +---> RECONCILED_RELEASED  (终态：人工核对账单确认未计费)
```

任何非法状态转移（例如终态重复结算、对 `RESERVED` 直接调用计费对账、对账时提供负金额或未确认扣费却填非零费用等）均由 `validate_budget_transition()` / `reconcile_billing()` 显式抛出 `IllegalStateTransitionError`。

---

## 三、网络与供应商错误分类结算策略

| 异常类别 | 具体判定条件 | 预算状态处置 | 是否允许自动重试 |
| :--- | :--- | :--- | :---: |
| **确定性未计费客户端错误** | `ProviderClientNonBillingError`（缺少 API Key/Endpoint）、HTTP `400 / 401 / 403 / 404 / 422 / 429`、明确 `authentication_error` / `rate_limit_exceeded` | **`RELEASED`**（释放 `reserved_usd` 归还双桶额度） | 否（直接返回 `FAILED_LLM` / `RETRYABLE_FAILURE`） |
| **计费不确定错误** | `TimeoutError`、`ConnectionError`、Socket 重置、HTTP `5xx`、未知运行时异常 | **`BILLING_UNKNOWN_HELD`**（`reserved_usd` 转入 `unknown_held_usd` 保守冻结，持续占用额度） | **严格禁止自动重试** |
| **缺失/无效 Usage 字段** | 供应商返回成功响应但缺失合法非负整数 `prompt_tokens` 或 `completion_tokens` | **`BILLING_UNKNOWN_HELD`**（`error_code = MISSING_PROVIDER_USAGE`，严禁按 `\$0` 伪结算） | **严格禁止自动重试** |
| **进程硬崩溃（孤儿 `RESERVED`）** | 持有 `RESERVED` 的进程 `os._exit` / 断电，租约过期后重启并探测到原 PID `DEAD` | 原子冻结为 **`BILLING_UNKNOWN_HELD`**（审计 `ORPHAN_RESERVED_FROZEN`），抛 `BillingReconciliationRequiredError` | **严格禁止自动重试** |

---

## 四、真实超支结算（`actual_usd > reserved_usd`）与外部计费不可逆边界

1. **绝不伪造/截断真实花费**：当实际返回的 `actual_usd` 高于预留的 `reserved_usd`（例如响应 token 超出保守预估或定价变更），`settle_budget_reservation()` 释放原 `reserved_usd` 后，将**真实完整的 `actual_usd`** 记入 `committed_usd`，同时写入 `BUDGET_OVERRUN_SETTLED` 审计事件。
2. **立即熔断阻止后续调用**：结算后一旦检测到 `task_committed_usd > max_task_cost_usd` 或 `global_committed_usd > global_budget_limit_usd`，`unified_balance_loop.py` 立即将请求转入 `TERMINAL_FAILURE`（`status = FAILED_BUDGET`、`BUDGET_CIRCUIT_BREAKER`），彻底阻止后续 Reflexion 重试继续产生费用（`P2-09` 实证通过）。
3. **诚实声明外部计费不可逆边界**：本地 SQLite 预算账本能够在调用前拦截 100% 已知超额请求、并通过 `max_tokens` 硬上限约束单次生成上界，但**无法撤回或退还外部云端 LLM 供应商已经实际处理并计费的请求**。对于 `BILLING_UNKNOWN_HELD` 的挂起费用，系统保守冻结对应额度防止预算泄露，并要求运维人员核对供应商账单后通过独立 `reconcile_billing()` 入口手工收敛至 `RECONCILED_SETTLED` 或 `RECONCILED_RELEASED`。
