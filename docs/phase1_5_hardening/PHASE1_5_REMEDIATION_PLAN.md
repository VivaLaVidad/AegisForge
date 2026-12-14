# PHASE1_5_REMEDIATION_PLAN — Phase 1.5 安全与可靠性加固精确修复计划

> **阶段定位**：Phase 1.5 Stage A（严格只读复核与修复设计）  
> **目标仓库**：`D:\Workspace\AegisForge`  
> **前置裁决**：Phase 1 独立技术尽调裁决 `C. CONDITIONAL PASS`  
> **执行原则**：修复根因、不做表面补丁；先立事务与状态不变量再改代码；不新增 Agent 业务能力、不接真实 LLM、不触碰游戏保护目录；Stage A 完成后立即停机等待人工批准。

---

## 一、Stage A 只读重验基线（2026-12-14 实测）

| 核验项 | 实测结果 | 与独立审计报告比对 |
|---|---|---|
| **Git 分支** | `feat/phase1-copilot-orchestrator` | 一致 |
| **HEAD 完整 SHA** | `fece102712579633f6a52dd9d28cdfbc3d5ec2d` | 一致 |
| **工作区与暂存区** | `git status --porcelain=v1` 仅输出 `?? docs/`（仅未跟踪的 `docs/phase1_independent_audit/`；零已跟踪文件修改、零暂存） | 一致 |
| **Phase 1 四个提交** | `05f8281` → `cf588b6` → `819cc01` → `fece102`（基线父提交 `bd7ffb2`） | 一致 |
| **受保护路径差异** | `git diff feat/phase0-foundation..HEAD -- apps/liaozhai_combat_kernel ue5_rift_echoes apps/forge_backend/agents/config_gen_graph.py` = **`0 行`** | 一致 |
| **磁盘数据库状态** | `data/aegisforge_dev.db`（`172,032 B`，最后修改 `2026/12/13 15:27:56`）；磁盘不存在 `data/copilot_checkpoints.db` | 一致 |
| **常驻 `:8080` 进程** | `PID=14984`，启动时间 `2026/12/14 03:06:23`，命令行 `"D:\Python1\python.exe" -m uvicorn apps.forge_backend.main:app --host 127.0.0.1 --port 8080`，仍为 Phase 0 前启动的旧 38 路由实例（`COPILOT_ROUTES=0`） | **已记录、严格未终止**（待 Stage B 完成后经批准再决定重启） |
| **独立审计报告完整性** | `docs/phase1_independent_audit/` 下 9 份报告完整存在，零覆盖、零删除 | 一致 |

---

## 二、全量缺陷精确修复矩阵（4 P0 + 6 P1 + 4 P2）

> **编号交叉说明**：为确保审计文档与用户任务书严格一一对应，下文对 P1-4 与 P1-5 均双向标注：
> - 任务书 **P1-4（Trace 脱敏强化）** = 独立审计 **`P1-5`**
> - 任务书 **P1-5（终态任务审批状态一致性）** = 独立审计 **`P1-4`**

---

### [P0-1] 彻底移除生产 API 测试后门

| 字段 | 详细设计 |
|---|---|
| **原始审计编号** | `P0-1`（`PHASE1_SECURITY_AUDIT.md`、`PHASE1_INDEPENDENT_FINAL_VERDICT.md`） |
| **原始证据** | `orchestrator.py:179-181` 将用户 `input_payload["git_branch_override"]` 透传给 `policy.py:102-112`，允许客户端在 `main`/`master` 下 100% 绕过 L3 保护分支守卫；`copilot_routes.py:32-36` 在公开 `CopilotTaskResumeRequest` 暴露 `execution_payload_override`；`orchestrator.py:141-145, 287-289` 与 `tools.py:82, 163-170` 暴露 `simulate_sleep_sec` / `simulate_error` / `simulate_l4_failure` / `simulate_failure`。 |
| **根因** | 为方便 Phase 1 测试，把测试桩注入开关直接写进了生产 HTTP Request Schema 与生产业务工作流节点，违背“生产输入不可影响策略上下文与执行载荷”的安全边界。 |
| **计划修改的文件** | `apps/forge_backend/api/copilot_routes.py`、`apps/forge_backend/copilot/orchestrator.py`、`apps/forge_backend/copilot/policy.py`、`apps/forge_backend/copilot/tools.py`；对应测试迁移：`tests/test_phase1_copilot_lifecycle.py`、`tests/test_phase1_copilot_policy_and_approval.py`、`tests/test_phase1_copilot_persistence_and_trace.py`。 |
| **具体修改方法** | 1. 从 `CopilotTaskResumeRequest` 彻底删除 `execution_payload_override`（`extra="forbid"` 将对任何提交直接返 `422`）；同步删除 `orchestrator.resume_task` 与 `step_execute_governed_change` 中的覆盖逻辑，执行载荷严格取自服务端持久化审批记录 `CopilotApprovalRecord.action_payload_json`（经规范化复核）。<br>2. 删除 `orchestrator.py` 中的 `git_branch_override`、`simulate_sleep_sec`、`simulate_error`、`simulate_l4_failure` 及 `tools.py` 中 `ApplyGovernedChangeArgs.simulate_failure`。<br>3. 为每个内置 `task_type` 定义严格的 `input_payload` Pydantic Schema（`extra="forbid"`），显式拒绝任何未知或危险字段（含 `git_branch_override` / `simulate_*`），返回 `422 TASK_INPUT_VALIDATION_FAILED`，绝不静默忽略。<br>4. `PolicyEngine.__init__` 新增纯服务端依赖注入参数 `git_branch_provider: Callable[[Path], str] = read_current_git_branch`，`authorize()` **永远只调用 `self._git_branch_provider(self._repo_root)`**，彻底删除对 `ctx.get("git_branch")` 的读取；测试中通过构造 `PolicyEngine` 注入桩函数或 `monkeypatch` 测 `main` 分支阻断，而非经由 HTTP payload 传参。 |
| **数据库事务边界** | 无新增写事务；校验发生在创建任务事务与工具执行事务之前（Fast Fail）。 |
| **并发控制方法** | 无状态纯校验；L3 分支读取为无副作用只读 subprocess。 |
| **兼容性影响** | **有意安全收紧**：旧客户端若在 `POST /resume` 传 `execution_payload_override` 或在 `POST /tasks` 传 `git_branch_override`/`simulate_*`，将从“被接受”变为 **`422 Unprocessable Entity`**；对原有 38 条非 Copilot API 无任何影响。 |
| **回滚方案** | 独立小步 Commit（Commit #1），回滚单个提交即可恢复；不涉及 DB 变更。 |
| **对应新增测试** | `tests/test_phase1_5_security_hardening.py`：显式提交 `git_branch_override`、`execution_payload_override`、`simulate_sleep_sec`、`simulate_error`、`simulate_l4_failure`、`simulate_failure` 全部断言 `422`；验证 `PolicyEngine` 忽略任何 `policy_context["git_branch"]`；验证通过 DI 注入 `"main"` 时 L3 被拒且审计落盘。 |
| **验收条件** | 生产源码 `apps/forge_backend/` 中 `git_branch_override`、`execution_payload_override`、`simulate_l4_failure`、`simulate_sleep_sec`、`simulate_error`、`simulate_failure` 检索结果为 **0 处**；所有对抗探针返 `422` 或 `403`。 |
| **风险等级** | **P0 极高（安全阻断）** |

