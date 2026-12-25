# Phase 1 状态机与 SQLite 持久化规范（State Machine Spec）

> **单一权威原则**：在 `UnifiedBalanceClosedLoop` 运行目录中，`<work_dir>/unified_loop_state.sqlite3` 是**唯一权威状态源**；`<work_dir>/hitl_checkpoint.json` 仅为只读兼容镜像导出（当外部代码通过 `HITLGateController(checkpoint_path=...)` 打开同目录文件时，控制器会自动挂载同目录 `unified_loop_state.sqlite3`，彻底杜绝双权威状态漂移）。

---

## 一、请求主状态机（`RequestState`）与 HITL Gate 状态机分离设计

### 1.1 请求主状态集合与合法转移表（`apps/forge_harness/state_store.py:72-127`）
| 当前主状态 (`RequestState`) | 允许转移目标 (`ALLOWED_REQUEST_TRANSITIONS`) | 语义与约束 |
| :--- | :--- | :--- |
| `RECEIVED` | `PENDING_APPROVAL`, `RETRYABLE_FAILURE`, `TERMINAL_FAILURE` | 请求首次受理并持有活跃租约 |
| `PENDING_APPROVAL` | `APPROVED`, `RETRYABLE_FAILURE`, `TERMINAL_FAILURE` | 补丁通过校验，等待 HITL 人工审批（挂起退出时释放租约） |
| `APPROVED` | `IN_PROGRESS`, `RETRYABLE_FAILURE`, `TERMINAL_FAILURE`, `UNKNOWN_PENDING_RECONCILIATION` | 双门禁审批通过，尚未落盘发布意图 |
| `IN_PROGRESS` | `SUCCEEDED`, `RETRYABLE_FAILURE`, `TERMINAL_FAILURE`, `UNKNOWN_PENDING_RECONCILIATION` | 已提交 `INTENT_COMMITTED`，正在执行外部发布副作用；并发进入抛 `ExecutionInProgressError` |
| `RETRYABLE_FAILURE` | `RECEIVED` | 仅发布前瞬时错误（如 LLM 超时），需显式 `allow_retry_failed=True` 才可重入 |
| `UNKNOWN_PENDING_RECONCILIATION` | `RECONCILED_SUCCEEDED`, `RECONCILED_FAILED` | **硬阻断态**：普通 `execute()`、`request_gate()`、`approve()` 均不可覆盖，仅允许独立 `loop.reconcile()` 依据物理证据收敛 |
| `SUCCEEDED` | `∅`（终态） | 不可重置，同 payload 重入返回 `IDEMPOTENT_REPLAY` |
| `TERMINAL_FAILURE` | `∅`（终态） | 不可重置，同 payload 重入返回 `IDEMPOTENT_REPLAY` |
| `RECONCILED_SUCCEEDED` | `∅`（终态） | 对账确认发布成功；同 payload 重入返回 `IDEMPOTENT_REPLAY`，0 重复发布 |
| `RECONCILED_FAILED` | `∅`（终态） | 对账确认未发生发布副作用；该 `request_id` 终结，需新建 `request_id` 重发起 |

任何不在上表中的转换均由 `validate_request_transition()` 抛出 `IllegalStateTransitionError`。

### 1.2 HITL Gate 状态机与请求主状态映射（`apps/forge_harness/hitl_gates.py:42-62`）
HITL Gate 状态独立管理每个 `(task_id, gate_name)` 的审批生命周期，不与 `RequestState` 混用：
- `None → PENDING_APPROVAL → APPROVED | REJECTED_REWORK`
- `REJECTED_REWORK → PENDING_APPROVAL`（显式返工重提）
- `APPROVED → IN_PROGRESS | UNKNOWN_PENDING_RECONCILIATION`
- `IN_PROGRESS → EXECUTED | UNKNOWN_PENDING_RECONCILIATION`
- `UNKNOWN_PENDING_RECONCILIATION → RECONCILED_SUCCEEDED | RECONCILED_FAILED | EXECUTED | ROLLED_BACK_READY_FOR_RETRY`（仅限对账入口）
- 当 `GATE_3_RELEASE_PUBLISH` 处于 `UNKNOWN_PENDING_RECONCILIATION` 或 `IN_PROGRESS` 时，`request_gate()`、`approve()`、`require_approved()` 分别硬阻断并抛 `ReconciliationRequiredError` / `ExecutionInProgressError`。

---

## 二、并发租约与三态进程探测判定规则（Section 4.2）

当 `admit_or_raise()` 检测到请求处于 `IN_PROGRESS`（或已存在 `release_operations` 记录）时，在 SQLite `BEGIN IMMEDIATE` 事务内执行如下严格判定：

