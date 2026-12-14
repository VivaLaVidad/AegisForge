# PHASE1_5_MIGRATION_REPORT — Phase 1.5 数据库变更与可重复迁移验证报告

> **迁移脚本**：`scripts/migrate_phase1_5_copilot.py`（Commit `a854380`）  
> **生产/开发主库状态**：`D:\Workspace\AegisForge\data\aegisforge_dev.db`（最后修改 `2026/12/13 15:27:56`）**严格未修改、未清理、未隐式迁移**。

---

## 一、Schema 变更精确清单

| 表名 | 变更内容 | 约束与空值策略 | 必要性说明 |
|---|---|---|---|
| `copilot_task_runs` | 新增列 `request_hash VARCHAR(64)` | `nullable=True` | `input_summary_json` 已脱敏，无法在任务幂等查重时可靠比对原始入参；新增独立 `request_hash` 保存规范化请求 SHA-256，支持 `P0-2` 同键异参 `409` 拦截。 |
| `copilot_task_steps` | 无变更 | — | — |
| `copilot_tool_calls` | 无变更 | — | 既有 `payload_sha256`、`tool_name`、`tenant_id` 与 `uq_copilot_tool_task_idem` 满足需求。 |
| `copilot_approvals` | 无变更 | — | 既有 `payload_hash`、`consumed_at`、`version` 与 `uq_copilot_approval_tenant_idem` 满足需求。 |

---

## 二、可重复迁移脚本设计与隔离验证实证

- **脚本纪律**：`scripts/migrate_phase1_5_copilot.py` 强制要求显式 `--db-url` 参数（无默认路径），支持 `--dry-run` 预演，严禁隐式触碰默认开发库；同时在文档与脚本头明确声明 `Base.metadata.create_all` **不是**生产迁移手段。
- **隔离测试验证（`tests/test_phase1_5_crash_and_recovery.py::test_repeatable_sqlite_migration_script_on_legacy_pre_phase1_5_db`）**：
  1. 在 `tmp_path/legacy_pre_1_5.db` 构造不含 `request_hash` 的旧版 `copilot_task_runs` 表并插入存量行 `('tsk_old', 't1', 'readonly_status_check', 'SUCCEEDED', 'old-idem')`；
  2. 执行 `migrate_sqlite(legacy_db, dry_run=True)` → 返回 `{"status": "DRY_RUN_PENDING", "applied": False}`，表结构零修改；
  3. 执行 `migrate_sqlite(legacy_db, dry_run=False)` → 返回 `{"status": "MIGRATED", "applied": True}`，`PRAGMA table_info` 确认 `request_hash` 存在，且旧行 `tsk_old` 完整保留（`request_hash=NULL`）；
  4. 再次执行 `migrate_sqlite(legacy_db, dry_run=False)` → 返回 `{"status": "ALREADY_MIGRATED", "applied": False}`，**幂等无报错**。
  - **测试状态**：**`PASS`**（`python -m pytest tests/ -v`，退出码 `0`）。

---

## 三、SQLite 与 PostgreSQL 兼容差异与回滚方案

| 维度 | SQLite（当前本地开发与测试） | PostgreSQL（未来多 Worker 生产目标） |
|---|---|---|
| **DDL 语法** | `PRAGMA table_info` 检测 + `ALTER TABLE copilot_task_runs ADD COLUMN request_hash VARCHAR(64)` | `ALTER TABLE copilot_task_runs ADD COLUMN IF NOT EXISTS request_hash VARCHAR(64);`（已提供 `postgresql_migration_sql()`，未来接入 Alembic） |
| **存量数据兼容** | 历史行 `request_hash IS NULL`；`orchestrator.py` 在旧行回放时校验 `task_type` 一致后允许兼容回放 | 同左 |
| **回滚方案** | 可空列对旧代码天然向后兼容（旧代码忽略未映射列即可回滚）；彻底清理执行 `ALTER TABLE copilot_task_runs DROP COLUMN request_hash`（SQLite 3.35+ / PG） | 同左 |
| **PG 实库验证状态** | SQLite 隔离库：**`PASS`** | PostgreSQL 实库：**`NOT_RUN`**（当前环境未部署 PG 实例） |