---

### [P0-2] 修复工具与任务幂等性及并发唯一键冲突

| 字段 | 详细设计 |
|---|---|
| **原始审计编号** | `P0-2`（ADV-2 / ADV-3 / ADV-3b FAIL） |
| **原始证据** | `tools.py:343-359`、`orchestrator.py:498-508`、`approvals.py:76-86` 均未校验 `payload_sha256`/`tool_name`/`task_type`，导致同幂等键不同参数静默返回旧缓存（ADV-3/3b FAIL）；`tools.py:434-458` 5 协程并发同新幂等键触发 `4× IntegrityError`（ADV-2 FAIL）且在 L4 场景下先消耗审批再崩溃；漏处理 `STARTED`/`FAILED` 状态。 |
| **根因** | “先查再插”的非原子检查在并发下必然撞唯一索引，且未做请求内容哈希比对、未捕获特定唯一约束异常、未区分 `STARTED`/`FAILED`/`UNKNOWN_OUTCOME` 语义。 |
| **计划修改的文件** | `apps/forge_backend/models/entities.py`（仅 `CopilotTaskRun` 新增可空 `request_hash` 列）、`scripts/migrate_phase1_5_copilot.py`（新增可重复迁移脚本）、`apps/forge_backend/copilot/canonical.py`（新增统一规范化模块）、`apps/forge_backend/copilot/tools.py`、`apps/forge_backend/copilot/orchestrator.py`、`apps/forge_backend/copilot/approvals.py`、`apps/forge_backend/copilot/state_machine.py`（新增 `IdempotencyConflictError(409)`、`ToolExecutionInProgressError(409)`）。 |
| **具体修改方法** | 1. 统一幂等作用域：任务层 `(tenant_id, idempotency_key)` + `request_hash = SHA256(canonical(task_type, validated_input, timeout_seconds, approval_ttl_seconds, schema_v1))`；工具层 `(tenant_id, task_id, idempotency_key)` + `tool_name` + `payload_sha256 = SHA256(canonical(tool_name, validated_args, schema_v1))`（因 `task_id` 归属唯一 `tenant_id`，与 `(tenant_id, task_id, tool_name, idempotency_key)` 语义对齐且禁止同一 `task_id` 下跨工具复用同一 `idempotency_key`）。<br>2. 任务创建、审批创建、工具占位均改为“先查重校验冲突 → 同事务尝试插入并精准捕获唯一约束 `IntegrityError`（判断 constraint 名称/SQLite UNIQUE 字段，绝不吞其他异常）→ 回滚后重读并按状态分支返回或抛 `409 IDEMPOTENCY_KEY_CONFLICT`”。<br>3. 工具查重严格区分全部状态：`SUCCEEDED` 同参返缓存、异参/异工具返 `409`；`UNKNOWN_OUTCOME` 禁重试抛 `UnknownToolOutcomeError`；`STARTED` 对有副作用工具禁重入返 `409 TOOL_EXECUTION_IN_PROGRESS`（崩溃遗留则升级 `UNKNOWN_OUTCOME`）；`FAILED` 对有副作用工具禁以同键重放（返 `409`），对纯只读无副作用工具须用新幂等键或显式允许策略。<br>4. 幂等校验和冲突拦截严格位于 **L4 审批消费之前**，冲突时零消耗审批。 |
| **数据库事务边界** | 详设计见 `PHASE1_5_TRANSACTION_DESIGN.md` 第三、四节（单次 `TX-Reserve` 内先完成幂等查重与冲突拦截，唯一键冲突立即回滚整个 `TX-Reserve`）。 |
| **并发控制方法** | 依赖数据库唯一约束（`uq_copilot_task_tenant_idem`、`uq_copilot_tool_task_idem`、`uq_copilot_approval_tenant_idem`）+ 精准 `IntegrityError` 捕获回查；辅以单进程 `asyncio.Lock` 减少 SQLite 锁争用（明确声明 SQLite 仅保单进程强并发，多 Worker 需迁 PostgreSQL）。 |
| **兼容性影响** | 同幂等键同参数行为不变（返 200 `idempotent_replay=true`）；**同幂等键不同参数**从静默返 200 改为 **`409 IDEMPOTENCY_KEY_CONFLICT`**。`CopilotTaskRun.request_hash` 可空，兼容历史存量行。 |
| **回滚方案** | 独立小步 Commit；若需回滚表列，可空列 `request_hash` 不影响旧代码读取（SQLite 3.35+ 支持 `DROP COLUMN`，或保持向后兼容忽略）。 |
| **对应新增测试** | ADV-2（10 协程并发相同新幂等键，仅 1 次真实执行、0 次 `IntegrityError`）、ADV-3（工具层同键异参/异工具 409）、ADV-3b（任务层同键异参 409）、L4 幂等冲突不消耗审批测试、`STARTED`/`FAILED` 重入语义测试。 |
| **验收条件** | 10 协程并发零 500/零 `IntegrityError`，DB 中该幂等键仅 1 条执行记录；所有同键异参均返 `409`；L4 冲突后 `approval.consumed_at IS NULL`。 |
| **风险等级** | **P0 极高（数据一致性与防重放阻断）** |

