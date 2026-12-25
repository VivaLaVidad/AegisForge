# PHASE1_5_TRANSACTION_DESIGN — 数据库迁移、规范化、幂等与事务并发设计

> **核心纪律**：
> 1. 绝不宣称数据库事务能够原子覆盖外部 API、文件写入或 UE5 等外部副作用。
> 2. 绝不将单进程 `asyncio.Lock` + SQLite 包装为多 Worker / 分布式并发安全。
> 3. 绝不将 `Base.metadata.create_all` 当作生产数据库迁移机制。

---

## 一、数据库 Schema 审查与迁移方案

### 1.1 四张既有 Copilot 表核查结论

| 表名 | 现有关键约束与列 | Phase 1.5 变更需求 | 原因说明 |
|---|---|---|---|
| `copilot_task_runs` | `uq_copilot_task_tenant_idem(tenant_id, idempotency_key)`、`version` | **新增 1 个可空列：`request_hash VARCHAR(64) NULL`** | `input_summary_json` 经脱敏存储，无法反推原始请求哈希；需独立存储规范化请求 SHA-256 以实现 `P0-2` 同键异参 `409` 冲突拦截。 |
| `copilot_task_steps` | `task_id` 外键索引 | **零变更** | 现有列满足需求。 |
| `copilot_tool_calls` | `uq_copilot_tool_task_idem(task_id, idempotency_key)`、`tenant_id`、`tool_name`、`payload_sha256`、`execution_status`、`approval_id` | **零变更** | `task_id` 归属唯一 `tenant_id`，现有唯一约束配合 `tenant_id` 查询条件 + `tool_name` + `payload_sha256` 校验即可完全落地 `P0-2` 与 `P0-3`。 |
| `copilot_approvals` | `uq_copilot_approval_tenant_idem(tenant_id, idempotency_key)`、`payload_hash`、`consumed_at`、`version` | **零变更** | 现有列已满足 CAS 与防篡改需求。 |

### 1.2 可重复迁移脚本与跨库兼容性

- **迁移脚本**：Stage B 新增独立可重复脚本 `scripts/migrate_phase1_5_copilot.py`（支持 `--db-url` 与 `--dry-run`，仅在隔离库与显式指定库执行，**绝不隐式修改现有 `data/aegisforge_dev.db`**）：
  - SQLite：查询 `PRAGMA table_info(copilot_task_runs)`，若表存在且缺失 `request_hash` 则执行 `ALTER TABLE copilot_task_runs ADD COLUMN request_hash VARCHAR(64)`；幂等重跑无副作用。
  - 未来 PostgreSQL：使用标准 `ALTER TABLE copilot_task_runs ADD COLUMN IF NOT EXISTS request_hash VARCHAR(64)`（并在未来迁 PG 时纳入 Alembic 版本化迁移）。
- **历史存量数据兼容**：旧行 `request_hash IS NULL` 时，若遇相同 `idempotency_key` 回放，仅校对 `task_type` 一致后允许只读兼容（或标记为 legacy），新创建任务 100% 写入非空 64 位十六进制 SHA-256。
- **回滚方法**：
  - 向后兼容回滚：旧代码忽略未映射的 `request_hash` 列即可直接回退；
  - 彻底结构回滚（SQLite 3.35+ / PG）：`ALTER TABLE copilot_task_runs DROP COLUMN request_hash`。
- **生产声明**：`DatabaseManager.init_schema()` 中的 `Base.metadata.create_all` 仅用于新建空白临时测试库初始化，**不得作为存量库或生产环境迁移手段**。

---

## 二、统一 Payload Canonicalization 设计（修复 P1-2）

新增唯一规范化模块 `apps/forge_backend/copilot/canonical.py`，供 `approvals.py`、`tools.py`、`orchestrator.py` 共享，禁止其他文件私自调用 `json.dumps` 计算哈希：