| 租约状态 | 进程探测 (`ProcessProbeStatus`) | 数据库动作 | 抛出异常 | 是否触发发布/Provider |
| :--- | :---: | :--- | :--- | :---: |
| `ACTIVE` 且 `lease_expires_at > now` | 无需探测（租约有效） | **保持 `IN_PROGRESS` 不变** | `ExecutionInProgressError` | **否（0 次）** |
| 租约已过期 | `ALIVE`（含 Windows `ERROR_ACCESS_DENIED (5)` 保守判活） | **保持 `IN_PROGRESS` 不变** | `ExecutionInProgressError` | **否（0 次）** |
| 租约已过期 | `DEAD`（Windows `ERROR_INVALID_PARAMETER (87)` / 非 `STILL_ACTIVE` / `CreationTime` 不一致判定 PID 重用） | 原子迁移 `requests`、`hitl_gates(GATE_3)`、`release_operations` 至 `UNKNOWN_PENDING_RECONCILIATION` / `UNKNOWN`，租约标 `EXPIRED_DEAD` 并提交 | `ReconciliationRequiredError` | **否（0 次）** |
| 租约已过期 | `UNKNOWN`（或其他未知 OS 错误） | **保持 `IN_PROGRESS`**，租约标 `EXPIRED_UNVERIFIED` 并写审计日志 | `ExecutionBlockedUnverifiedError` | **否（0 次）** |
| 租约缺失或时间戳损坏 | N/A | **保持 `IN_PROGRESS`**，写审计日志 | `ExecutionBlockedUnverifiedError` | **否（0 次）** |

---

## 三、确定性幂等键与抗碰撞候选 Release ID 规范（Section 5.1 & 5.2）

1. **Canonical Serialization (`canonicalize_value`)**：字典键 Unicode NFC 后字典序排序、UTF-8 无空白分隔 `( ",", ":" )`、保留显式 `None`、保留数组顺序、有限整数值浮点规范为整数、拒绝 `NaN / Inf`。
2. **`payload_sha256`**：对 `{request_id, designer_intent, telemetry_summary, candidate_release_id, max_attempts, crn_seeds, tier_override}` 做规范化 SHA-256。同 `request_id` 不同 `payload_sha256` 立即抛 `IdempotencyPayloadConflictError`。
3. **`release_idempotency_key`**：对 `{"schema": "aegisforge-release-idem-v1", "request_id": ..., "base_release_id": ..., "canonical_patch_sha256": ...}` 做规范化 SHA-256（64 位十六进制）。
4. **`candidate_release_id`**：`rel_cand_<safe_slug[:12]>_<release_idempotency_key[:32]>`（总长 `<= 54 <= 64`，严格匹配 `ContentReleaseManager` 正则 `^[a-zA-Z0-9][a-zA-Z0-9._-]{1,63}$` 且不含 `..`；因尾部绑定 128-bit 原始未清洗请求哈希，清洗后前缀碰撞的不同 `request_id` 绝不碰撞）。

---

## 四、SQLite Schema 与崩溃边界说明（`apps/forge_harness/state_store.py:296-378`）

启用 `PRAGMA journal_mode = WAL; PRAGMA synchronous = FULL; PRAGMA foreign_keys = ON; PRAGMA busy_timeout = 5000;` 及显式 `BEGIN IMMEDIATE` 事务，并内置启动 16 字节 Magic Header + `PRAGMA quick_check` 损坏拦截（`StateStoreCorruptionError`）：

- **`requests`**：`request_id PK`, `payload_sha256`, `status`, `execution_id`, `base_release_id`, `candidate_release_id`, `release_idempotency_key`, `expected_bundle_sha256`, `result_json`, `error_detail`, `created_at_utc`, `updated_at_utc`
- **`execution_leases`**：`request_id PK FK`, `execution_id`, `owner_pid`, `owner_process_create_time`, `lease_acquired_at`, `lease_expires_at`, `last_heartbeat_at`, `lease_status`
- **`release_operations`**：`release_idempotency_key PK`, `request_id UNIQUE FK`, `base_release_id`, `candidate_release_id UNIQUE`, `expected_bundle_sha256`, `status`, `manifest_sha256`, `bundle_sha256`, `evidence_json`, `created_at_utc`, `updated_at_utc`
- **`hitl_gates`**：`(task_id, gate_name) PK`, `status`, `summary`, `payload_json`, `rework_count`, `reviewer`, `decision_notes`, `execution_id`, `execution_status`, `artifact_ref`, `crash_detail`, `reconciled_by`, `reconciliation_outcome`, `reconciliation_notes`, `requested_at_utc`, `decided_at_utc`, `updated_at_utc`
- **`state_transition_audit`**：`audit_id PK AUTOINCREMENT`, `entity_type`, `entity_id`, `from_status`, `to_status`, `actor`, `reason`, `evidence_json`, `at_utc`

**跨资源崩溃窗口诚实声明**：SQLite 仅提供上述 5 表之间的单库 ACID 事务，**不构成 SQLite 与外部文件系统 Release 文件之间的跨资源原子事务**。`publish_release()` 落盘成功与 `commit_publish_success()` 之间的崩溃窗口通过 `commit_publish_intent()` + 确定性幂等键 + `loop.reconcile()` 物理证据核验进行可靠收敛。