---

### [P0-3] 修复 L4 审批消费与 Tool `STARTED` 占位的事务边界

| 字段 | 详细设计 |
|---|---|
| **原始审计编号** | `P0-3`（ADV-12 崩溃窗口缺陷） |
| **原始证据** | `approvals.py:347-444` 在 TX1 独立提交 `consumed_at`；`tools.py:434-458` 在 TX2 才插入 `CopilotToolCall(STARTED)`；两事务之间进程崩溃会永久烧毁审批却留下 0 条工具记录；执行后提交 `SUCCEEDED` 前崩溃会遗留 `STARTED`，重入撞唯一约束抛 500。 |
| **根因** | 审批消费与工具执行权占位被拆到了两个互不感知的 `async with session_factory()` 中，违背“DB 内审批消费与执行占位必须同生共死”的事务原子性原则。 |
| **计划修改的文件** | `apps/forge_backend/copilot/approvals.py`、`apps/forge_backend/copilot/policy.py`、`apps/forge_backend/copilot/tools.py`、`apps/forge_backend/copilot/orchestrator.py`、`apps/forge_backend/api/copilot_routes.py`（增加受控 `UNKNOWN_OUTCOME` 人工核验/对账服务方法与可选内部接口或明确机制）。 |
| **具体修改方法** | 1. 拆分 `PolicyEngine.authorize_in_session(session, ...)` 与 `CopilotApprovalService.verify_and_consume_in_session(session, ...)`，不自行 `commit()`，把事务所有权收口到 `CopilotToolRegistry.invoke()` 的单次 **`TX-Reserve`**。<br>2. 在 `TX-Reserve` 的同一 `AsyncSession` 内顺序完成：重读 `CopilotTaskRun`（校验 `RUNNING` 与 `tenant_id`）→ 幂等查重与冲突校验 → `PolicyEngine` 权限与 L3 检查 → L4 审批完整校验与 SQL CAS 消费（`UPDATE copilot_approvals SET consumed_at=:now, version=version+1 WHERE ...` 检查 `rowcount == 1`）→ 插入 `CopilotToolCall(execution_status='STARTED')` → 单次 `await session.commit()`。<br>3. 任一步失败或 `IntegrityError` 一律 `rollback()`，审批**零消耗**、不执行外部 handler。<br>4. `TX-Reserve` 提交成功后，在事务外执行 `asyncio.wait_for(spec.handler(...))`；完成后在 **`TX-Complete`** 中用 SQL CAS（`WHERE id=:id AND execution_status='STARTED'`）更新为 `SUCCEEDED` / `UNKNOWN_OUTCOME` / `FAILED`。<br>5. 增加启动/恢复期陈旧 `STARTED` 扫描处理（`reconcile_stale_started_calls`）及人工对账方法（`reconcile_unknown_outcome`），将崩溃遗留的有副作用 `STARTED` 显式升级为 `UNKNOWN_OUTCOME` 并阻断自动重试，明确声明 DB 事务不覆盖外部副作用。 |
| **数据库事务边界** | 严格分为 `TX-Reserve`（DB 原子审批消费+占位）→ 外部副作用执行（非 DB 事务）→ `TX-Complete`（DB 原子结果落盘）。详见 `PHASE1_5_TRANSACTION_DESIGN.md` 第四节。 |
| **并发控制方法** | 同一事务内结合 `uq_copilot_tool_task_idem` 与 `CopilotApprovalRecord` SQL CAS (`WHERE consumed_at IS NULL AND version = :v`)，确保并发请求至多 1 个提交成功。 |
| **兼容性影响** | 对外 API 契约保持不变；单测若直接调用 `verify_and_consume_for_l4`，保留薄包装方法（开独立 session 调用 `*_in_session` 并提交）以兼容单元测试。 |
| **回滚方案** | 独立小步 Commit；不改变任何表结构。 |
| **对应新增测试** | 覆盖 A–F 全部 6 类故障窗口验证（含独立临时库模拟 TX-Reserve 回滚审批不消耗、模拟 handler 后未落盘留 `STARTED` 升级 `UNKNOWN_OUTCOME`、10 协程并发消费 L4 工具零双副作用/零孤儿审批、子进程崩溃恢复测试）。 |
| **验收条件** | 任意模拟 `TX-Reserve` 阶段失败后 `approval.consumed_at IS NULL` 且 `tool_calls == 0`；模拟执行后崩溃重入绝不触发 `IntegrityError` 且绝不重复执行副作用；6 类故障表逐项实测有据。 |
| **风险等级** | **P0 极高（崩溃一致性阻断）** |

---

### [P0-4] 任务状态转换建立真正的 SQL CAS 与单一事务边界

