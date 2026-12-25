# STAGE_C_TEST_VALIDITY_AUDIT — 测试真实性、覆盖深度与边界独立审查

> **独立复核命令**：`python -m pytest tests/ --collect-only -q` → 实测 **`205 tests collected in 5.25s`**（与 Stage B 报告 `205 passed in 91.37s`, exit code `0` 数量完全一致，0 skipped，0 xfailed）。

---

## 一、测试真实性逐项核查

| 审查维度 | 实测检查依据 | 审计结论 |
|---|---|---|
| **是否存在隐式 skip 或放宽断言？** | 逐文件核查 4 个新测试文件与 3 个既有 Phase 1 测试文件：`@pytest.mark.skip` / `pytest.skip` 出现 **0 次**；既有 Phase 1 测试的 7 处改动仅是把后门入参替换为测试侧 DI/monkeypatch、修正 2 处错误 `tenant_id` 以及将跨用户读从 `200` **收紧**为 `403` | **PASS（无放宽、无偷跳）** |
| **并发测试是否真正核查 DB 终态？** | 逐行审查 `test_phase1_5_transactions_and_concurrency.py`：C-1/C-2 均开启独立 `session_factory()` 查询 `func.count(CopilotToolCall.id) == 1`、`execution_status == "SUCCEEDED"`、`ap_final.consumed_at is not None` 及 `mock_side_effect_counts == 1`；C-3 核查 `ap_after.consumed_at is None`；C-4/C-5/C-6/C-7 均查询 `CopilotTaskRun.status`、`version == v0 + 1`、`CopilotApprovalRecord.status` 与副作用计数 | **PASS（真实核验 DB 终态，且 C-5 真实抓出了 `MissingGreenlet` 生产 Bug）** |
| **是否过度 Mock 导致核心事务逻辑未执行？** | 全部 17 项 Phase 1.5 测试均使用真实 FastAPI `create_app()`、真实 Async SQLAlchemy + `aiosqlite` 物理文件库、真实 LangGraph `StateGraph` + `AsyncSqliteSaver` 与真实 JWT 鉴权链路；仅业务工具动作本身与提案提供方属 `MOCK_ONLY` | **PASS（治理与事务逻辑 100% 真跑；外部副作用标 `MOCK_ONLY`）** |
| **是否存在运行顺序依赖或污染正式库/游戏文件？** | 全部测试通过 `pytest` `tmp_path` 创建隔离 SQLite 文件与临时目录；`data/aegisforge_dev.db` 修改时间保持 `2026/12/13 15:27:56` 未变；受保护游戏路径 `DIFF = 0` | **PASS（完全隔离）** |
| **14 项 ADV 探针核实** | 确认 `ADV-1`, `ADV-2`, `ADV-3`, `ADV-3b`, `ADV-4`, `ADV-5`, `ADV-6`, `ADV-7`, `ADV-8`, `ADV-9`, `ADV-10`, `ADV-11`, `ADV-12`, `ADV-13` 共 **14 项**均已固化为永久回归断言 | **PASS** |
| **子进程重启测试真实性** | `test_isolated_real_subprocess_restart_recovery_zero_duplicate_steps` 真实使用 `subprocess.run([sys.executable, ...])` 启动 2 个独立 OS 进程共享 `tmp_path` 双 SQLite 文件，验证 `steps=6`、`tool_calls=5`、`side_effect_count=1` | **PASS（真双进程重启；仍不等同断电级 `kill -9`）** |
| **迁移脚本测试真实性** | `test_repeatable_sqlite_migration_script_on_legacy_pre_phase1_5_db` 真实建旧表（无 `request_hash`）并写入旧行，依次实测 `--dry-run`、首次迁移、二次幂等重跑与存量行保留 | **PASS（SQLite 隔离库；PG 实库 `NOT_RUN`）** |

---

## 二、测试局限诚实边界

1. **Fault C / ADV-12**：使用测试替身抛 `BaseException` 绕过 `TX-Complete` 模拟执行后落盘前崩溃，验证了 `STARTED` 滞留、`ToolExecutionInProgressError`、升级 `UNKNOWN_OUTCOME` 与 ADMIN 对账；但**不构成**操作系统内核级 `SIGKILL`/`kill -9` 磁盘掉电验证（标注为逻辑崩溃窗口模拟 `PASS`，内核断电压测 `NOT_RUN`）。
2. **多 Worker 并发**：所有 7 项并发测试均基于单事件循环 `asyncio.gather` + SQLite；多 FastAPI Worker 与 PostgreSQL 行锁并发仍为 **`NOT_RUN`**。
3. **测试工具副作用**：所有写工具仍为 **`MOCK_ONLY`**。
