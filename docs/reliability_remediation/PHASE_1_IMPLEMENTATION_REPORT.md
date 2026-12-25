# Phase 1 实施报告（RT-01 + RT-08 + SQLite 状态持久化基础）

- **实施分支**：`feat/95plus-unified-balance-loop`（基线 `8e0e0442e28725773ae5ec563b5f4191e8b22caf`）
- **授权范围**：仅 Phase 1（RT-01 + RT-08 + 必要 SQLite 状态持久化基础），未提前实施 Phase 2–10，未执行合并或推送
- **最终裁决**：**`VERIFIED_WITH_LIMITATIONS`**（全部 7 项 Phase 1 P0 核心验收条件均已通过针对性测试实证；局限详见 `PHASE_1_KNOWN_LIMITATIONS.md`，包括仅跑了专项测试集 43 项而非全仓回归，且 Phase 2–7 项待后续授权推进）

---

## 一、严格白名单内修改/新增文件清单

| 文件路径 | 类型 | 修改原因与核心改动 |
| :--- | :---: | :--- |
| `apps/forge_harness/state_store.py` | **新增** | 实现 Phase 1 单一权威 SQLite WAL 状态存储（`requests`, `execution_leases`, `release_operations`, `hitl_gates`, `state_transition_audit` 5 表）、严格 `RequestState` 状态机与 `ALLOWED_REQUEST_TRANSITIONS`、保守三态进程探测 `conservative_probe_process`（Windows 检查 `ERROR_ACCESS_DENIED (5)` 与 `GetProcessTimes` 创建时间，绝不复用旧 `isolation.py` 的 `_is_pid_alive`）、规范化序列化 `canonical_sha256`、`release_idempotency_key` 与抗碰撞 `derive_candidate_release_id`、损坏数据库 fail-closed 检测（`StateStoreCorruptionError`）。 |
| `apps/forge_harness/hitl_gates.py` | 修改 | 引入严格 `ALLOWED_HITL_TRANSITIONS` 状态机；在 `request_gate()`、`approve()`、`require_approved()` 强制拦截 `UNKNOWN_PENDING_RECONCILIATION`（抛 `ReconciliationRequiredError`）与 `IN_PROGRESS`（抛 `ExecutionInProgressError`）；`mark_execution_started()` 真实推进主状态 `APPROVED -> IN_PROGRESS`；绑定 `SQLiteHarnessStateStore` 为唯一权威源（`hitl_checkpoint.json` 降级为原子导出的只读兼容镜像，若独立构造并发现同目录存在 `unified_loop_state.sqlite3` 则自动挂载 SQLite 彻底消除双权威）；独立模式改用 `atomic_write_json_file`。 |
| `apps/forge_harness/unified_balance_loop.py` | 修改 | 接入 `SQLiteHarnessStateStore` 替换原非原子 `idempotency_ledger.json`；在 `execute()` 入口原子校验 `payload_sha256` 冲突、活跃租约（抛 `ExecutionInProgressError` 不污染为 `UNKNOWN`）、死进程超时迁 `UNKNOWN`、不明进程保守阻断（`ExecutionBlockedUnverifiedError`）；引入发布前 `commit_publish_intent()` 原子持久化；向 `ContentReleaseManager.publish_release()` 注入含 `release_idempotency_key` 的 `reason`（零修改 `release_manager.py`）；支持全部 7 个可控故障注入点与 `release_manager_factory` / `process_probe` 注入；新增独立物理证据对账入口 `loop.reconcile(request_id, operator, notes)`；修正 `_write_trace()` 先赋 `result.trace_path` 再原子落盘。 |
| `apps/forge_harness/__init__.py` | 修改 | 导出新增状态机枚举、异常、SQLite 存储及 `ReconciliationResult`。 |
| `scripts/run_unified_balance_loop.py` | 修改 | 彻底移除隐式自动批准，默认 `--approval-mode pending`；新增 `--approval-mode approve|reject` 显式参数并在结果中落盘 `approval_mode`；新增独立 `--mode reconcile --operator ... --notes ...` 对账入口。 |
| `tests/test_95plus_unified_balance_loop.py` | 修改（仅增强） | 零删除、零弱化原有 11 项断言；在 `test_95p_07` 新增重启后重调 `restarted_loop.execute(req)` 必须抛 `ReconciliationRequiredError` 的端到端回归断言。 |
| `tests/test_reliability_remediation_p0_p1.py` | **新增** | 完整覆盖 `P1-01`–`P1-20` + `P1-21`（CLI 默认 pending）+ `P1-22`（合法/非法状态转移表）+ `P1-23`（对账中途崩溃重入保护），共 23 项专项测试（含真实 Windows `spawn` 多进程并发与 7 点故障注入）。 |