| 字段 | 详细设计 |
|---|---|
| **原始审计编号** | `P0-4`（`PHASE1_RELIABILITY_AUDIT.md`） |
| **原始证据** | `orchestrator.py:425-475`（`_transition_task`）仅做 ORM `task.version += 1` 无 SQL `WHERE version = :v AND status = :s`；`approvals.py:296-314`（`reject`）绕过 Orchestrator 另起 `_loop_locks` 直接改写 `CopilotTaskRun`；`orchestrator.py:673-685`（`cancel_task`）将任务取消与审批取消拆成两个独立事务。 |
| **根因** | 缺乏单一任务状态所有权与数据库层乐观锁 CAS，单进程内 `reject` vs `resume`/`cancel` 即可产生丢失更新，多 Worker 下完全无并发防护。 |
| **计划修改的文件** | `apps/forge_backend/copilot/orchestrator.py`、`apps/forge_backend/copilot/approvals.py`、`apps/forge_backend/api/copilot_routes.py`、`apps/forge_backend/copilot/state_machine.py`（新增 `TaskCASConflictError(409)`）。 |
| **具体修改方法** | 1. 确立 `CopilotOrchestrator` 为 `CopilotTaskRun` 状态修改的**唯一所有权边界**，新增 `transition_task_in_session(session, ...)`，所有状态转换强制执行原子 SQL CAS：<br>`UPDATE copilot_task_runs SET status=:new, status_history_json=:hist, ..., version=version+1 WHERE id=:id AND tenant_id=:t AND status=:expected_status AND version=:expected_version`。<br>2. 严格校验 `res.rowcount == 1`，若不为 1 立即回滚并抛出 `TaskCASConflictError`（HTTP `409 TASK_CAS_CONFLICT`），严禁继续后续副作用。<br>3. 收口 `reject` 流程：路由 `POST /approvals/{id}/reject` 交由 `orchestrator.reject_approval(...)` 编排，在**同一个数据库事务**内先调用 `approval_service.reject_in_session(session, ...)`（SQL CAS `PENDING -> REJECTED`），再调用 `orchestrator.transition_task_in_session(session, ...)`（SQL CAS `WAITING_APPROVAL -> FAILED(APPROVAL_REJECTED)`）；任一 CAS 失败整体回滚。<br>4. 收口 `cancel_task` 流程：在**同一个数据库事务**内先 SQL CAS 更新 `CopilotTaskRun -> CANCELLED`，再同事务调用 `approval_service.cancel_pending_in_session(session, ...)` 批量 SQL CAS 更新 `PENDING -> CANCELLED`，一次提交。<br>5. `resume_task` 在推进 `WAITING_APPROVAL -> RUNNING` 前先执行权限与审批合法性只读预检，再通过 SQL CAS 独占式抢占 `RUNNING`（并发双 `resume` 仅 1 个能抢占成功）。 |
| **数据库事务边界** | 任务取消、审批拒绝联动任务失败、任务状态跃迁均在单一事务内由 SQL CAS 原子提交。详见 `PHASE1_5_TRANSACTION_DESIGN.md` 第五节。 |
| **并发控制方法** | **数据库层 SQL CAS 为主，单进程 `asyncio.Lock` 仅作辅助减争用**；诚实声明 SQLite 受限于单文件写锁，不支持多 Worker 生产部署，多 Worker 需切换 PostgreSQL。 |
| **兼容性影响** | 正常串行请求行为 100% 兼容；并发冲突时从“静默覆盖/丢失更新”变为明确返回 `409 TASK_CAS_CONFLICT` 或 `409 APPROVAL_CAS_CONFLICT`。 |
| **回滚方案** | 独立小步 Commit；不改变表结构（`version` 字段已存在）。 |
| **对应新增测试** | 并发双 `cancel`（仅 1 成功、1 返 `409`）；`approve` vs `reject` 竞态（互斥、终态一致）；`cancel` vs `resume` 竞态（取消胜则零副作用、恢复胜则取消返 `409`）；直接构造过期 `expected_version` 验证 SQL CAS 拦截。 |
| **验收条件** | 代码库中除 `CopilotOrchestrator` 外再无任何模块直接修改 `CopilotTaskRun.status`；全部并发测试最终 DB 中 Task 与 Approval 状态 100% 一致。 |
| **风险等级** | **P0 极高（状态一致性阻断）** |

---

### [P1-1] 任务所有权与跨用户访问/取消权限隔离

| 字段 | 详细设计 |
|---|---|
| **原始审计编号** | `P1-1`（ADV-9 FAIL） |
| **原始证据** | ADV-9 实测同租户 `qa_demo` 直接调用 `POST /tasks/{designer_task_id}/cancel` 返回 HTTP `200` 成功取消他人任务；`viewer_demo` 跨用户读取他人 Trace 返回 `200`；`resume_task:763` 先将任务置为 `RUNNING` 再在图内鉴权导致低权角色可毒杀他人任务。 |
| **根因** | 仅校验了 `tenant_id` 和宽泛接口角色列表，未在 Service 层校验任务归属 `created_by` 与管理/审批主体边界。 |
| **计划修改的文件** | `apps/forge_backend/copilot/policy.py`（新增统一访问控制助手 `assert_can_read_task` / `assert_can_cancel_task` / `assert_can_resume_task` / `assert_can_read_approval`）、`apps/forge_backend/copilot/orchestrator.py`、`apps/forge_backend/copilot/approvals.py`、`apps/forge_backend/copilot/trace.py`、`apps/forge_backend/api/copilot_routes.py`。 |
| **具体修改方法** | 确立清晰的开发态主体权限矩阵（HTTP 层 + Service 层双重生效）：<br>1. **任务读取 / Trace 读取**：仅允许 `task.created_by == user.username`（任务创建者）、`Role.ADMIN`（同租户管理员），或 `Role.LEAD_DESIGNER` 在审核同租户存在关联审批单的任务时只读查看上下文；其他同租户用户（如 `VIEWER`、`QA_ENGINEER` 跨用户访问）一律拒绝 `403 TASK_ACCESS_DENIED`；`list_tasks` 在 SQL `WHERE` 子句中按主体范围过滤。<br>2. **任务取消 (`cancel_task`)**：仅允许 `task.created_by == user.username` 或 `Role.ADMIN`；同租户其他用户（含 `QA_ENGINEER`、`LEAD_DESIGNER` 取消他人任务）一律返回 `403 TASK_OWNERSHIP_REQUIRED`。<br>3. **任务恢复 (`resume_task`)**：在执行任何 `WAITING_APPROVAL -> RUNNING` 状态转换**之前**，于 Service 层强制校验：① 用户具有审批目标所需权限级别（如 L4 须 `Role.LEAD_DESIGNER` 或 `Role.ADMIN`），且 ② 用户为任务创建者或授权审批执行角色（`LEAD_DESIGNER`/`ADMIN`），防止低权用户先把他人任务切 `RUNNING` 再毒杀。<br>4. **审批读取 / 列表**：`ADMIN` 与 `LEAD_DESIGNER` 可读同租户审批（审批职责需要）；普通用户（`QA_ENGINEER`/`VIEWER`）仅可读 `requested_by == user.username` 的审批（SQL 层过滤，见 P1-6）。<br>5. 跨租户访问统一返回 `404`（防租户 ID 探测）。 |
| **数据库事务边界** | 全部主体归属校验在只读查询或状态变更事务开始前/事务内完成，拒绝时零写库。 |
| **并发控制方法** | 无状态权限判定；配合 SQL `WHERE` 过滤防止越权泄漏。 |
| **兼容性影响** | **有意安全收紧**：现有单测 `test_phase1_copilot_lifecycle.py:107-111` 中 `viewer_demo` 读取 `qa_demo` 任务将按新规返回 `403`（测试将同步更新为断言跨用户 `403` 与管理员/本人 `200`，绝非放宽断言）。原有 38 条非 Copilot API 无影响。 |
| **回滚方案** | 独立小步 Commit；不涉及 DB 变更。 |
| **对应新增测试** | 用户 A 创建任务 → 同租户用户 B (`qa`/`viewer`/`designer`) 读任务/读 Trace/取消/恢复/读审批矩阵全覆盖；`ADMIN` 合法管理；跨租户隔离 404；Service 层直调校验覆盖。 |
| **验收条件** | ADV-9 复测中 `qa_demo` 取消 `designer_demo` 任务返 `403`、任务仍保持原态；`viewer_demo` 跨用户读 Trace 返 `403`；低权用户调 `/resume` 返 `403` 且任务停在 `WAITING_APPROVAL` 未被切 `RUNNING`。 |
| **风险等级** | **P1 高（越权与 IDOR 缺陷）** |

