# STAGE_C_SECURITY_AND_RELIABILITY_AUDIT — Phase 1.5 源码安全与可靠性独立深审

> **审查方法**：直接检索与核验 `apps/forge_backend/copilot/{orchestrator,approvals,tools,policy,trace,canonical,state_machine}.py`、`api/copilot_routes.py`、`main.py` 源码，不轻信实施报告摘要。

---

## 一、五大安全与可靠性域逐项源码核验

### A. API 安全（P0-1, P1-1）
- **实测证据**：全仓库 `apps/forge_backend/**/*.py` 正则检索 `git_branch_override|execution_payload_override|simulate_l4_failure|simulate_sleep_sec|simulate_error|simulate_failure`，结果**仅命中 `apps/forge_backend/copilot/orchestrator.py:78-83`** 的黑名单常量 `_FORBIDDEN_CONTROL_KEYS`（用于显式 `422` 拒绝），生产执行路径中 **0 处残留**。
- **L3 权限真源**：`policy.py` 已移除 `ctx.get("git_branch")`，改为通过 `__init__(git_branch_provider=read_current_git_branch)` 服务端 DI 读取真实仓库分支；公开请求无法篡改。
- **跨用户/跨租户隔离**：`policy.py:assert_can_{read,cancel,resume}_task` 与 `assert_can_read_approval` 同时在 HTTP 路由和 Service 层生效；`resume_task` 在推进 `WAITING_APPROVAL -> RUNNING` **之前**先校验权限上限，彻底消除低权用户毒杀他人任务漏洞。
- **审批后参数不可修改**：公开 `CopilotTaskResumeRequest` 已无覆盖字段；执行期 `verify_and_consume_in_session` 通过统一 `canonical.py` 复核 `payload_hash`，任何参数漂移均触发 `APPROVAL_PAYLOAD_MISMATCH`。

### B. 幂等机制（P0-2, P1-2）
- **统一规范化**：`apps/forge_backend/copilot/canonical.py` 为全仓唯一 SHA-256 载荷哈希实现，包含 `scope`、`name`、`schema_version`、NFC Unicode、UTC ISO-8601 `datetime`、有限 `Decimal`/`float`（拒 `NaN`/`Inf`）、排序键与列表顺序保持；审批建单前先经 `tools.normalize_arguments` 跑同一 Pydantic Schema 校验。
- **冲突检测与并发唯一键**：任务层 `(tenant_id, idempotency_key) + request_hash`、工具层 `(tenant_id, task_id, idempotency_key) + tool_name + payload_sha256`、审批层 `(tenant_id, idempotency_key) + task_id + requested_action + payload_hash` 均在同键异参时抛 `409 IDEMPOTENCY_KEY_CONFLICT`；并发唯一键竞争仅精准捕获 `is_unique_constraint_violation(exc, ...)`（绝不吞通用 `Exception`），且冲突检测严格在 L4 审批消费之前。
- **状态语义**：明确区分 `SUCCEEDED`（缓存重放）、`STARTED`（`409 TOOL_EXECUTION_IN_PROGRESS`）、`FAILED`（`409 TOOL_PREVIOUSLY_FAILED`）、`UNKNOWN_OUTCOME`（`UnknownToolOutcomeError` 禁自动重放）。

### C. 事务与审批边界（P0-3）
- **`TX-Reserve` 单事务核验**：`tools.py:invoke` 在同一个 `AsyncSession` 内顺序完成 `CopilotTaskRun` 租户/终态校验 → 幂等查重 → 配额检查 → `policy.authorize_in_session`（含 `approvals.verify_and_consume_in_session` SQL CAS `consumed_at`）→ `CopilotToolCall(STARTED)` 插入 → 单次 `commit()`；任一步失败或 `IntegrityError` 整体 `rollback()`，审批零误消耗。
- **外部副作用分离**：`spec.handler()` 在 `TX-Reserve` 提交后运行；明确不宣称 DB 事务覆盖外部副作用。
- **恢复与对账**：`mark_stale_started_as_unknown` 与 ADMIN 专属 `reconcile_unknown_outcome` 均已实现并经测试验证。

