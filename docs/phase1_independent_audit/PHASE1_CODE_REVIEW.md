# PHASE1_CODE_REVIEW — 核心架构与 LangGraph 实现深度代码审查

> 审查范围：`apps/forge_backend/copilot/{orchestrator,state_machine,provider,trace,tools,approvals,policy}.py`、`api/copilot_routes.py`、`main.py`。

---

## 一、架构职责解耦审查

| 模块 | 行数 | 职责评估 | 真实问题（精确行号） |
|---|---:|---|---|
| `state_machine.py` | 245 | **良好**：7 态任务 / 5 态审批 / 5 态工具枚举、合法转换表、统一异常层级清晰无循环依赖。 | 无明显结构性问题。 |
| `provider.py` | 49 | **偏薄（接口成立但高度特化）**：定义了 `ProposalProvider` 抽象类与 `DeterministicStubProvider`。 | `draft_change_proposal(target_card_id, proposed_note, project_snapshot)` 签名**硬绑定了演示场景字段**，Phase 2 接入通用结构化输出/工具调用时需重构接口签名；当前属 `MOCK_ONLY`。 |
| `trace.py` | 252 | **基本解耦**：负责步骤记录、哈希计算、脱敏与 JSON 导出。 | 脱敏词表与正则存在绕过（`P1-5`）；`export_task_trace`（L154）查询 `CopilotToolCall` 未附带 `tenant_id` 过滤（依赖 `task_id` 关联）。 |
| `approvals.py` | 444 | **存在越界耦合**：主体职责独立可单测，但 `reject()`（L296–314）直接绕过 `CopilotOrchestrator` 读写 `CopilotTaskRun`。 | 造成与 `Orchestrator` 锁分离的双写竞态（`P0-4`）；`list_approvals` 存在 SQL 先分页再内存过滤 Bug（`P1-6`）。 |
| `tools.py` | 512 | **总体清晰，但业务工具与基础设施混在一个文件**：`CopilotToolRegistry` 框架与 6 个内置演示/游戏路径工具同处 `_register_builtin_tools`（L116–260）。 | 幂等键未校验 payload/tool 且漏处理 `STARTED`/`FAILED`（`P0-2`）；审批消费与 `STARTED` 落库不在同一事务（`P0-3`）；无全局单例污染（均在 `create_app()` 内实例化）。 |
| `orchestrator.py` | 827 | **核心编排与 3 个具体工作流写在同一 827 行类中**：虽提供 `register_workflow(task_type, builder)` 扩展口，但 3 个内置图方法占近 300 行且暴露了测试后门参数。 | `git_branch_override` / `simulate_*` 侵入生产工作流（`P0-1`）；`_transition_task` 缺少 SQL CAS（`P0-4`）；硬编码 `execution_mode="mock"`（`P2-1`）；`resume_task` 未检查多中断点（`P2-1`）；`get_pending_approval_id` 漏滤状态（`P1-4`）。 |

### 关键架构拷问：能否不重写核心底座接入 Game Design / QA / AIGC？
- **结论**：**主干可以复用，但需先做局部解耦（Phase 1.5）**。
- **结构性限制（3 项）**：
  1. `CopilotOrchestrator.resume_task`（L788–795）假设每个工作流**最多只有 1 个 `interrupt()` 审批节点**——若 Game Design 或 AIGC 流水线出现“提案审批 → 资产审批”双中断点，第二次 `interrupt()` 会被错误标为 `SUCCEEDED`（必须改为像 `create_and_start_task` 一样检查 `if "__interrupt__" in result:`）。
  2. `CopilotWorkflowState` 为演示流特化 `TypedDict`，新工作流若用独立 State 结构需泛化或允许每个工作流自定义 `StateGraph` schema。
  3. `execution_mode="mock"` 硬编码在 `orchestrator.py:516, 551`，未来真实工作流应由工作流定义动态声明 `execution_mode`（`mock` / `deterministic` / `llm_assisted`）。

---

## 二、LangGraph 使用正确性深度审计（结合源码逐项回答 6 大核心问题）

1. **LangGraph Checkpoint 存的是什么数据？**
   - 在 `orchestrator.py:559` 与 `779` 中，`AsyncSqliteSaver.from_conn_string(self.checkpoint_db_path)` 将 `CopilotWorkflowState` 的每步快照（`checkpoints` 表，实测 9 条）和通道写入日志（`writes` 表，实测 25 条）落盘至独立 SQLite 文件，包含节点游标、`interrupt()` 暂停点载荷、前序步骤生成的 `project_snapshot`/`proposal`/`approval_id`。
2. **业务数据库与 Checkpoint 为什么不能互相替代？**
   - Checkpoint 是框架内部二进制序列化执行游标，**无法做 SQL 索引查询、CAS 并发审批、按状态分页筛选、过期批量扫描或防篡改审计对账**；业务 DB（4 张 `copilot_*` 表）则是对外查询、权限仲裁、审批生命周期与 Trace 导出的唯一权威真相，但无法替代 LangGraph 恢复图执行上下文。
3. **重启后如何确定从哪里恢复？**
   - 每个任务创建时生成唯一 `checkpoint_reference = f"copilot-{task_id}"`（`orchestrator.py:510`），作用域严格绑定单个 `task_id`（不会跨用户/跨任务误复用）。重启后 `resume_task` 从业务 DB 查出 `task.checkpoint_reference`，通过 `compiled.ainvoke(Command(resume=resume_payload), config={"configurable": {"thread_id": task.checkpoint_reference}})` 从 `step_wait_approval` 的 `interrupt()` 处续跑。
4. **如何避免恢复时重复执行副作用？**
   - **做得好之处**：把 `step_prepare_approval`（建审批单）与 `step_wait_approval`（纯 `interrupt()`）拆为两个相邻节点（`orchestrator.py:296-339`），使 `interrupt()` 恢复重跑当前节点时零副作用、前 4 步零重跑；后续执行节点调用工具时使用确定性 `idempotency_key = f"{task_id}:step5:apply_governed_change"`。
   - **真实缺陷**：由于 `P0-2`（`tools.py` 漏校验 `payload_sha256` 与漏处理 `STARTED`/`FAILED`）和 `P0-3`（L4 审批消费与 `STARTED` 落盘跨两事务），在**并发重入或崩溃窗口**下仍可能触发 `IntegrityError` 或审批误消费。
5. **如果业务 DB 与 Checkpoint 状态冲突，系统最终相信谁？**
   - **相信业务 DB**。`resume_task`（L697–760）在打开 `AsyncSqliteSaver` 之前先检查 `CopilotTaskRun.status` 与 `CopilotApprovalRecord.status`，因此已取消、已拒绝或已过期的任务无法用旧 Checkpoint 强行恢复。
   - **残留隐患**：若 `resume_task` 刚把任务置为 `RUNNING` 后进程被 `kill -9`，业务 DB 会永久停在 `RUNNING`（而 Checkpoint 停在原中断点），当前缺少超时回收/僵死 `RUNNING` 任务扫描器。
6. **未来换成 PostgreSQL / Redis Checkpointer 需要改哪些边界？**
   - 仅需在 `CopilotOrchestrator.__init__` 注入抽象 `checkpointer_factory` 替代硬编码的 `AsyncSqliteSaver.from_conn_string(self.checkpoint_db_path)`（L559, L779），同时将 `orchestrator.py`/`approvals.py` 的单进程 `asyncio.Lock` 升级为数据库行锁/SQL CAS（解决 `P0-4`）。