---

### [P1-2] 统一 Payload Canonicalization 规范化模块

| 字段 | 详细设计 |
|---|---|
| **原始审计编号** | `P1-2`（`PHASE1_SECURITY_AUDIT.md`） |
| **原始证据** | `approvals.py:71` 对原始 `dict` 调 `canonical_payload_hash`，而 `tools.py:384-385, 412` 先经 Pydantic `model_validate` + `model_dump(mode="json", exclude_none=True)` 后再算哈希；`trace.py:43-46` 的 `json.dumps` 未设 `allow_nan=False`、未处理 `Decimal`/`datetime`/Unicode NFC/浮点等价，含 `None` 或省略默认值时合法审批会被误杀或出现歧义。 |
| **根因** | 缺乏全系统唯一的规范化序列化入口，且审批建单阶段跳过了目标工具的 Pydantic Schema 规范化。 |
| **计划修改的文件** | **新增** `apps/forge_backend/copilot/canonical.py`；修改 `apps/forge_backend/copilot/trace.py`（重导出/委托）、`apps/forge_backend/copilot/approvals.py`、`apps/forge_backend/copilot/tools.py`、`apps/forge_backend/copilot/orchestrator.py`。 |
| **具体修改方法** | 1. 在 `canonical.py` 建立唯一规范化管线：<br>   - 递归规范化器 `_normalize(obj)`：`str` 做 `unicodedata.normalize("NFC", s)`；`datetime` 转 UTC ISO-8601（带 `Z` 或 `+00:00` 统一格式）；`Decimal` 校验有限性并标准化去尾零；`float` 拒绝 `NaN`/`Infinity`（`allow_nan=False`）且标准化整值浮点（或保留 JSON 确定性表示）；`dict` 按规范化键名排序；`list`/`tuple` 保持元素顺序递归规范化。<br>   - 提供 `canonical_json(obj) -> str`（`sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(",", ":")`）与 `compute_canonical_hash(namespace, name, normalized_payload, schema_version="v1") -> str`。<br>2. 审批建单前先通过 `tool_registry.normalize_arguments(tool_name, raw_payload)`（执行同一 Pydantic `args_model.model_validate` → `model_dump(mode="json", exclude_none=True)`），再调用 `compute_canonical_hash("tool", tool_name, clean_args, schema_version)`。<br>3. 审批核验、工具幂等、任务幂等全部调用 `canonical.py`，彻底消除重复哈希逻辑。 |
| **数据库事务边界** | 纯内存确定性计算，零 DB 副作用。 |
| **并发控制方法** | 无状态纯函数，线程/协程安全。 |
| **兼容性影响** | 新旧审批哈希格式带入 `tool_name` 与 `schema_version`，仅影响新创建的审批与幂等校验（开发磁盘库中目前无任何历史 `copilot_approvals` 记录）。 |
| **回滚方案** | 独立小步 Commit。 |
| **对应新增测试** | 固定 SHA-256 测试向量单测：键顺序不同/Unicode NFD vs NFC/嵌套对象/`None` vs 缺省字段/默认值补全/`Decimal`/不同时区同一 `datetime` 产生完全一致哈希；`NaN`/`Infinity` 明确拒绝；列表顺序变化与单字段篡改产生不同哈希；审批建单与工具执行哈希 100% 匹配。 |
| **验收条件** | 全仓库仅 `canonical.py` 一处计算 SHA-256 载荷哈希；全部固定测试向量与边界测试 100% 通过。 |
| **风险等级** | **P1 高（防篡改语义基础）** |

---

### [P1-3] `X-Request-ID` 输入校验与全链路透传

| 字段 | 详细设计 |
|---|---|
| **原始审计编号** | `P1-3`（ADV-11 FAIL） |
| **原始证据** | `main.py:306-314` 原样信任客户端 `X-Request-ID`，ADV-11 发送 161 字符超长值原样回显并写入 `String(64)` 字段，存在 PostgreSQL 截断 500 风险与日志/响应头注入面。 |
| **根因** | 中间件未做白名单正则、长度上限与控制字符过滤。 |
| **计划修改的文件** | `apps/forge_backend/copilot/trace.py`（新增 `validate_or_generate_request_id`）、`apps/forge_backend/main.py`（更新 `attach_request_id` 中间件及未捕获异常响应头兜底）、`apps/forge_backend/api/copilot_routes.py`（确保 `request_id` 传入 Orchestrator/Step/ToolCall/Trace）。 |
| **具体修改方法** | 1. 定义严格正则：`^[A-Za-z0-9._-]{1,64}$`（禁止换行 `\r`/`\n`、空格、控制字符、Unicode 畸形字符，最大 64 字符匹配 DB `String(64)`）。<br>2. **策略明确**：对全站中间件（保护 38 条旧 API 兼容性），若客户端未传或不合法（超长、含换行或非法字符），**丢弃不可信值并生成全新服务端 ID `req_<16hex>`**，写入 `request.state.request_id` 与响应头 `X-Request-ID`（并记录一条结构化告警日志，不打印原始恶意头）；同时确保 `CopilotError`、`HTTPException` 与未捕获 `500` 异常响应均携带有效 `X-Request-ID`。<br>3. 核查 `request_id` 贯穿写入 `CopilotTaskRun.request_id`、Step/ToolCall 上下文与导出的 Trace JSON。 |
| **数据库事务边界** | 中间件在进入任何业务事务前生成合法 `request_id`。 |
| **并发控制方法** | 请求级 `request.state` 隔离，无共享状态。 |
| **兼容性影响** | 合法 `X-Request-ID`（如 `req-phase1-life-001`）100% 透传；非法/超长值替换为合法服务端 ID，不破坏旧 38 条 API。 |
| **回滚方案** | 独立小步 Commit。 |
| **对应新增测试** | 合法 1–64 字符透传；65/161 字符超长替换；含 `\r\n`/空格/恶意注入头替换；422/403/404/409/500 异常响应均含合法 `X-Request-ID`；Trace 中 `request_id` 与响应头一致。 |
| **验收条件** | ADV-11 复测发送 161 字符头，响应头与入库 `request_id` 长度均 `<= 64` 且严格匹配 `^[A-Za-z0-9._-]{1,64}$`。 |
| **风险等级** | **P1 中高（注入面与跨库兼容性）** |

