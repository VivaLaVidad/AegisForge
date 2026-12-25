# PHASE1_5_REGRESSION_TEST_PLAN — 分层回归、并发与崩溃恢复测试计划

> **测试铁律**：
> 1. 严禁通过放宽或删除断言让测试通过；
> 2. 并发测试必须检查**最终数据库记录状态**，而非只看 HTTP 状态码；
> 3. 崩溃/恢复测试必须在**独立临时数据库与临时子进程**中执行，严禁终止当前常驻 `:8080` (`PID 14984`)；
> 4. 未实际执行项一律标 `NOT_RUN`，仅 Mock 项一律标 `MOCK_ONLY`，绝不造假。

---

## 一、新增测试文件规划（与原有 188 项测试共存）

| 测试文件 | 测试层级 | 核心覆盖缺陷 |
|---|---|---|
| `tests/test_phase1_5_canonical_and_redaction.py` | Unit Tests | `P1-2`（固定哈希向量与边界）、`P1-3`（Request ID 校验）、`P1-4`/审计 `P1-5`（脱敏绕过与防误伤）、`P2-3`（Windows/UNC 路径穿越） |
| `tests/test_phase1_5_security_hardening.py` | API + Service Tests | `P0-1`（生产后门彻底拒绝 422 + Policy DI）、`P1-1`（跨用户/跨租户任务、Trace、审批隔离）、`P1-5`/审计 `P1-4`（终态 `pending_approval_id=None`）、`P1-6`（SQL 分页不漏数据）、`P2-1`/`P2-2` |
| `tests/test_phase1_5_transactions_and_concurrency.py` | Service + Concurrency Tests | `P0-2`（幂等冲突 409 + 10 协程唯一键并发）、`P0-3`（单事务审批消费+STARTED 占位 + 回滚不耗审批）、`P0-4`（SQL CAS + 7 项并发竞态 + DB 终态核验） |
| `tests/test_phase1_5_crash_and_recovery.py` | Crash / Recovery Tests | 6 类崩溃与故障恢复窗口（含隔离临时子进程崩溃/重启、僵死 `STARTED` 升级 `UNKNOWN_OUTCOME`、人工对账） |

---

## 二、分层测试清单

### 2.1 Unit Tests（纯逻辑确定性断言）
1. **Canonicalization & Payload Hash (`P1-2`)**：
   - 固定 SHA-256 黄金向量断言（跨运行/跨键序一致）；
   - Unicode NFD vs NFC 产出一致哈希；
   - 省略默认值 vs 显式传入默认值产出一致哈希；
   - `None` 可选字段 vs 字段缺失产出一致哈希；
   - `Decimal("1.50")` vs `Decimal("1.5")`、不同时区同一 UTC 时刻产出一致哈希；
   - `float("nan")` / `float("inf")` 抛出 `ValueError`；
   - 嵌套字段单值篡改、列表顺序互换、`tool_name` 变化、`schema_version` 变化必然产出不同哈希。
2. **State Transition (`P0-4`)**：全矩阵合法与非法状态转换、终态拒绝再迁移。
3. **Policy Decision (`P0-1`, `P2-3`)**：角色上限、L3 经由 DI 注入 `"main"`/`"master"`/`""` 拒绝、忽略 `policy_context["git_branch"]`；Windows 反斜杠 `..\secret` 与 UNC `\\host\share\a` 路径穿越拒绝。
4. **Trace Redaction (`P1-4`/审计 `P1-5`)**：`X-API-KEY`、`x_api_key`、`JWT`、`auth`、`pwd`、`Cookie`、`Set-Cookie`、`session_id`、`private_key`、PG 连接串 `postgresql://user:pass@host/db`、URL query `?api_key=abc&token=xyz`、异常消息含 `Bearer ...` / `sk-...` 全脱敏；普通字段 `author`、`card_name`、`proposed_note` 零误伤。
5. **Request ID Validation (`P1-3`)**：1–64 合法 ASCII 字符透传；0 字符、65 字符、161 字符、含 `\r\n`、含空格、含中文/控制字符一律生成新 `req_<16hex>`。

### 2.2 Service Tests（直接测 Service 层边界，防止绕过 API）
1. **Task Ownership (`P1-1`)**：直调 `orchestrator.get_task` / `cancel_task` / `resume_task`、`trace.export_task_trace`、`approvals.list_approvals`，验证跨用户越权在 Service 层即被阻断。
2. **Approval Consumption & Single-TX Reservation (`P0-3`)**：
   - 注入在 `CopilotToolCall` 插入前失败的模拟故障 → 断言事务回滚后 `approval.consumed_at IS NULL` 且 `copilot_tool_calls` 零新增；
   - 注入幂等键冲突 → 断言返 `409` 且 `approval.consumed_at IS NULL`。
