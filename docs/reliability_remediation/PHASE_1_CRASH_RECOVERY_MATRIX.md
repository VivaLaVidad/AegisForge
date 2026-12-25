# Phase 1 故障注入点与崩溃恢复验证矩阵（Crash Recovery Matrix）

## 一、7 处可控故障注入点清单（`apps/forge_harness/unified_balance_loop.py`）

| 故障注入点名称 | 触发位置 | 此时外部发布副作用状态 | 此时 SQLite 主状态 | 重启恢复行为 |
| :--- | :--- | :--- | :--- | :--- |
| `before_publish_intent_commit` | `commit_publish_intent()` 之前 | 未发生 | `APPROVED`（租约异常时释放） | 尚未进入发布态，无悬挂副作用 |
| `after_publish_intent_commit` | `commit_publish_intent()` 提交之后 | 未发生 | `IN_PROGRESS` + `INTENT_COMMITTED` | 租约过期且原进程确认死亡 → 迁 `UNKNOWN_PENDING_RECONCILIATION` → `reconcile()` 判 `RECONCILED_FAILED` |
| `before_publish_call` | 调用 `publish_release()` 之前 | 未发生 | `IN_PROGRESS` + `INTENT_COMMITTED` | 活租约阻断并发（`P1-04`）；死进程迁 `UNKNOWN`（`P1-09`）→ `reconcile()` 判 `RECONCILED_FAILED`（`P1-15`） |
| `during_publish` | 注入 `ContentReleaseManager.publish_release(pre_replace_hook=...)`（`active_release.json` 原子替换前） | `release_manager` 还原 `manifest.json`，无 `PUBLISH` 审计记录 | `except` 立即落盘 `UNKNOWN_PENDING_RECONCILIATION` | 重启重调 `execute()` 抛 `ReconciliationRequiredError`，0 盲目重发（`P1-10`） |
| `after_publish_side_effect` | `publish_release()` 刚成功落盘后 | **已真实落盘**（指针/快照/审计齐备） | 仍为 `IN_PROGRESS` | 死进程重启 → `execute()` 迁 `UNKNOWN`（0 重复发布）→ `reconcile()` 核验物理文件判 `RECONCILED_SUCCEEDED`（`P1-12`） |
| `before_success_state_commit` | 物理校验完成、`commit_publish_success()` 提交前（**RT-08 核心窗口**） | **已真实落盘** | 仍为 `IN_PROGRESS` | 重启 → `execute()` 迁 `UNKNOWN`（0 重复发布）→ `reconcile()` 判 `RECONCILED_SUCCEEDED` → 后续 `execute()` 幂等重放（`P1-11`） |
| `after_success_state_commit` | `commit_publish_success()` 提交之后 | 已落盘 | `SUCCEEDED`（终态） | 重启后 `execute()` 幂等返回 `IDEMPOTENT_REPLAY`，0 重复发布（`P1-20`） |
| `before_reconcile_commit` | `loop.reconcile()` 提交对账结果前 | 不产生任何新副作用 | 保持 `UNKNOWN_PENDING_RECONCILIATION` | 再次调 `reconcile()` 安全收敛至 `RECONCILED_SUCCEEDED`，0 额外发布（`P1-23`） |

---

## 二、物理证据驱动的对账裁决真值表（`loop.reconcile()`）

| 磁盘证据组合 | 裁决结果 (`outcome`) | 新请求状态 | 对应实测用例 |
| :--- | :--- | :--- | :---: |
| `active_release.json` 指向 `candidate_release_id` + `manifest.json` 存在/`PUBLISHED`/`PASSED` + `manifest_sha256` 匹配 + 重算 `bundle_sha256 == expected_bundle_sha256` + `release_audit.jsonl` 存在含 `release_idempotency_key` 的 `PUBLISH` 记录 + 0 冲突 | **`RECONCILED_SUCCEEDED`** | `RECONCILED_SUCCEEDED`（终态） | `P1-11`, `P1-12`, `P1-23` |
| `active_release.json` 完整且指向 `base_release_id` + `release_audit.jsonl` 完整可读且对目标候选包/幂等键有 `0` 条 `PUBLISH` 记录 + 候选快照不存在或非 `PUBLISHED` + 0 冲突 | **`RECONCILED_FAILED`** | `RECONCILED_FAILED`（终态） | `P1-15` |
| `release_audit.jsonl` 缺失或损坏（证据不足） | **`RECONCILIATION_INCONCLUSIVE`** | **保持 `UNKNOWN_PENDING_RECONCILIATION`** | `P1-13` |
| `active_release.json` 的 `bundle_sha256` / `manifest_sha256` 与快照或预期哈希冲突、或指向未知第三方 Release、或快照已 `PUBLISHED` 但指针仍为基线 | **`RECONCILIATION_INCONCLUSIVE`** | **保持 `UNKNOWN_PENDING_RECONCILIATION`** | `P1-14` |

---

## 三、P0 七项核心验收条件逐条闭环核验

| # | Phase 1 P0 核心验收条件 | 验证状态 | 证据测试编号 |
| :---: | :--- | :---: | :---: |
| 1 | `UNKNOWN` 无法被任何普通入口（`execute` / `request_gate` / `approve` / `require_approved`）覆盖 | **VERIFIED** | `P1-01`, `P1-02`, `P1-03`, `P1-22`, `test_95p_07` |
| 2 | 活动执行不会被并发请求误标记为 `UNKNOWN` | **VERIFIED** | `P1-04`, `P1-16` |
| 3 | 已确认崩溃的执行不能被普通入口重新执行；状态不明保守阻断 | **VERIFIED** | `P1-05`, `P1-06`, `P1-09`, `P1-10` |
| 4 | 相同 `request_id` 不会产生重复发布副作用（含双进程并发 & 不同 payload 冲突拦截） | **VERIFIED** | `P1-07`, `P1-08`, `P1-16`, `P1-17`, `P1-20` |
| 5 | 发布成功后状态提交前崩溃（RT-08），可通过物理证据对账且后续 0 重复发布 | **VERIFIED** | `P1-11`, `P1-12`, `P1-23` |
| 6 | 对账证据不足或冲突时持续保持 `UNKNOWN` | **VERIFIED** | `P1-13`, `P1-14` |
| 7 | 所有关键状态变更具备跨进程 SQLite WAL 持久化、事务回滚、损坏显式失败与审计记录 | **VERIFIED** | `P1-16`, `P1-17`, `P1-18`, `P1-19` |