---

### [P1-4（审计编号 P1-5）] Trace 与异常输出敏感信息脱敏强化

| 字段 | 详细设计 |
|---|---|
| **原始审计编号** | 任务书 `P1-4` / 独立审计 `P1-5`（ADV-11 FAIL） |
| **原始证据** | ADV-11 实测嵌套 `X-API-KEY`（连字符）、`JWT`、`auth`、`pwd` 全部泄漏进 Trace JSON（`leaked=true`）；`tools.py:450`、`trace.py:215` 的 `authorization_reason` 与 `copilot_routes.py:157` 的 `exc.message` 漏调 `redact_string`。 |
| **根因** | 键名匹配未剥离分隔符 `-`/`_`/空格，词表缺少 `jwt`/`auth`/`pwd`/`session`/`dsn` 等常见凭据别名，且部分日志/错误出口漏调字符串脱敏。 |
| **计划修改的文件** | `apps/forge_backend/copilot/trace.py`、`apps/forge_backend/copilot/tools.py`、`apps/forge_backend/api/copilot_routes.py`。 |
| **具体修改方法** | 1. 新增统一 `normalize_key_tokens(key: str)`：先按非字母数字切词（处理 `X-API-KEY`、`user_pwd`、`accessToken` 驼峰拆词），再生成紧凑归一化键名 `re.sub(r"[^a-z0-9]", "", key.lower())`。<br>2. **分层精确匹配（防误伤普通业务字段）**：<br>   - 紧凑子串敏感词：`password`, `passwd`, `secret`, `apikey`, `privatekey`, `accesskey`, `refreshkey`, `authorization`, `cookie`, `credential`, `connectionstring`, `clientsecret`, `authtoken`, `accesstoken`, `refreshtoken`, `sessionid`, `sessiontoken`；<br>   - 独立词边界敏感词（按拆词精确命中，避免误伤 `author` / `authority` / `tokenizer_mode` 等业务词）：`pwd`, `jwt`, `auth`, `token`, `session`, `dsn`, `pass`（仅独立词）。<br>3. 扩充 `redact_string` 正则：覆盖 `Bearer ...`、`Basic ...`、`sk-...`、JWT 三段式 `eyJ...`、数据库连接串凭据 `://user:pass@host`、URL Query 敏感参数 `([?&](?:api[_-]?key|token|access_token|pwd|password|secret|jwt|auth)=)([^&#\s]+)`、私钥块 `-----BEGIN ... PRIVATE KEY-----`。递归处理嵌套 `dict`/`list`/`tuple`/HTTP Header/异常文本。<br>4. 补齐全部漏调点：`tools.py:450` (`redact_string(decision.reason)`)、`trace.py:215` (`redact_string(tc.authorization_reason)`)、`copilot_routes.py:157` (`redact_string(exc.message)`)、`copilot_routes.py:124` (`redact_string(task.error_summary)`)。 |
| **数据库事务边界** | 写入前与导出前双重脱敏，确保持久化列本身亦不存明文凭据。 |
| **并发控制方法** | 纯函数 + 预编译正则，无共享可变状态。 |
| **兼容性影响** | 普通业务字段（如 `target_card_id`、`author_name`、`check_profile`、`max_tokens`）不受误伤；所有真实密钥/凭据均替换为 `[REDACTED]` / `[REDACTED_SECRET]`。 |
| **回滚方案** | 独立小步 Commit。 |
| **对应新增测试** | ADV-11 全量绕过用例（`X-API-KEY`、`JWT`、`auth`、`pwd`、`Cookie`、`Set-Cookie`、`session_id`、URL query `?api_key=xxx`、PG 连接串 `postgresql://u:p@h/db`、异常消息含 `Bearer` / `sk-...`）全部脱敏 + 防误伤测试（`author`、`card_name`、`proposed_note` 完整保留）。 |
| **验收条件** | ADV-11 复测全部敏感字段 `leaked == false`；普通业务字段误伤率为 0%。 |
| **风险等级** | **P1 高（凭据泄漏安全缺陷）** |

---

### [P1-5（审计编号 P1-4）] 终态任务审批状态一致性与消除 N+1