3. **Idempotency (`P0-2`)**：同键同参返缓存、同键异工具返 `409`、同键异参返 `409`、命中 `STARTED` 返 `409`、命中 `FAILED` 返 `409`、命中 `UNKNOWN_OUTCOME` 抛 `UnknownToolOutcomeError`。
4. **SQL CAS (`P0-4`)**：人为递增 DB 中 `version` 后调用 `transition_task_in_session` → 断言抛 `TaskCASConflictError(409)` 且原行未被覆盖。
5. **UNKNOWN_OUTCOME & Reconciliation (`P0-3`)**：超时/中断落盘 `UNKNOWN_OUTCOME`、禁自动重跑；`ADMIN` 对账成功结案、非 `ADMIN` 对账返 `403`。

### 2.3 API Tests（公开 HTTP 契约与安全边界）
1. **无生产后门 (`P0-1`)**：
   - `POST /tasks` 传 `git_branch_override` / `simulate_sleep_sec` / `simulate_error` / `simulate_l4_failure` → 全返 `422`；
   - `POST /tasks/{id}/resume` 传 `execution_payload_override` → 返 `422`；
   - 确认所有错误响应 `message` 与 `details` 均经脱敏且附带合法 `X-Request-ID`。
2. **用户隔离与鉴权 (`P1-1`)**：覆盖 `VIEWER`/`QA_ENGINEER`/`LEAD_DESIGNER`/`ADMIN` + 跨租户访问矩阵。
3. **终态审批引用 (`P1-5`/审计 `P1-4`)**：`SUCCEEDED` / `FAILED` / `CANCELLED` / `TIMED_OUT` 均返回 `pending_approval_id: null`。
4. **SQL 分页与过滤 (`P1-6`)**：1 条旧 `PENDING` + 10 条新 `REJECTED`/`APPROVED`，请求 `?status=PENDING&limit=5&offset=0` 精确命中旧 `PENDING`；混合超期审批请求 `?status=EXPIRED` 与 `?status=PENDING` 互不串扰。
5. **多中断点与 `execution_mode` (`P2-1`)**：`readonly_status_check` 返回 `execution_mode="real_readonly"`；注册一个测试用双 `interrupt()` 工作流验证第一次 `resume` 后正确保持 `WAITING_APPROVAL` 而非误判 `SUCCEEDED`；已 `APPROVED` 后过期调 `/resume` 统一返 `409 APPROVAL_EXPIRED`。

### 2.4 Concurrency Tests（全部 7 项并发场景 + 最终 DB 状态核验）

| # | 并发场景 | 并发方式 | 必查最终 DB 状态断言 |
|---:|---|---|---|
| **C-1** | 10 协程并发消费同一 L4 审批（直调与经 `tools.invoke` 双测） | `asyncio.gather(*10)` | `consumed_at` 写入 1 次、仅 1 条 `copilot_tool_calls`、`mock_side_effect_counts == 1`、0 次 `IntegrityError` |
| **C-2** | 10 协程并发使用相同新 `idempotency_key` 调工具（L0 与 L4 均测） | `asyncio.gather(*10)` | DB 仅 1 条执行行；0 次未捕获 `IntegrityError`；其余协程安全收到缓存结果或 `409 TOOL_EXECUTION_IN_PROGRESS` |
| **C-3** | 并发同幂等键不同 Payload（工具层 + 任务层） | `asyncio.gather` | 至多 1 条记录入库；异参请求全部返 `409 IDEMPOTENCY_KEY_CONFLICT`，零静默重放 |
| **C-4** | 两个请求并发取消同一 `WAITING_APPROVAL` 任务 | `asyncio.gather(*2)` | 仅 1 个返 `200 CANCELLED`、另 1 个返 `409`；DB 中任务 `CANCELLED`、`version` 准确递增 1、审批 `CANCELLED` |
| **C-5** | `approve` 与 `reject` 并发竞争同一 `PENDING` 审批 | `asyncio.gather` | 严格互斥（1 个成功、1 个返 `409`）；若 `approve` 胜则任务为 `WAITING_APPROVAL`，若 `reject` 胜则任务为 `FAILED(APPROVAL_REJECTED)`，绝无分裂态 |
| **C-6** | `cancel` 与 `resume` 并发竞争同一 `WAITING_APPROVAL`（审批已 `APPROVED`）任务 | `asyncio.gather` | 严格互斥：若 `cancel` 胜则任务 `CANCELLED` 且副作用计数 `== 0`；若 `resume` 胜则任务 `SUCCEEDED`、副作用计数 `== 1` 且 `cancel` 返 `409` |
| **C-7** | 同一 `CopilotTaskRun` 的 5 协程并发非法/合法状态转换 | `asyncio.gather(*5)` | 仅 1 次 SQL CAS 成功，DB `version` 恰好 `+1`，其余全部抛 `TaskCASConflictError(409)` |

### 2.5 Crash / Recovery Tests（全部 6 类场景，严格使用隔离临时库与临时子进程）