**白名单外零改动核实**：`isolation.py`（Phase 4 范围）、`model_router.py`（Phase 2 范围）、`release_manager.py`、`runtime_release_adapter.py`、`resolver.py`、`sword_forge.py`、两张 `.umap`、正式 `active_release.json`、`docs/red_team_audit/*`、Phase 0 文档及 4 个历史副产物时间戳文件**均 100% 零改动**。

---

## 二、核心调用链关键变化

```text
旧实现（Phase 0 缺陷链路）:
  execute() -> 锁前读 idempotency_ledger.json -> FileLock -> Provider -> BalancePatchValidator
            -> request_gate() [覆写 UNKNOWN!] -> publish_release(随机 run_id) -> 非原子写 JSON

新实现（Phase 1 整改后链路）:
  execute()
    1. 计算 canonical payload_sha256
    2. SQLite BEGIN IMMEDIATE: admit_or_raise()
         - payload 冲突 -> 立即抛 IdempotencyPayloadConflictError
         - 状态为 UNKNOWN -> 立即抛 ReconciliationRequiredError（0 Provider / 0 Publish）
         - 终态 -> 幂等返回 IDEMPOTENT_REPLAY（0 Provider / 0 Publish）
         - 活动 IN_PROGRESS / 未过期租约 / 探测 ALIVE -> 保持 IN_PROGRESS，抛 ExecutionInProgressError
         - 租约过期且探测 DEAD -> 原子迁 UNKNOWN_PENDING_RECONCILIATION + 提交 -> 抛 ReconciliationRequiredError
         - 租约过期且探测 UNKNOWN / 元数据不完整 -> 保持 IN_PROGRESS（EXPIRED_UNVERIFIED）-> 抛 ExecutionBlockedUnverifiedError
    3. Provider -> Security -> BalancePatchValidator -> CRN
    4. 计算确定性 release_idempotency_key + 抗碰撞 candidate_release_id + expected_bundle_sha256
    5. Request -> PENDING_APPROVAL -> HITL GATE_2 / GATE_3（严禁覆写 UNKNOWN/IN_PROGRESS）-> APPROVED
    6. [故障点 before_publish_intent_commit]
    7. SQLite BEGIN IMMEDIATE: commit_publish_intent() -> 写入 release_operations(INTENT_COMMITTED)
       + Request/Gate 3 同步推进 IN_PROGRESS + 刷新租约 -> COMMIT
    8. [故障点 after_publish_intent_commit / before_publish_call]
    9. ContentReleaseManager.publish_release(cand_id, reason="... idem=<key>", pre_replace_hook=during_publish)
       (失败立即 mark_request_unknown -> UNKNOWN_PENDING_RECONCILIATION)
   10. [故障点 after_publish_side_effect] -> 物理校验 active_release.json / manifest / bundle_sha256 / release_audit.jsonl
   11. [故障点 before_success_state_commit] -> SQLite BEGIN IMMEDIATE: commit_publish_success() -> SUCCEEDED + 释放租约
   12. [故障点 after_success_state_commit] -> 返回结果

独立对账链路:
  loop.reconcile(request_id, operator, notes)
    - 仅接受 UNKNOWN_PENDING_RECONCILIATION（0 Provider / 0 Patch / 0 Publish / 0 Auto-Approve）
    - 读取并校验磁盘 active_release.json + manifest.json SHA-256 + 实体文件重算 bundle_sha256 + release_audit.jsonl
    - 三分支裁决：RECONCILED_SUCCEEDED | RECONCILED_FAILED | RECONCILIATION_INCONCLUSIVE (保持 UNKNOWN)
```
