# PHASE1_RELIABILITY_AUDIT — 状态机、事务、并发、幂等与故障恢复审计

> **可靠性定性**：当前实现可支撑**单进程本地 SQLite 开发验证**；但因缺失 SQL CAS、幂等键未校验 payload/状态、以及 L4 审批消费与 `STARTED` 落库分裂两事务，**尚不具备多 Worker 或强崩溃一致性的生产可靠性**。

---

## 一、并发模型全景评估（绝不把单进程锁当分布式锁）

| 并发场景 | 当前实现机制 | 实测 / 静态评估结论 | 缺陷编号 |
|---|---|---|---|
| **单进程协程并发：审批消费** | `WeakKeyDictionary[AbstractEventLoop, asyncio.Lock]` + SQLite `UPDATE ... WHERE consumed_at IS NULL AND version = :v` | **ADV-1 实测 PASS**（10 协程并发仅 1 次成功、9 次拒绝） | — |
| **单进程协程并发：同新幂等键调工具** | `tools.py:343-458` 无锁且未捕获 `IntegrityError` | **ADV-2 实测 FAIL**（5 协程并发：1 次成功，**4 次抛出未捕获 `IntegrityError`**！） | **P0-2** |
| **单进程协程并发：`reject` vs `resume`/`cancel`** | `approvals.py` 与 `orchestrator.py` 各自持有独立 `_loop_locks`，且 `_transition_task` 无 SQL CAS | **竞态漏洞**：两路径同时修改同一 `CopilotTaskRun` 可发生丢失更新或状态覆盖 | **P0-4** |
| **多线程并发** | 跨事件循环时不共享同一 `asyncio.Lock`，`_transition_task` 又无 SQL `WHERE version = :v` | **不安全**（`NOT_RUN` 实测，代码静态判定存在丢失更新） | **P0-4** |
| **多 FastAPI Worker / 双实例共享 DB** | `asyncio.Lock` 仅进程内有效；SQLite 单写锁易 `database is locked` 且 `_transition_task` 无 SQL CAS | **不安全**（`NOT_RUN` 实测；明确声明当前仅支持单进程） | **P0-4** |
| **同幂等键不同 Payload** | `tools.py:345` 与 `orchestrator.py:498` 均未比对 `payload_sha256` / `task_type` | **ADV-3 & ADV-3b 实测 FAIL**（均静默返回旧缓存结果，而非 409 冲突） | **P0-2** |
| **两不同任务共享相同工具参数** | 工具幂等键作用域 `(task_id, idempotency_key)` 独立隔离 | **安全**（不同任务互不串扰） | — |
| **已成功任务重复 `resume`** | `orchestrator.py:697-706` 校验 `consumed_at is not None` 幂等返回 | **PASS**（`side_effect_execution_count == 1`） | — |

---

## 二、6 大故障窗口（A–F）逐项推演分析

| 故障场景 | 故障发生点 | 业务 DB 状态 | Checkpoint 状态 | 当前恢复行为 | 是否可能重复副作用 | 正确工程处理方式 |
|---|---|---|---|---|---|---|
| **A. 工具尚未执行，进程崩溃** | 场景 A1：L4 `verify_and_consume_for_l4` 提交 `consumed_at` 后、TX2 插入 `STARTED` 前崩溃 | **审批已消费，但 `copilot_tool_calls` 零记录**，任务卡在 `RUNNING` | 停在 `step_wait_approval` | 无法自动恢复；重调审批提示 `ALREADY_CONSUMED` | 否（但造成死锁孤儿单） | **合并 L4 消费审批与插入 `STARTED` 到同一 DB 事务**（修复 `P0-3`） |
| **B. 工具已执行副作用，但成功结果未写入 DB，进程崩溃** | `spec.handler()` 返回后、TX3 提交 `SUCCEEDED` 前 `kill -9` | 工具记录永久停留在 **`STARTED`**，任务卡在 `RUNNING` | 未推进至下一步 | `tools.py:348` **漏处理 `STARTED`** -> 重试直接消耗新状态并撞唯一约束抛 **`IntegrityError` (500)** | 若绕过幂等键则可能重复 | `tools.invoke` 命中遗留 `STARTED` 的有副作用记录必须升级为 `UNKNOWN_OUTCOME` 并禁自动重试；加僵死 `RUNNING` 回收器 |
| **C. 工具执行成功且 DB 已提交 `SUCCEEDED`，但 HTTP 响应丢失** | `POST /resume` 写完 DB 返回前网络断开 | `TaskRun=SUCCEEDED`, `ToolCall=SUCCEEDED`, `Approval.consumed_at!=null` | 已推进至 `END` | 客户端重发同一 `POST /resume` -> `orchestrator.py:697` 识别幂等重放，返回 `200 idempotent_replay=true` | **否**（实测 `side_effect_execution_count=1`） | 现状正确；需补充比对请求 `approval_id` 与工具结果哈希 |
| **D. 工具执行超时，但外部系统最终成功** | `asyncio.wait_for` 超时触发 | 有副作用工具落盘 **`UNKNOWN_OUTCOME`**，任务落盘 `FAILED(UNKNOWN_SIDE_EFFECT_OUTCOME)` | 停在当前节点 | 实测再次调用同幂等键立即抛 `UnknownToolOutcomeError`，**禁止自动重试** | **否**（禁重试有效） | 现状已止损，但**缺少人工 Reconciliation 接口**（允许核验外部已成功后手动将 `UNKNOWN_OUTCOME` 对账标为 `SUCCEEDED`） |
| **E. 同一工具请求并发到达两次** | 两个协程同时进入 `tools.invoke` | 两者均未查到已有行，同时尝试插入 `(task_id, idempotency_key)` | — | **ADV-2 实测**：1 个成功，其余抛未捕获 **`IntegrityError`**（若为 L4 则提前误耗审批！） | 仅 1 个写库，但调用方收到 500 崩溃 | 在 `tools.invoke` 内先以唯一键插入 `STARTED`（捕获 `IntegrityError` 后回查并按状态处理），且在占坑成功后再消费审批 |
| **F. 相同幂等键配不同参数** | 客户端误复用旧 `idempotency_key` 发送新参数 | 已有 `SUCCEEDED` 记录，其 `payload_sha256` 与新参数不同 | — | **ADV-3 / ADV-3b 实测 FAIL**：静默返回旧结果（HTTP 200） | 否，但造成静默数据错乱 | 校验 `existing.tool_name == tool_name and existing.payload_sha256 == actual_hash`，不符立即返回 `409 IDEMPOTENCY_KEY_CONFLICT` |

---

## 三、`UNKNOWN_OUTCOME` 专项审计
- **已实现且验证**：`CopilotToolCall` 独立枚举 `UNKNOWN_OUTCOME`；有副作用工具超时或抛 `UnknownSideEffectError` 时准确落盘，任务转 `FAILED(UNKNOWN_SIDE_EFFECT_OUTCOME)`，同幂等键重入被 `UnknownToolOutcomeError` 阻断。
- **尚未实现（`DESIGNED_NOT_IMPLEMENTED`）**：
  1. 缺少 **Reconciliation 人工对账接口**（运维/开发核实外部系统实际成功或未发生后，将 `UNKNOWN_OUTCOME` 人工结案的受控 API）；
  2. 缺少面向外部真实系统的**工具级幂等令牌透传**（当前 L4 为 `MOCK_ONLY` 内存计数）；
  3. 缺少进程重启后扫描滞留 `STARTED` 记录并自动标记 `UNKNOWN_OUTCOME` 的启动恢复钩子。