1. **前置 Schema 规范化（消除审批建单与工具执行双口径）**：
   - 任何工具参数在计算审批 `payload_hash` 或工具 `payload_sha256` 前，必须统一先经过目标工具的 `args_model.model_validate(raw_args)` → `validated.model_dump(mode="json", exclude_none=True)`。
   - 这样可确保：① 额外字段在哈希前被 `extra="forbid"` 拒绝；② 省略默认值与显式传入默认值产出完全一致的结构；③ `None` 可选字段与缺失字段口径统一。
2. **值级确定性规约 `_canonicalize(val)`**：
   - `str`：执行 `unicodedata.normalize("NFC", val)`。
   - `bool` / `int`：直接保留（注意 `isinstance(True, int)` 须先判 `bool`）。
   - `float`：若 `math.isnan(val)` 或 `math.isinf(val)` 立即抛 `ValueError("Non-finite float not allowed in canonical JSON")`；若 `-0.0` 归约为 `0.0`。
   - `Decimal`：拒绝 `NaN`/`Infinity`，规范化为精确十进制字符串或无尾零规范表示。
   - `datetime` / `date`：强制转为 UTC（`as_utc`）并格式化为统一 ISO-8601 UTC 字符串（含微秒归一化）。
   - `dict`：所有键规范化为 NFC 字符串后按字典序排序，递归规范化值。
   - `list` / `tuple`：严格保持顺序，递归规范化每个元素。
3. **带命名空间与语义版本的哈希信封**：
   ```python
   envelope = {
       "schema_version": schema_version,  # e.g. "v1"
       "scope": scope,                    # "tool" | "task"
       "name": name,                      # tool_name or task_type
       "payload": _canonicalize(normalized_payload),
   }
   canonical_str = json.dumps(
       envelope,
       ensure_ascii=False,
       sort_keys=True,
       separators=(",", ":"),
       allow_nan=False,
   )
   digest = hashlib.sha256(canonical_str.encode("utf-8")).hexdigest()
   ```
   - 由此确保：**不同 `tool_name` / 不同 `schema_version` / 任意嵌套字段改动 / 列表重排**必然改变哈希，而**键顺序差异 / NFD vs NFC / 不同时区同一时刻 / 默认值省略**产出 100% 相同哈希。

---

## 三、P0-2：幂等不变量与并发唯一键冲突设计

### 3.1 统一幂等作用域与冲突矩阵

- **任务层**：作用域 `(tenant_id, idempotency_key)`，绑定 `request_hash = compute_canonical_hash("task", task_type, validated_create_payload, "v1")`。
- **工具层**：作用域 `(tenant_id, task_id, idempotency_key)`，绑定 `tool_name` 与 `payload_sha256 = compute_canonical_hash("tool", tool_name, clean_args, "v1")`（因为同一 `task_id` 唯一属于一个 `tenant_id`，且禁止同任务内跨工具复用同一 `idempotency_key`，等价覆盖 `(tenant_id, task_id, tool_name, idempotency_key)` 并在跨工具复用时明确报错）。

| 已存在记录的校验结果 | 行为 | HTTP / 异常语义 | 是否消耗 L4 审批 |
|---|---|---|---|
| `existing.tool_name != tool_name` | **拒绝** | `409 IDEMPOTENCY_KEY_CONFLICT` | **否** |
| `existing.payload_sha256 != actual_hash` | **拒绝** | `409 IDEMPOTENCY_KEY_CONFLICT` | **否** |
| 同工具同哈希且 `SUCCEEDED` | 返回已缓存结果 | `idempotent_replay=True` | **否** |
| 同工具同哈希且 `UNKNOWN_OUTCOME` | **禁止自动重试** | `409 UNKNOWN_SIDE_EFFECT_OUTCOME` | **否** |
| 同工具同哈希且 `STARTED` | **禁止当成功返回、禁止重复执行** | 有副作用：返 `409 TOOL_EXECUTION_IN_PROGRESS`（或已判定崩溃僵死则先升级 `UNKNOWN_OUTCOME` 后抛 `UnknownToolOutcomeError`） | **否** |
| 同工具同哈希且 `FAILED` | 按副作用分类处理 | 有副作用：返 `409 TOOL_PREVIOUSLY_FAILED`（须换新幂等键或人工确认）；无副作用只读工具：默认返 `409 TOOL_PREVIOUSLY_FAILED` 要求新幂等键以保持审计记录 1:1 不可变 | **否** |

