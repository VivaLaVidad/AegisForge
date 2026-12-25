# AegisForge 95+ 升级工程变更日志（Implementation Changelog）

- **工作分支**：`feat/95plus-unified-balance-loop`（切自基线 `HEAD = 8e0e0442e28725773ae5ec563b5f4191e8b22caf`）
- **变更定位**：严格遵守“做一条真实统一闭环，不堆叠新概念模块”与全部受保护基线红线（`resolver.py`、`data/releases/active_release.json`、历史 Release、两张 `.umap`、`visual-baseline-approved` / `d81a44a` 均零改动）。

---

## 一、核心源码改动清单

| 文件路径 | 变更类型 | 核心内容与解决的审计缺陷 |
| :--- | :---: | :--- |
| `apps/forge_harness/isolation.py` | 增强（向后兼容） | 1. 新增跨平台进程存活探测 `_is_pid_alive(pid)`（Windows 使用 `ctypes.windll.kernel32.OpenProcess` + `GetExitCodeProcess`，POSIX 使用 `os.kill(pid, 0)`）；<br>2. 为 `FileLockGuard` 增加 `stale_ttl_seconds=300.0`、`recover_stale=True` 与 `_try_recover_stale_lock()`：仅在锁持有进程确认死亡且锁年龄超过 TTL 时自动清理恢复并记录 `recovered_stale_lock=True` + `recovered_stale_info`，活进程持锁仍严格抛 `LockAcquisitionError`。解决了原审计发现的 `SIGKILL` 遗留死锁问题。 |
| `apps/forge_harness/hitl_gates.py` | 增强（向后兼容） | 1. 新增常量 `UNKNOWN_PENDING_RECONCILIATION` 与异常类 `ReconciliationRequiredError(ApprovalRequiredError)`；<br>2. 新增 `mark_execution_started`、`mark_execution_completed`、`mark_unknown_crash`、`reconcile_unknown`、`get_gate_record` 方法，全量持久化到 checkpoint JSON；<br>3. `require_approved` 遇到 `UNKNOWN_PENDING_RECONCILIATION` 时强制抛出 `ReconciliationRequiredError`，阻断审批后崩溃场景下的盲目重复发布。 |
| `apps/forge_harness/unified_balance_loop.py` | **新增核心主干** | 实现 `UnifiedBalanceClosedLoop`、`BalanceLoopRequest`、`BalanceLoopResult`、`FakeDeterministicBalanceProvider`（显式标注 `provider_mode="fake_deterministic"`）、`OpenAICompatibleBalanceProvider`（显式标注 `provider_mode="real_llm"`）与 `run_paired_crn_kernel_eval`（直调真实共享战斗核 `resolver.py` + `sword_forge.py`），将幂等受理、陈旧锁恢复、Read-before-Write、三级路由 `$0.50` 预算熔断、安全密钥扫描、6+Tier2 护栏与 Reflexion 重试、真实内核 Paired CRN 前后对比、HITL 门禁与崩溃对账、隔离沙盒 `ContentReleaseManager` 发布、纯 stdlib UE 5.9 `RuntimeContentRegistry` SHA-256 加载校验、一键确定性回滚与统一 Trace 落盘打通为一条真实端到端流水线。 |
| `apps/forge_harness/__init__.py` | 导出更新 | 导出 `UNKNOWN_PENDING_RECONCILIATION`、`ReconciliationRequiredError`、`UnifiedBalanceClosedLoop`、`BalanceLoopRequest`、`BalanceLoopResult`、`FakeDeterministicBalanceProvider`、`OpenAICompatibleBalanceProvider`。 |
| `scripts/run_unified_balance_loop.py` | **新增 CLI** | 一键运行统一平衡闭环与可选 `--verify-rollback` 回滚演练，输出摘要至 `artifacts/phase_d9_unified_loop/latest_unified_loop_summary.json` 及单次 Trace JSON。 |
| `tests/test_95plus_unified_balance_loop.py` | **新增集成测试** | 覆盖全部 11 类端到端闭环与故障注入场景（正流程闭环、LLM 超时、非法 JSON Reflexion 自愈与耗尽 fail-closed、无限循环/越界拦截、重复 `request_id` 幂等重放、HITL 驳回阻断发布、审批后崩溃 `UNKNOWN` 对账、`$0.50` 预算硬熔断、死进程陈旧锁恢复 vs 活进程互斥、发布后回滚 UE5 重载校验、官方 `active_release.json` 与 `.umap` 零污染校验）。 |

---

## 二、审计与工程交付文档新增清单

- `docs/upgrade_95plus/PROJECT_AUDIT_FINAL.md`
- `docs/upgrade_95plus/AGENT_CAPABILITY_EVIDENCE_MATRIX.md`
- `docs/upgrade_95plus/GAME_RUNTIME_INTEGRATION_AUDIT.md`
- `docs/upgrade_95plus/GAME_PRODUCT_QUALITY_GAP_MATRIX.md`
- `docs/upgrade_95plus/METRICS_SINGLE_SOURCE_OF_TRUTH.md`
- `docs/upgrade_95plus/JOB_REQUIREMENT_2026_MATRIX.md`
- `docs/upgrade_95plus/AegisForge_95plus_Upgrade_Roadmap.md`
- `docs/upgrade_95plus/IMPLEMENTATION_CHANGELOG.md`
- `docs/upgrade_95plus/TEST_AND_ACCEPTANCE_REPORT.md`
- `docs/upgrade_95plus/PORTFOLIO_DEMO_RUNBOOK.md`