| 字段 | 详细设计 |
|---|---|
| **原始审计编号** | 任务书 `P1-5` / 独立审计 `P1-4`（ADV-13 FAIL） |
| **原始证据** | `orchestrator.py:653-664` 的 `get_pending_approval_id` 未过滤 `status == 'PENDING'`，导致 ADV-13 实测已 `SUCCEEDED` 的任务仍返回已消费的 `pending_approval_id`；`copilot_routes.py:214-216` 对 `list_tasks` 循环逐条查询产生 N+1 SQL。 |
| **根因** | 查询审批时只按 `created_at desc` 取最新一条，既未判断任务状态也未限定审批必须处于 `PENDING` 且未过期未消费。 |
| **计划修改的文件** | `apps/forge_backend/copilot/orchestrator.py`、`apps/forge_backend/api/copilot_routes.py`。 |
| **具体修改方法** | 1. `get_pending_approval_id(tenant_id, task_id, task_status=...)`：若任务状态 `!= WAITING_APPROVAL`，**直接返回 `None`**（绝不暴露已消费/已拒/已取消/已过期引用）。<br>2. 当且仅当任务为 `WAITING_APPROVAL` 时，查询满足 `tenant_id == :t AND task_id == :tid AND status == 'PENDING' AND consumed_at IS NULL AND expires_at > :now` 的最新审批 ID（同时对已超期行执行懒过期）。<br>3. 新增批量查询 `get_pending_approval_ids_map(tenant_id, tasks)`，在 `list_tasks` 中仅用 1 条 `WHERE task_id IN (...)` 查询映射全部 `WAITING_APPROVAL` 任务，彻底消除 N+1。 |
| **数据库事务边界** | 只读查询（仅在命中超期 `PENDING` 时触发单条 SQL CAS 懒过期更新）。 |
| **并发控制方法** | 直接读取权威业务数据库状态，绝不依赖旧 Checkpoint 缓存。 |
| **兼容性影响** | **修复缺陷**：`SUCCEEDED`/`FAILED`/`CANCELLED`/`TIMED_OUT`/`RUNNING` 任务响应中 `pending_approval_id` 统一变为 `null`；`WAITING_APPROVAL` 任务行为不变。 |
| **回滚方案** | 独立小步 Commit。 |
| **对应新增测试** | ADV-13 回归：验证 `WAITING_APPROVAL` 返回有效 `apr_id`，而 `SUCCEEDED` / `FAILED` / `CANCELLED` / `TIMED_OUT` 及审批过期后均返回 `pending_approval_id is None`；验证 `list_tasks` 批量映射正确。 |
| **验收条件** | 任意非 `WAITING_APPROVAL` 任务响应的 `pending_approval_id` 恒为 `None`；`list_tasks` 不再产生逐行 SQL 循环。 |
| **风险等级** | **P1 中高（状态机与 API 契约一致性）** |

---

### [P1-6] 审批列表 SQL 层过期同步、授权过滤与分页

| 字段 | 详细设计 |
|---|---|
| **原始审计编号** | `P1-6`（`PHASE1_CODE_REVIEW.md`、`PHASE1_SECURITY_AUDIT.md`） |
| **原始证据** | `approvals.py:131-161` 先在 SQL 执行 `.limit(limit).offset(offset)`，再在 Python 内存中过滤 `if status: rows = [r for r in rows if r.status == status]`。当较新的非目标状态记录超过 `limit` 时，较旧的合法 `PENDING` 审批会被静默吞掉；且无主体授权范围 SQL 过滤。 |
| **根因** | 为兼容懒过期把 `status` 过滤推迟到了分页之后的 Python 内存中。 |
| **计划修改的文件** | `apps/forge_backend/copilot/approvals.py`、`apps/forge_backend/api/copilot_routes.py`。 |
| **具体修改方法** | 1. 在 `list_approvals` 查询前，在同一事务中先执行单条批量 SQL 懒过期更新：<br>`UPDATE copilot_approvals SET status = 'EXPIRED', version = version + 1 WHERE tenant_id = :t AND status = 'PENDING' AND expires_at <= :now`。<br>2. 随后将全部过滤条件（`tenant_id`、主体授权范围 `requested_by == user.username` 对非审批角色、`status`、`task_id`、可选时间范围 `created_after`/`created_before`）**全部下推到 SQL `WHERE` 子句**，最后再执行 `ORDER BY created_at DESC, id DESC LIMIT :limit OFFSET :offset`。<br>3. 严禁先取一页再在内存删记录。 |
| **数据库事务边界** | 批量过期 `UPDATE` 与分页 `SELECT` 在同一 `AsyncSession` 事务中完成，确保分页视图与过期状态强一致。 |
| **并发控制方法** | 过期更新附带 `WHERE status = 'PENDING' AND expires_at <= :now`，天然幂等防覆盖已批准记录。 |
| **兼容性影响** | 路由签名与响应模型 100% 兼容（新增可选查询参数如时间范围保持默认 `None`）；分页结果由“错误漏数据”恢复为严格准确。 |
| **回滚方案** | 独立小步 Commit。 |
| **对应新增测试** | 创建 1 条旧 `PENDING` + 10 条新 `APPROVED`/`REJECTED` 审批，按 `status=PENDING&limit=5&offset=0` 查询必须命中旧 `PENDING`；验证超期记录在 `status=EXPIRED` 查询中被准确返回、`status=PENDING` 中不再出现；验证非审批角色仅看到自己的审批且分页准确。 |
| **验收条件** | 所有过滤与授权条件 100% 在 SQL 层执行，分页边界与多页遍历不重不漏。 |
| **风险等级** | **P1 中高（正确性与授权分页缺陷）** |

---

### P2 缺陷完整清单与 Phase 1.5 处置决策（逐字提取自独立审计报告）