### 3.2 并发唯一约束冲突精准处理（严禁吞掉普通异常）

```python
def _is_unique_constraint_violation(exc: IntegrityError, constraint_hint: str) -> bool:
    msg = str(getattr(exc, "orig", exc)).lower()
    # SQLite: "UNIQUE constraint failed: copilot_tool_calls.task_id, copilot_tool_calls.idempotency_key"
    # PostgreSQL: constraint_hint in msg or pgcode == "23505"
    return (
        "unique constraint failed" in msg
        or constraint_hint.lower() in msg
        or getattr(getattr(exc, "orig", None), "pgcode", None) == "23505"
    )
```

执行流程（以工具 `TX-Reserve` 为例）：
1. 在同一个 `AsyncSession` 内尝试快速查重 → 若命中则按 3.1 表处理。
2. 未命中则在同一事务内完成权限校验（含 L4 审批 CAS）并插入 `CopilotToolCall(execution_status="STARTED")`，执行 `await session.commit()`。
3. **仅捕获 `sqlalchemy.exc.IntegrityError`**：
   - 先 `await session.rollback()`（**保证任何同事务的 L4 审批消费被完整回滚，零误消耗！**）。
   - 检查 `_is_unique_constraint_violation(exc, "uq_copilot_tool_task_idem")`；**若不是目标唯一键冲突，立即原样 `raise`**（绝不吞外键错误、磁盘满、连接断开等异常！）。
   - 若确为并发抢占导致的目标唯一键冲突，开新只读 session 按 `(tenant_id, task_id, idempotency_key)` 重读胜出记录，再严格走 3.1 状态分支（若胜出者仍在 `STARTED` 且为非副作用只读或仍在执行中，返回明确 `409 TOOL_EXECUTION_IN_PROGRESS` 或等待结果，绝不泄漏 `IntegrityError` 500）。

---

## 四、P0-3：L4 审批消费与 Tool `STARTED` 原子事务边界

### 4.1 明确边界声明：DB 原子性 ≠ 外部副作用原子性

> **严格区分两类边界**：
> - **边界 A（DB 内部原子状态变更 — `TX-Reserve`）**：任务状态校验 + 幂等冲突检查 + 权限判定 + L4 审批 CAS 消费 + `CopilotToolCall(STARTED)` 占位写入，全部封装在**同一个 SQLAlchemy 事务**内，保证“要么全部提交，要么全部回滚”。
> - **边界 B（事务提交后的外部副作用执行）**：`spec.handler()` 在 `TX-Reserve` 提交**之后**、DB 事务**之外**运行。**数据库事务无法原子回滚已发出的外部 HTTP/文件/UE5 操作**；对于不具备外部幂等令牌的工具，系统不宣称 `exactly-once`，而是通过 `STARTED → UNKNOWN_OUTCOME` 阻断自动重试 + 人工对账机制实现 `at-most-once auto-dispatch`。

### 4.2 三阶段执行序列