1. **`STARTED` 后进程退出**：模拟 `TX-Reserve` 提交 `STARTED` 后进程中止（未调用 handler）→ 重建实例执行恢复扫描 → `STARTED` 升级为 `UNKNOWN_OUTCOME`，重入被阻断且副作用计数为 `0`。
2. **审批消费后进程退出（验证原子性）**：验证不存在“审批 `consumed_at != NULL` 但 `copilot_tool_calls` 无行”的分裂态（TX-Reserve 保证同提交同回滚）。
3. **外部工具执行后结果未落盘崩溃**：模拟 handler 已递增临时文件/计数器后进程退出（DB 停在 `STARTED`）→ 重启后重入触发 `UNKNOWN_OUTCOME` 阻断，外部计数器保持 `1` 绝不重复执行。
4. **Checkpoint 与业务 DB 状态不一致**：业务 DB 已 `CANCELLED` 或审批 `REJECTED`，旧 SQLite Checkpoint 仍停在 `wait_approval` → 恢复请求以业务 DB 为权威返回 `409`。
5. **终态任务恢复旧 Checkpoint**：业务 DB 为 `SUCCEEDED` / `FAILED` / `CANCELLED` / `TIMED_OUT`，调用恢复不重跑节点；仅同已消费审批的 `SUCCEEDED` 幂等返回 `200 idempotent_replay=true`。
6. **隔离临时子进程真重启验证**：在 `tmp_path` 启动一次性 Python 子进程（不触碰 `:8080`）跑通创建暂停 → `SIGTERM`/退出子进程 → 拉起新子进程完成审批与恢复 → 校验 SQLite 双库记录、前置步骤零重跑、副作用计数 `== 1`。

---

## 三、独立审计 12 项对抗性验证永久回归映射表

| 原审计 ID | 场景 | 固化测试位置 | Phase 1.5 目标结论 |
|---|---|---|---|
| **ADV-1** | 10 协程并发消费同一 L4 审批 | `test_phase1_5_transactions_and_concurrency.py` | `PASS`（1 消费 / 9 拒绝） |
| **ADV-2** | 10 协程并发同新幂等键调工具 | `test_phase1_5_transactions_and_concurrency.py` | `PASS`（0 `IntegrityError`） |
| **ADV-3 / 3b** | 工具层与任务层同幂等键不同 Payload | `test_phase1_5_transactions_and_concurrency.py` | `PASS`（均返 `409`） |
| **ADV-4** | 审批后篡改载荷（含嵌套与默认值边界） | `test_phase1_5_security_hardening.py` | `PASS`（`APPROVAL_PAYLOAD_MISMATCH`） |
| **ADV-5** | 任务取消后恢复旧 Checkpoint | `test_phase1_5_crash_and_recovery.py` | `PASS`（`409 INVALID_STATE_TRANSITION`） |
| **ADV-6** | 已消费审批重放 `/resume` | `test_phase1_5_crash_and_recovery.py` | `PASS`（`idempotent_replay=true`, count=1） |
| **ADV-7** | `PENDING` 与 `APPROVED` 过期后恢复语义一致 | `test_phase1_5_security_hardening.py` | `PASS`（均返 `409 APPROVAL_EXPIRED`） |
| **ADV-8** | 两不同任务共享相同工具参数 | `test_phase1_5_transactions_and_concurrency.py` | `PASS`（互不串扰） |
| **ADV-9** | 同租户跨用户越权读取与取消 | `test_phase1_5_security_hardening.py` | `PASS`（`qa` 取消 `designer` 返 `403`） |
| **ADV-10** | 绕过 API 直调受保护工具 | `test_phase1_5_security_hardening.py` | `PASS`（`PolicyDeniedError` 且留痕） |
| **ADV-11** | 脱敏别名绕过 + 161 字符超长 `X-Request-ID` | `test_phase1_5_canonical_and_redaction.py` | `PASS`（零泄漏 + ID ≤64 合规） |
| **ADV-12** | 工具执行成功但 DB 落盘前崩溃窗口 | `test_phase1_5_crash_and_recovery.py` | `PASS`（升级 `UNKNOWN_OUTCOME` 禁重试） |
| **ADV-13** | 终态任务 `pending_approval_id` 准确性 | `test_phase1_5_security_hardening.py` | `PASS`（终态恒为 `None`） |

---

## 四、测试通过与诚实标注门槛

- 原有 180 项非 Phase 1 测试：**100% PASS，零断言修改**。
- 原有 8 项 Phase 1 测试：**100% PASS**（仅移除后门依赖与修正假 `tenant_id`，不放宽任何断言，详见 `PHASE1_5_CHANGE_IMPACT.md`）。
- Phase 1.5 新增全部回归、并发与崩溃恢复测试：**100% PASS**。
- 明确标注：`UE 5.9 PIE` 维持 **`NOT_RUN`**；所有模拟写工具维持 **`MOCK_ONLY`**；多 Worker SQLite 并发维持 **`NOT_SUPPORTED / KNOWN_LIMITATION`**；除非经用户批准重启 `:8080`，否则 Live `:8080` 兼容继续标注 **`NOT_VERIFIED`**（改以独立临时端口实机子进程验证补充证据）。
