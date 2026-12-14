# PHASE1_5_TEST_REPORT — Phase 1.5 分层测试、并发与崩溃恢复实测报告

> **执行命令**：`cd D:\Workspace\AegisForge; python -m pytest tests/ -v`  
> **执行日期**：2026-12-14  
> **退出码**：`0`  
> **结果**：**`205 passed in 91.37s (0:01:31)`**（0 failed, 0 skipped, 0 xfailed）  
> **对应 Commit**：`c556459`（基于 `bfd1b38`）

---

## 一、测试分层覆盖总表

| 测试分层 | 测试文件 | 用例数 | 执行结果 | 验证对象与关键断言 |
|---|---|---:|---|---|
| **原有非 Phase 1 回归** | `tests/test_*.py`（15 个既有文件） | 180 | **`PASS`** | 旧 38 API、共享战斗核 `liaozhai_combat_kernel`、AIGC、Hybrid RAG、旧 `config_gen_graph` 零退化（零改断言） |
| **既有 Phase 1 基线** | `test_phase1_copilot_{lifecycle,policy_and_approval,persistence_and_trace}.py` | 8 | **`PASS`** | 仅迁移后门调用为 DI/monkeypatch、修正 2 处假 `tenant_id` 与收紧跨用户读为 403，未放宽任何断言 |
| **Phase 1.5 Unit** | `tests/test_phase1_5_canonical_and_redaction.py` | 5 | **`PASS`** | `P1-2` 黄金 SHA-256 向量/NFC/Decimal/datetime/NaN 拒绝、`P1-3` Request ID、`P1-4` 脱敏与零误伤、`P2-3` Windows/UNC 路径穿越 |
| **Phase 1.5 API & Security** | `tests/test_phase1_5_security_hardening.py` | 5 | **`PASS`** | `P0-1` 后门全拒 422 + Policy DI、`P1-1` 跨用户/Service 层隔离、`P1-5` 终态 `pending_approval_id=None`、`P1-6` SQL 分页、`P2-1` 多中断点与过期 409 |
| **Phase 1.5 事务与并发** | `tests/test_phase1_5_transactions_and_concurrency.py` | 4 | **`PASS`** | 全部 **7 项并发竞态（C-1..C-7）**（逐项查 DB 最终行与版本）、`P0-2` 同键异参 409 不耗审批、`P0-3` TX-Reserve 回滚原子性 |
| **Phase 1.5 崩溃恢复与迁移** | `tests/test_phase1_5_crash_and_recovery.py` | 3 | **`PASS`** | 故障 B/C（`STARTED` 崩溃升级 `UNKNOWN_OUTCOME` + ADMIN 对账）、独立双 OS 子进程真重启（`steps=6`, 副作用计数 `=1`）、迁移脚本 `--dry-run`/执行/幂等重跑 |

---

## 二、14 项独立对抗验证（ADV-1..ADV-13 + ADV-3b）复测状态