### D. 状态机与并发（P0-4, P1-5, P1-6）
- **单一写入点实证**：检索全仓 `CopilotTaskRun` 引用证实，**仅 `orchestrator.py:575-580` (`transition_task_in_session`)** 执行 `UPDATE copilot_task_runs ... WHERE id AND tenant_id AND status AND version` 并校验 `res.rowcount == 1`；`approvals.py` 仅只读查询 `CopilotTaskRun`，零写操作。
- **联锁事务**：`orchestrator.reject_approval` 与 `orchestrator.cancel_task` 均在同一事务内原子更新任务与审批。
- **回滚安全**：Commit `bfd1b38` 已修复 `approvals.py:approve`、`reject_in_session` 与 `tools.py:reconcile_unknown_outcome` 在 `rollback()` 前缓存标量 `task_id` 的异步 ORM 过期缺陷。
- **分页与 N+1**：`list_approvals` 已改为同事务 SQL 批量过期同步 + SQL 全条件 `WHERE` 过滤后 `LIMIT/OFFSET`；`list_tasks` 已改为批量 `IN` 查询。

### E. 脱敏与输入校验（P1-3, P1-4）
- `validate_or_generate_request_id` 强制 `^[A-Za-z0-9._-]{1,64}$`，非法/超长/含换行替换新服务端 ID，500 兜底同样附带有效 `X-Request-ID`。
- `trace.py:is_sensitive_key` 与 `redact_string` 覆盖连字符/驼峰/别名、Basic、URL 凭据、Query 参数、PEM 私钥，且 `authorization_reason` 与 `copilot_routes.py` 异常消息均已过脱敏。

---

## 二、Stage C 新发现的 4 项非阻断 P2 缺陷（零新 P0 / 零新 P1）

| 编号 | 严重性 | 文件与函数 | 代码证据与攻击/故障场景 | 测试覆盖 | 是否阻断 M1 |
|---|---|---|---|---|---|
| **P2-C2** | **P2** | `apps/forge_backend/copilot/tools.py` (`invoke` 内 `TX-Complete`) | `TX-Complete` 执行 `UPDATE copilot_tool_calls SET execution_status='SUCCEEDED' ... WHERE id=:id AND tenant_id=:t AND execution_status='STARTED'` 后**未检查 `res.rowcount == 1`**。故障场景：若慢速外部工具仍在运行期间，恢复扫描器已将该记录从 `STARTED` 升级为 `UNKNOWN_OUTCOME`，随后慢工具返回时 `TX-Complete` 静默更新 0 行却仍向调用方返回成功结果，造成 DB（`UNKNOWN_OUTCOME`）与调用方视角短暂漂移。 | 未覆盖此竞态 | **不阻断 M1**（须在 M4 接入真实 L4 发布工具前补上 `rowcount != 1` 显式告警/异常） |
| **P2-C3** | **P2** | `apps/forge_backend/copilot/approvals.py` (`approve`, L289-304) | `approve()` 先在 Python 调用 `_expire_if_needed` 判断过期，再执行 SQL CAS `UPDATE copilot_approvals ... WHERE id=:id AND status='PENDING' AND version=:v`，SQL `WHERE` 未重复附加 `AND expires_at > :now`，存在微秒级跨期 TOCTOU 窗口。 | 基础过期已覆盖，微秒边界未测 | **不阻断 M1**（建议顺手补入 SQL `WHERE`） |
| **P2-C4** | **P2** | `apps/forge_backend/copilot/tools.py` (`mark_stale_started_as_unknown`, `reconcile_unknown_outcome`) | 两项崩溃恢复与人工对账能力目前**仅存在于 Service 层**，尚未暴露 ADMIN 受控 HTTP 端点，也无常驻后台僵死扫描任务（API/守护进程层属 `DESIGNED_NOT_IMPLEMENTED`）。 | Service 层已测，API 层 `NOT_RUN` | **不阻断 M1**（须在 M4 上线真实 L4 写盘前暴露受控 ADMIN 对账入口） |
| **P2-C5** | **P2** | `apps/forge_backend/copilot/orchestrator.py` (`create_and_start_task` / `resume_task`) | 若任务在 `compiled.ainvoke(...)` 执行期间被并发 `cancel_task` 取消，图执行完毕后调用 `_transition_task(target=SUCCEEDED)` 会因 `validate_task_transition(CANCELLED, SUCCEEDED)` 抛出 `409 InvalidStateTransitionError`（**成功阻止覆盖 `CANCELLED` 终态**），但未捕获该冲突以温和返回当前 `CANCELLED` 任务态。 | C-6 覆盖了取消/恢复竞态，未专项测执行中途取消返回码 | **不阻断 M1** |