```text
[阶段 1: TX-Reserve (单个 AsyncSession 原子事务)]
  1. 重新加载 CopilotTaskRun (WHERE id=:task_id AND tenant_id=:tenant_id) -> 校验允许执行状态
  2. 幂等查重 (WHERE tenant_id=:t AND task_id=:tid AND idempotency_key=:key) -> 冲突直接抛 409 (零消耗审批)
  3. 校验 per-task 调用配额
  4. PolicyEngine.authorize_in_session(session, ...):
       - 角色上限检查
       - L3 真实 Git 分支检查 (无 override 后门)
       - L4 审批核验 (存在/租户/任务/动作/未过期/状态APPROVED/未消费/规范化payload_hash一致)
       - L4 SQL CAS 消费:
           UPDATE copilot_approvals
           SET consumed_at = :now, version = version + 1
           WHERE id = :approval_id AND tenant_id = :tenant_id
             AND status = 'APPROVED' AND consumed_at IS NULL AND version = :expected_version
           (必须 rowcount == 1)
  5. INSERT INTO copilot_tool_calls (..., execution_status='STARTED', approval_id=:consumed_id)
  6. COMMIT  <-- 若此步之前任意失败或唯一键冲突，ROLLBACK：审批未消费、无 STARTED 残留、不调 handler！

[阶段 2: External Side Effect (无 DB 事务，防长事务锁库)]
  7. result = await asyncio.wait_for(spec.handler(clean_args, ctx), timeout=spec.timeout_sec)

[阶段 3: TX-Complete (独立短事务 + SQL CAS)]
  8. UPDATE copilot_tool_calls
     SET execution_status = :final_status,   -- SUCCEEDED | UNKNOWN_OUTCOME | FAILED
         duration_ms = :elapsed_ms,
         result_summary_json = :redacted_result,
         error_summary = :redacted_error
     WHERE id = :tool_call_id AND execution_status = 'STARTED'
  9. COMMIT
```

### 4.3 崩溃恢复与人工 Reconciliation 机制

- **启动/恢复期僵死 `STARTED` 升级**：提供 `CopilotToolRegistry.mark_stale_started_as_unknown(task_id, ...)`，当任务恢复或检测到进程重启遗留 `STARTED` 且 `has_side_effect=True` 的记录时，用 SQL CAS 将 `STARTED -> UNKNOWN_OUTCOME`（`error_summary="Process crashed after STARTED reservation; external outcome unknown"`），彻底阻断盲目重跑。
- **人工核验对账服务（`reconcile_unknown_outcome`）**：仅限 `Role.ADMIN` 调用，接收人工核验结论（`CONFIRMED_SUCCEEDED` 或 `CONFIRMED_NOT_EXECUTED`）与审计说明，通过 SQL CAS（`WHERE id=:id AND tenant_id=:t AND execution_status='UNKNOWN_OUTCOME'`）落盘结案记录并留痕；外部工具若具备外部幂等键，在 `arguments_summary_json` / `result_summary_json` 中透传记录 `external_idempotency_key`。

### 4.4 六大故障窗口（A–F）设计验证表

| 故障场景 | Approval 状态 | ToolCall 状态 | Task 状态 | Checkpoint 状态 | 恢复行为 | 是否可能重复副作用 | 是否需要人工核验 |
|---|---|---|---|---|---|---|---|
| **A. 审批尚未消费，进程崩溃** | `APPROVED` (`consumed_at=NULL`) | 无记录 | `WAITING_APPROVAL` 或僵死 `RUNNING` | 停在 `wait_approval` | 若在 `WAITING_APPROVAL` 可正常安全重发 `/resume`；若卡 `RUNNING` 须经超时/僵死检测回收 | **否** | 否 |
| **B. 审批已消费且 `STARTED` 已提交，工具尚未执行，进程崩溃** | `APPROVED` (`consumed_at!=NULL`) | 遗留 `STARTED` | 卡在 `RUNNING` | 停在 `wait_approval` | 禁止自动重跑；恢复检测将有副作用 `STARTED` 升级为 `UNKNOWN_OUTCOME`，任务转 `FAILED(UNKNOWN_SIDE_EFFECT_OUTCOME)` | **否**（禁自动重试） | **是**（人工确认外部未执行后对账） |
| **C. 工具已执行成功，但结果尚未写入 DB，进程崩溃** | `APPROVED` (`consumed_at!=NULL`) | 遗留 `STARTED` | 卡在 `RUNNING` | 停在 `wait_approval` | 与 B 同构（DB 无法区分 B/C）；升级为 `UNKNOWN_OUTCOME` 阻断自动重跑，绝不重复触发外部副作用 | **否**（防双写） | **是**（人工确认外部已成功后对账结案） |
| **D. 工具执行超时，但外部操作可能最终成功** | `APPROVED` (`consumed_at!=NULL`) | `UNKNOWN_OUTCOME` | `FAILED(UNKNOWN_SIDE_EFFECT_OUTCOME)` | 停在 `wait_approval` | 同幂等键重入立抛 `UnknownToolOutcomeError`，严格禁自动重试 | **否** | **是**（人工核验外部终态后对账） |
| **E. 工具成功结果已落盘，但客户端 HTTP 响应丢失** | `APPROVED` (`consumed_at!=NULL`) | `SUCCEEDED` | `SUCCEEDED` | 已至 `END` | 客户端重发同一 `POST /resume` → 识别 `SUCCEEDED` + 已消费审批匹配，返回 `200 idempotent_replay=true` | **否**（实测计数=1） | 否 |
| **F. 同一审批被两个并发请求同时消费** | 仅 1 个请求 CAS 写入 `consumed_at` | 仅 1 条 `STARTED→SUCCEEDED` | 仅 1 个请求抢占 `RUNNING→SUCCEEDED` | 仅推进一次 | 败者被 `Task CAS` 或 `Approval CAS` / 唯一键拦截返 `409`（若胜者已完成则可幂等重放） | **否** | 否 |