| 编号 | 对抗场景 | Phase 1 审计结果 | Phase 1.5 复测结果 | 固化测试函数 |
|---|---|---|---|---|
| **ADV-1** | 10 协程并发消费同一 L4 审批 | PASS | **`PASS`** | `test_c1_c2_adv1_adv2_concurrent_l4_approval_and_tool_idempotency` |
| **ADV-2** | 10 协程并发相同新幂等键调工具 | FAIL (`4× IntegrityError`) | **`PASS`**（0 `IntegrityError`, DB 仅 1 行） | `test_c1_c2_adv1_adv2_concurrent_l4_approval_and_tool_idempotency` |
| **ADV-3** | 工具层同幂等键不同 Payload/工具 | FAIL（静默重放） | **`PASS`**（`409 IDEMPOTENCY_KEY_CONFLICT`, 零耗审批） | `test_c3_adv3_adv3b_adv8_idempotency_conflict_and_task_isolation` |
| **ADV-3b** | 任务层同幂等键不同 `input_payload` | FAIL（静默重放） | **`PASS`**（`409 IDEMPOTENCY_KEY_CONFLICT`） | `test_c3_adv3_adv3b_adv8_idempotency_conflict_and_task_isolation` |
| **ADV-4** | 审批后篡改单个布尔字段 (`dry_run_only`) | PASS | **`PASS`**（`APPROVAL_PAYLOAD_MISMATCH` + 审计落盘） | `test_p1_1_ownership_and_cross_user_isolation_adv9_adv4_adv10` |
| **ADV-5** | 任务取消后用旧 Checkpoint 恢复 | PASS | **`PASS`**（`409 INVALID_STATE_TRANSITION`） | `test_lifecycle_failure_timeout_and_cancel_blocks_resume` |
| **ADV-6** | 已消费审批重放 `/resume` | PASS | **`PASS`**（`200 idempotent_replay=True`, count=1） | `test_isolated_real_subprocess_restart_recovery_zero_duplicate_steps` |
| **ADV-7** | `PENDING` 与 `APPROVED` 过期后恢复语义统一 | PARTIAL | **`PASS`**（均统一返 `409 APPROVAL_EXPIRED`） | `test_p2_1_approved_expiry_409_and_multi_interrupt_workflow` |
| **ADV-8** | 两不同任务共享相同工具参数与键 | PASS | **`PASS`**（任务间完全隔离） | `test_c3_adv3_adv3b_adv8_idempotency_conflict_and_task_isolation` |
| **ADV-9** | 同租户 `qa_demo` 跨用户取消/读 `designer_demo` 任务 | FAIL（HTTP 200 取消成功） | **`PASS`**（均返 `403`, 任务保持 `WAITING_APPROVAL`） | `test_p1_1_ownership_and_cross_user_isolation_adv9_adv4_adv10` |
| **ADV-10** | 绕过 API 直调受保护 L3 工具 | PASS | **`PASS`**（`INSUFFICIENT_ROLE_PERMISSION` + 审计） | `test_p1_1_ownership_and_cross_user_isolation_adv9_adv4_adv10` |
| **ADV-11** | 161 字符 `X-Request-ID` + `X-API-KEY`/`JWT`/`auth`/`pwd` 脱敏 | FAIL（全泄漏 + 161 字符回显） | **`PASS`**（ID ≤64 替换 + 全部敏感值 0 泄漏） | `test_p1_3_request_id_validation_adv11`, `test_p1_4_*`, `test_p1_3_p1_4_p1_5_*` |
| **ADV-12** | 副作用执行后、落盘前崩溃窗口 | NOT_RUN / 静态 FAIL | **`PASS`**（`STARTED -> UNKNOWN_OUTCOME`, 禁重跑, 外部计数=1, ADMIN 可对账） | `test_fault_b_c_adv12_started_crash_upgrade_to_unknown_outcome_and_admin_reconciliation` |
| **ADV-13** | 终态任务响应 `pending_approval_id` 准确性 | FAIL（仍返旧审批 ID） | **`PASS`**（终态恒返 `None`） | `test_p1_3_p1_4_p1_5_end_to_end_request_id_redaction_and_terminal_pending_approval` |

---

## 三、并发测试实测战果（含意外捕获的真实 Bug）

在首次全量执行 `test_c4_c5_c6_c7_task_cas_and_approval_races_with_db_invariants` 时，**C-5（`approve` vs `reject_approval` 并发竞争）** 真实触发了 `approvals.py:approve` 中的隐蔽异步 Bug：`res.rowcount != 1` 执行 `await session.rollback()` 导致 ORM 对象 `rec` 过期，随后异常构造器访问 `rec.task_id` 引发 async SQLAlchemy `MissingGreenlet` 500 崩溃。已在 Commit `bfd1b38` 同步修复 `approvals.py` 与 `tools.py`（回滚前缓存标量 `rec_task_id` / `row_task_id`），修复后全量 **205/205 PASS**。

---

## 四、未运行与局限项诚实标注

| 项目 | 状态 | 说明 |
|---|---|---|
| 真实操作系统 `kill -9` 在内核写入瞬间中断磁盘 | **`NOT_RUN`** | 本阶段用 `BaseException` 绕过 `TX-Complete` 模拟执行后落盘前崩溃 + 用独立双 OS 子进程验证重启恢复，**不冒充内核级 `kill -9` 断电灾备** |
| PostgreSQL 多 FastAPI Worker 并发压测 | **`NOT_RUN`** | 当前仅在单进程 SQLite 上实证，SQLite 不具备生产级多 Worker 写并发能力 |
| UE 5.9 PIE 端到端实机测试 | **`NOT_RUN`** | 编辑器未在本阶段启动，且受保护路径 `DIFF=0` |
| Live `:8080` (`PID 14984`) 路由联合验证 | **`NOT_VERIFIED`** | 按用户要求未终止/重启 `PID 14984` |
| 真实外部副作用 / 真实 LLM 决策 | **`MOCK_ONLY`** | 写工具与提案提供方仍为内存/确定性 Stub |