| 审计编号 | 原始证据（摘自 `PHASE1_INDEPENDENT_FINAL_VERDICT.md` 等） | 根因 | 修复方式 | 是否属于 Phase 1.5 | 是否可延后 | 延后风险 |
|---|---|---|---|---|---|---|
| **P2-1** | `orchestrator.py:516, 551, 788-795`：`resume_task` 假设最多 1 个 `interrupt()` 节点；`execution_mode="mock"` 硬编码覆盖了只读工作流；`APPROVED` 后过期在 `resume_task` 中先切 `RUNNING` 再返 200 `FAILED`（ADV-7 PARTIAL），语义不统一。 | 工作流元信息未从构建器声明；`resume_task` 漏判 `if "__interrupt__" in result:` 且过期检查未拦截 `APPROVED` 已超时状态。 | 1. `WorkflowSpec` 声明 `execution_mode`（`readonly_status_check` 标 `"real_readonly"`，演示流标 `"mock"`）；<br>2. `resume_task` 恢复前显式校验 `ap.expires_at <= now`（直接置过期/任务失败并返 `409 APPROVAL_EXPIRED`，语义与 `PENDING` 过期统一）；<br>3. `resume_task` 检查 `if "__interrupt__" in result:` 支持多审批节点工作流。 | **是（纳入 Phase 1.5）** | 不建议延后 | 直接阻塞 Phase 2 多步骤审批与真实 `execution_mode` 区分，且改动极小（<40 行）。 |
| **P2-2** | `tools.py:345` 与 `trace.py:154` 查询 `CopilotToolCall` 未显式附带 `tenant_id` 过滤（被既有测试 `test_phase1_copilot_persistence_and_trace.py:180` 与 `test_phase1_copilot_policy_and_approval.py:65-66` 误传假 `tenant_id` 反向暴露）。 | 过度依赖 `task_id` 全局唯一，未遵循纵深防御多租户显式条件原则。 | 在 `tools.py`、`trace.py` 全部 `CopilotToolCall` / `CopilotApprovalRecord` 查询显式附加 `tenant_id == tenant_id`；同步修正 2 处测试中传入真实 `tenant_id`。 | **是（纳入 Phase 1.5）** | 不可延后 | 与 P0-2/P1-1 强耦合，不修会造成跨租户隔离审计隐患。 |
| **P2-3** | `tools.py:153`：L3 路径穿越检查仅检测 `".." in target or target.startswith("/") or ":" in target`，在 Windows 平台未阻断反斜杠 `\` 与 UNC 路径 `\\server\share`。 | 使用了简陋字符串检查替代规范化路径沙箱校验。 | 拒绝任何包含 `\`、`\x00`、前导 `/`、驱动器符 `:` 的路径，并使用 `(sandbox_root / target).resolve().is_relative_to(sandbox_root.resolve())` 严格校验。 | **是（纳入 Phase 1.5）** | 不建议延后 | 本机为 Windows 11，Phase 2 一旦引入真实沙箱写文件将直接构成路径穿越漏洞。 |
| **P2-4** | `PHASE1_INDEPENDENT_AUDIT_BASELINE.md`：10 份既有 `PHASE1_*.md` 交付文档位于外部 Artifact 目录未入库；本机常驻 `:8080`（PID `14984`）仍跑旧版 38 路由实例，Live `:8080` 联合兼容性为 `NOT_VERIFIED`。 | 历史文档未归档进仓；旧后台进程未在 Phase 1 完成后重启。 | 1. Phase 1.5 的全部 9 份交付文档统一落盘 `docs/phase1_5_hardening/` 并随分支入库（不删除、不改写 `docs/phase1_independent_audit/`）；<br>2. **待 Stage B 完成并获用户明确批准后**，再有序重启 PID `14984` 执行 Live `:8080` 38+10 路由联合验证；若用户不批准重启，则如实保留 Live `:8080` 为 `NOT_VERIFIED` 并用独立临时端口完成真实子进程端到端验活。 | **部分纳入（文档入库属 Phase 1.5；重启 PID 14984 须用户显式批准）** | 重启旧常驻进程可按用户意愿延后 | 若不重启，本机默认 `:8080` 仍无法演示 Copilot 路由；但绝不擅自杀进程。 |

---

## 三、Stage B 获批后的小步提交实施顺序（共 12 个独立 Commit）

> **分支保护**：基于当前 `feat/phase1-copilot-orchestrator` (`fece102`) 创建新分支 `feat/phase1.5-hardening`；原分支完整保留不改写历史；`docs/phase1_independent_audit/` 9 份报告原封不动保护。

1. **Commit 01 (`P0-1`)**：移除生产 API 测试后门（`execution_payload_override`、`git_branch_override`、`simulate_*`），增加严格输入 Schema 与 `PolicyEngine` 分支读取 DI 隔离，迁移既有测试桩。
2. **Commit 02 (`P1-1`)**：落地任务/审批/Trace 所有权与角色隔离规则（HTTP + Service 双层校验），修复 `resume` 预检防毒杀。
3. **Commit 03 (`P1-2`)**：新增唯一规范化模块 `apps/forge_backend/copilot/canonical.py` 并统一接入审批、工具、任务哈希，附固定测试向量单测。
4. **Commit 04 (`P0-2` + DB Migration)**：在 `CopilotTaskRun` 增加可空 `request_hash` 列与可重复迁移脚本 `scripts/migrate_phase1_5_copilot.py`，实现任务/工具/审批幂等哈希冲突 `409` 与并发唯一键 `IntegrityError` 精准捕获回查（含 `P2-2` 补全 `tenant_id` 过滤）。
5. **Commit 05 (`P0-3`)**：合并 L4 审批消费与 `CopilotToolCall(STARTED)` 落盘到单次 `TX-Reserve`，实现 `TX-Complete` SQL CAS 更新、陈旧 `STARTED` 升级 `UNKNOWN_OUTCOME` 及受控人工对账方法。
6. **Commit 06 (`P0-4`)**：`CopilotOrchestrator` 实现 `CopilotTaskRun` 原子 SQL CAS，收口 `reject` 与 `cancel_task` 至单一事务边界，彻底消除双锁双写。
7. **Commit 07 (`P1-3`)**：强化 `X-Request-ID` 中间件正则与 ≤64 字符校验、异常响应头兜底与全链路透传。
8. **Commit 08 (`P1-4`/审计 `P1-5`)**：升级 `trace.py` 键归一化脱敏器与 URL/连接串/异常消息脱敏，补齐全部漏调点。
9. **Commit 09 (`P1-5`/审计 `P1-4`)**：修复 `get_pending_approval_id` 终态一致性并实现 `list_tasks` 批量映射消除 N+1。
10. **Commit 10 (`P1-6`)**：重构 `list_approvals` 为同事务批量 SQL 过期同步 + SQL 授权/状态过滤后分页。
11. **Commit 11 (`P2-1` + `P2-3`)**：支持多中断点与工作流动态 `execution_mode`、统一 `APPROVED` 过期 `409` 语义、补强 Windows/UNC 路径穿越防护。
12. **Commit 12 (`Regression & Evidence`)**：沉淀完整分层回归测试集（含 7 项并发、6 项崩溃恢复与 12 项独立对抗测试），跑通全量验证，产出 9 份 Phase 1.5 验收文档。