---

## 五、P0-4：任务状态机 SQL CAS 与 SQLite 能力边界

### 5.1 单一所有权与原子 SQL CAS 语句

所有对 `copilot_task_runs.status` 的更新收口到 `CopilotOrchestrator.transition_task_in_session(session, ...)`：

```sql
UPDATE copilot_task_runs
SET status = :new_status,
    status_history_json = :next_history_json,
    output_summary_json = :next_output_json,
    error_category = :next_error_category,
    error_summary = :next_error_summary,
    completed_at = :next_completed_at,
    version = version + 1
WHERE id = :task_id
  AND tenant_id = :tenant_id
  AND status = :expected_status
  AND version = :expected_version
```

- **强制断言**：`if result.rowcount != 1: await session.rollback(); raise TaskCASConflictError(...)`（HTTP `409 TASK_CAS_CONFLICT`）。
- **审批拒绝单事务联锁**：`orchestrator.reject_approval` 在一个事务内先 CAS `copilot_approvals (PENDING -> REJECTED)`，再 CAS `copilot_task_runs (WAITING_APPROVAL -> FAILED, error_category='APPROVAL_REJECTED')`；若此时任务已被并发取消或恢复，后者 `rowcount == 0` 触发整体回滚，确保绝不出现“审批 `REJECTED` 但任务 `SUCCEEDED`/`CANCELLED`”的分裂态。
- **任务取消单事务联锁**：`orchestrator.cancel_task` 在一个事务内先 CAS `copilot_task_runs (PENDING|RUNNING|WAITING_APPROVAL -> CANCELLED)`，再批量 SQL CAS `copilot_approvals (PENDING -> CANCELLED)`，一次提交。

### 5.2 SQLite 真实能力边界声明（不夸大、不造假）

| 部署模式 | SQL CAS + 唯一约束能保证什么 | 明确不能保证什么 |
|---|---|---|
| **单 FastAPI 进程 + 单事件循环 + SQLite**（当前开发与测试环境） | 协程并发下的任务状态不丢失更新、审批零双消费、工具零双占位、同键异参 `409` 拦截。 | 不可作为高并发写吞吐数据库（SQLite 写锁串行化）。 |
| **多线程 / 多 FastAPI Worker / 多实例共享 SQLite 文件** | SQL CAS 语义在 SQL 层仍防逻辑覆盖。 | **未验证且不推荐用于生产**：SQLite 文件锁在多进程高并发写下极易触发 `OperationalError: database is locked`；`asyncio.Lock` 仅进程内有效；LangGraph `AsyncSqliteSaver` 亦为单机文件检查点。多 Worker 生产部署必须迁移至 **PostgreSQL（含行级锁 + SQL CAS）+ `AsyncPostgresSaver`**。 |
